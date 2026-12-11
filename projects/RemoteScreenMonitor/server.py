"""RemoteScreenMonitor - control end (server).

Run the GUI::

    python server.py --port 10061

Run a headless instance (useful for tests / a small VM)::

    python server.py --headless --duration 30 --auto-watch

Design notes
------------
* Tk owns the main thread.  Networking runs in daemon threads and only writes
  into plain Python objects; the UI samples those objects with ``after()``.
  Tk calls never happen off the main thread.
* Every client gets its own reader thread.  Frames are decoded lazily in the
  UI, so a slow window does not block the socket.
* No OpenCV: Pillow + Tk are enough to display and annotate the stream, which
  keeps the client package small and the code easier to audit.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import queue
import socket
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont, ImageTk

import protocol as P

APP_NAME = "Remote Screen Monitor"
APP_VERSION = "2.0"
CAPTURE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "captures")
MAX_CLIENTS = 8

# Palette shared with the screenshots and diagrams in the blog post.
BG = "#0b1220"
PANEL = "#111b2e"
PANEL_2 = "#16233a"
BORDER = "#24344f"
TEXT = "#e2e8f0"
MUTED = "#94a3b8"
ACCENT = "#22d3ee"
VIOLET = "#8b5cf6"
GREEN = "#34d399"
AMBER = "#fbbf24"
RED = "#f87171"


# --------------------------------------------------------------------------- #
# Networking core
# --------------------------------------------------------------------------- #
class SessionStats:
    """Rolling two-second window so FPS/bitrate reflect *now*, not the average
    since the connection opened (a bug in the original version)."""

    def __init__(self) -> None:
        self.frames = 0
        self.bytes_total = 0
        self.window: deque[tuple[float, int]] = deque()
        self.width = 0
        self.height = 0
        self.last_size = 0
        self.encode_ms = 0.0
        self.started = time.time()

    def add(self, size: int, header: dict[str, Any]) -> None:
        now = time.time()
        self.frames += 1
        self.bytes_total += size
        self.last_size = size
        self.width = int(header.get("width") or 0)
        self.height = int(header.get("height") or 0)
        try:
            self.encode_ms = float(header.get("encode_ms") or 0.0)
        except (TypeError, ValueError):
            self.encode_ms = 0.0
        self.window.append((now, size))
        while self.window and self.window[0][0] < now - 2.0:
            self.window.popleft()

    def snapshot(self) -> dict[str, float]:
        now = time.time()
        fps = 0.0
        mbps = 0.0
        if len(self.window) >= 2:
            span = max(1e-6, self.window[-1][0] - self.window[0][0])
            fps = (len(self.window) - 1) / span
            mbps = sum(n for _, n in self.window) * 8 / span / 1e6
        return {
            "fps": fps,
            "mbps": mbps,
            "kbytes": self.last_size / 1024,
            "width": self.width,
            "height": self.height,
            "encode_ms": self.encode_ms,
            "frames": self.frames,
            "mb_total": self.bytes_total / (1024 * 1024),
            "elapsed": now - self.started,
        }


@dataclass
class ClientInfo:
    hostname: str = "unknown"
    username: str = ""
    os_name: str = ""
    address: str = ""
    version: int = 0
    monitors: list[dict[str, Any]] = field(default_factory=list)


class Session:
    """One connected client."""

    _next_id = 0

    def __init__(self, server: "MonitorServer", sock: socket.socket, addr: tuple[str, int]):
        Session._next_id += 1
        self.id = Session._next_id
        self.server = server
        self.sock = sock
        self.addr = addr
        self.stream = P.MessageStream(sock)
        self.info = ClientInfo(address=f"{addr[0]}:{addr[1]}")
        self.authed = False
        self.watching = False
        self.closed = False
        self.connected_at = time.time()
        self.stats = SessionStats()
        self.last_frame: Optional[tuple[float, bytes, dict[str, Any]]] = None
        self._frame_lock = threading.Lock()
        self._send_lock = threading.Lock()

    # -- sending ---------------------------------------------------------- #
    def send(self, header: dict[str, Any], payload: bytes = b"") -> bool:
        with self._send_lock:
            if self.closed:
                return False
            try:
                P.send_message(self.sock, header, payload)
                return True
            except OSError:
                self.close()
                return False

    def send_config(self, cfg: dict[str, Any]) -> None:
        self.watching = True
        self.send({"type": P.CONFIG, **cfg})

    def send_stop(self) -> None:
        self.watching = False
        self.send({"type": P.STOP})

    def take_frame(self) -> Optional[tuple[float, bytes, dict[str, Any]]]:
        with self._frame_lock:
            return self.last_frame

    # -- receiving -------------------------------------------------------- #
    def run(self) -> None:
        try:
            self._handshake()
            self.server.on_connected(self)
            self._read_loop()
        except P.ConnectionClosed:
            pass
        except P.ProtocolError as exc:
            log(f"client {self.info.address} protocol error: {exc}")
            self.send({"type": P.ERROR, "message": str(exc)})
        except OSError as exc:
            log(f"client {self.info.address} socket error: {exc}")
        finally:
            self.close()
            self.server.on_disconnected(self)

    def _handshake(self) -> None:
        self.sock.settimeout(10.0)
        header, _ = self.stream.read()
        if header.get("type") != P.HELLO:
            raise P.ProtocolError("first message must be hello")
        if int(header.get("version") or 0) != P.PROTOCOL_VERSION:
            raise P.ProtocolError("protocol version mismatch")

        if not P.token_matches(self.server.token, header.get("token")):
            self.send({"type": P.ERROR, "message": "authentication failed"})
            raise P.ProtocolError("bad token")

        self.authed = True
        self.info.hostname = str(header.get("hostname") or "unknown")[:64]
        self.info.username = str(header.get("username") or "")[:64]
        self.info.os_name = str(header.get("os") or "")[:64]
        self.info.version = int(header.get("version") or 0)
        monitors = header.get("monitors") or []
        if isinstance(monitors, list):
            self.info.monitors = [m for m in monitors if isinstance(m, dict)]

        self.send(
            {
                "type": P.WELCOME,
                "version": P.PROTOCOL_VERSION,
                "server": socket.gethostname(),
                "session": self.id,
            }
        )
        self.sock.settimeout(None)
        log(
            f"client connected: {self.info.hostname} "
            f"({self.info.username}) {self.info.address}"
        )

    def _read_loop(self) -> None:
        while not self.closed:
            header, payload = self.stream.read()
            kind = header.get("type")
            if kind == P.FRAME:
                width, height = P.validate_frame_header(header, payload)
                header["width"], header["height"] = width, height
                self.stats.add(len(payload), header)
                with self._frame_lock:
                    self.last_frame = (time.time(), payload, header)
            elif kind == P.BYE:
                log(f"client {self.info.address} said goodbye")
                break
            elif kind in (P.PONG,):
                continue
            else:
                log(f"client {self.info.address}: unknown message {kind!r}")

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


class MonitorServer:
    def __init__(self, token: str = "", bind: str = "0.0.0.0"):
        self.token = token or ""
        self.bind = bind
        self.port = 0
        self.listener: Optional[socket.socket] = None
        self.running = False
        self.sessions: dict[int, Session] = {}
        self._lock = threading.Lock()
        self._accept_thread: Optional[threading.Thread] = None
        self._connected_hook = None
        self._disconnected_hook = None

    # -- hooks ------------------------------------------------------------ #
    def on_connected(self, session: Session) -> None:
        with self._lock:
            self.sessions[session.id] = session
        if self._connected_hook:
            self._connected_hook(session)

    def on_disconnected(self, session: Session) -> None:
        with self._lock:
            self.sessions.pop(session.id, None)

    def set_hooks(self, connected=None, disconnected=None) -> None:
        self._connected_hook = connected
        self._disconnected_hook = disconnected

    def snapshot(self) -> list[Session]:
        with self._lock:
            return list(self.sessions.values())

    def get(self, session_id: int) -> Optional[Session]:
        with self._lock:
            return self.sessions.get(session_id)

    # -- lifecycle -------------------------------------------------------- #
    def start(self, port: int) -> None:
        if self.running:
            return
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((self.bind, port))
            listener.listen(16)
            listener.settimeout(1.0)
        except OSError:
            listener.close()
            raise
        self.listener = listener
        self.port = port
        self.running = True
        self._accept_thread = threading.Thread(
            target=self._accept_loop, name="accept-loop", daemon=True
        )
        self._accept_thread.start()
        log(f"listening on {self.bind}:{port}")

    def _accept_loop(self) -> None:
        assert self.listener is not None
        while self.running:
            try:
                sock, addr = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if len(self.snapshot()) >= MAX_CLIENTS:
                try:
                    P.send_message(sock, {"type": P.ERROR, "message": "server full"})
                    sock.close()
                except OSError:
                    pass
                continue
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            session = Session(self, sock, addr)
            threading.Thread(
                target=session.run, name=f"session-{session.id}", daemon=True
            ).start()

    def stop(self) -> None:
        self.running = False
        if self.listener is not None:
            try:
                self.listener.close()
            except OSError:
                pass
            self.listener = None
        for session in self.snapshot():
            session.close()
        log("server stopped")

    def close_session(self, session_id: int) -> None:
        session = self.get(session_id)
        if session:
            session.close()


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def log(message: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def enable_dpi_awareness() -> None:
    """Keep Tk text crisp instead of letting Windows bitmap-scale the window."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def primary_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "msyhbd.ttc" if bold else "msyh.ttc"
    path = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", name)
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def make_icon() -> Image.Image:
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((4, 8, 60, 46), radius=8, fill=(17, 27, 46, 255), outline=(34, 211, 238, 255), width=3)
    draw.rectangle((28, 46, 36, 54), fill=(34, 211, 238, 255))
    draw.rounded_rectangle((18, 56, 46, 60), radius=2, fill=(34, 211, 238, 255))
    draw.ellipse((12, 16, 20, 24), fill=(52, 211, 153, 255))
    return image


# --------------------------------------------------------------------------- #
# Tk GUI
# --------------------------------------------------------------------------- #
class ServerApp:
    def __init__(self, root: Any, server: MonitorServer, auto_watch: bool = False):
        self.root = root
        self.server = server
        self.auto_watch = auto_watch
        self.auto_watched = False
        self.selected_id: Optional[int] = None
        self.watching_id: Optional[int] = None
        self._photo: Optional[ImageTk.PhotoImage] = None
        self._image_item: Optional[int] = None
        self._last_frame_ts = 0.0
        self._last_fit = (0, 0)
        self._client_rows: tuple = ()
        self._toast_until = 0.0
        self._status_default = "就绪"

        root.title(f"{APP_NAME} · 控制端")
        root.geometry("1240x780")
        root.minsize(980, 620)
        root.configure(bg=BG)
        self._set_icon()
        self._build_style()
        self._build_ui()
        self._bind_keys()

        self.server.set_hooks(self._on_connected, self._on_disconnected)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(50, self.tick)

    # -- construction ----------------------------------------------------- #
    def _set_icon(self) -> None:
        try:
            self._icon = ImageTk.PhotoImage(make_icon())
            self.root.iconphoto(True, self._icon)
        except Exception:
            pass

    def _build_style(self) -> None:
        from tkinter import ttk

        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            "Treeview",
            background=PANEL,
            fieldbackground=PANEL,
            foreground=TEXT,
            rowheight=40,
            borderwidth=0,
            relief="flat",
            bordercolor=PANEL,
            lightcolor=PANEL,
            darkcolor=PANEL,
            font=("Microsoft YaHei UI", 10),
        )
        style.configure(
            "Treeview.Heading",
            background=PANEL_2,
            foreground=MUTED,
            borderwidth=0,
            relief="flat",
            font=("Microsoft YaHei UI", 9),
        )
        style.map(
            "Treeview",
            background=[("selected", "#1d3a63")],
            foreground=[("selected", "#ffffff")],
            bordercolor=[("focus", PANEL)],
            lightcolor=[("focus", PANEL)],
            darkcolor=[("focus", PANEL)],
        )
        style.map("Treeview.Heading", background=[("active", PANEL_2)])
        style.configure(
            "Dark.TCombobox",
            fieldbackground=PANEL_2,
            background=PANEL_2,
            foreground=TEXT,
            arrowcolor=MUTED,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=4,
        )
        style.map("Dark.TCombobox", fieldbackground=[("readonly", PANEL_2)])
        self._style = style

    def _build_ui(self) -> None:
        import tkinter as tk
        from tkinter import ttk

        # Header ----------------------------------------------------------- #
        header = tk.Frame(self.root, bg=BG, height=76)
        header.pack(fill="x", padx=22, pady=(16, 4))
        header.pack_propagate(False)

        badge = tk.Label(
            header, text="RSM", bg=ACCENT, fg="#06121f",
            font=("Microsoft YaHei UI", 12, "bold"), width=5, height=2,
        )
        badge.pack(side="left", padx=(0, 14))

        titles = tk.Frame(header, bg=BG)
        titles.pack(side="left")
        tk.Label(titles, text="局域网屏幕监视 · 控制端", bg=BG, fg=TEXT,
                 font=("Microsoft YaHei UI", 17, "bold")).pack(anchor="w")
        tk.Label(
            titles,
            text=f"v{APP_VERSION} · TCP 长连接 · 多客户端 · 令牌认证",
            bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 9),
        ).pack(anchor="w", pady=(2, 0))

        right = tk.Frame(header, bg=BG)
        right.pack(side="right")
        self.listen_dot = tk.Label(right, text="●", bg=BG, fg=RED,
                                   font=("Microsoft YaHei UI", 12))
        self.listen_dot.pack(side="left", padx=(0, 6))
        self.listen_label = tk.Label(right, text="未监听", bg=BG, fg=MUTED,
                                     font=("Microsoft YaHei UI", 10))
        self.listen_label.pack(side="left", padx=(0, 14))
        tk.Label(right, text="端口", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(0, 5))
        self.port_var = tk.StringVar(value=str(P.DEFAULT_PORT))
        self.port_entry = tk.Entry(
            right, textvariable=self.port_var, width=7, justify="center",
            bg=PANEL_2, fg=TEXT, insertbackground=TEXT, relief="flat",
            font=("Consolas", 10),
        )
        self.port_entry.pack(side="left", ipady=5)
        self.listen_btn = tk.Button(
            right, text="开始监听", command=self.toggle_listen,
            bg=ACCENT, fg="#06121f", activebackground="#67e8f9",
            activeforeground="#06121f", relief="flat", bd=0,
            font=("Microsoft YaHei UI", 9, "bold"), padx=16, pady=6,
            cursor="hand2",
        )
        self.listen_btn.pack(side="left", padx=(10, 0))

        # Body ------------------------------------------------------------- #
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=22, pady=(8, 0))

        sidebar = tk.Frame(body, bg=PANEL, width=306, highlightthickness=1,
                           highlightbackground=BORDER)
        sidebar.pack(side="left", fill="y", padx=(0, 14))
        sidebar.pack_propagate(False)

        head = tk.Frame(sidebar, bg=PANEL)
        head.pack(fill="x", padx=16, pady=(16, 8))
        tk.Label(head, text="在线客户端", bg=PANEL, fg=TEXT,
                 font=("Microsoft YaHei UI", 11, "bold")).pack(side="left")
        self.count_badge = tk.Label(
            head, text="0", bg=PANEL_2, fg=ACCENT,
            font=("Consolas", 9, "bold"), padx=8, pady=1,
        )
        self.count_badge.pack(side="right")

        self.tree = ttk.Treeview(
            sidebar, columns=("host", "addr"), show="tree",
            selectmode="browse", height=12, takefocus=False,
        )
        self.tree.column("#0", width=270, stretch=True)
        self.tree.pack(fill="both", expand=True, padx=10)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", lambda _e: self.start_watch())

        info = tk.Frame(sidebar, bg=PANEL)
        info.pack(fill="x", padx=16, pady=(8, 14))
        self.local_label = tk.Label(
            info, text=f"本机  {primary_ip()}:{P.DEFAULT_PORT}", bg=PANEL,
            fg=MUTED, font=("Consolas", 9), anchor="w",
        )
        self.local_label.pack(fill="x")
        auth_text = "认证  共享令牌已启用" if self.server.token else "认证  未设令牌（仅限可信局域网）"
        auth_color = GREEN if self.server.token else AMBER
        tk.Label(info, text=auth_text, bg=PANEL, fg=auth_color,
                 font=("Microsoft YaHei UI", 8), anchor="w").pack(fill="x", pady=(4, 0))
        tk.Label(
            info, text="提示：双击客户端可直接开始监视", bg=PANEL, fg="#64748b",
            font=("Microsoft YaHei UI", 8), anchor="w",
        ).pack(fill="x", pady=(8, 0))

        # Preview area ----------------------------------------------------- #
        preview = tk.Frame(body, bg=PANEL, highlightthickness=1,
                           highlightbackground=BORDER)
        preview.pack(side="left", fill="both", expand=True)

        toolbar = tk.Frame(preview, bg=PANEL, height=58)
        toolbar.pack(fill="x")
        toolbar.pack_propagate(False)
        self._build_toolbar(toolbar)

        # Stats strip: always visible, so it never covers the remote screen.
        stats_bar = tk.Frame(preview, bg="#0d1728", height=54)
        stats_bar.pack(fill="x")
        stats_bar.pack_propagate(False)
        self.fps_label = tk.Label(
            stats_bar, text="—", bg="#0d1728", fg=ACCENT,
            font=("Consolas", 22, "bold"),
        )
        self.fps_label.pack(side="left", padx=(16, 0))
        tk.Label(stats_bar, text="FPS", bg="#0d1728", fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left", anchor="s",
                                                     pady=(0, 16), padx=(3, 14))
        tk.Frame(stats_bar, bg=BORDER, width=1).pack(side="left", fill="y", pady=12)
        self.detail_label = tk.Label(
            stats_bar, text="尚未开始监视", bg="#0d1728", fg="#cbd5e1",
            font=("Consolas", 9), anchor="w", justify="left",
        )
        self.detail_label.pack(side="left", padx=16)
        self.encode_label = tk.Label(
            stats_bar, text="", bg="#0d1728", fg=MUTED,
            font=("Consolas", 8), anchor="e",
        )
        self.encode_label.pack(side="right", padx=16)

        self.canvas = tk.Canvas(preview, bg="#070d18", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self._placeholder = self.canvas.create_text(
            0, 0, text="", fill="#475569",
            font=("Microsoft YaHei UI", 12), justify="center",
        )

        # Status bar ------------------------------------------------------- #
        status = tk.Frame(self.root, bg=BG, height=34)
        status.pack(fill="x", padx=24, pady=(6, 8))
        self.status_label = tk.Label(
            status, text="就绪 · 点击「开始监听」，然后在客户端填写本机 IP",
            bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 9), anchor="w",
        )
        self.status_label.pack(side="left")
        self.tip_label = tk.Label(
            status, text="ESC 停止监视 · F11 全屏", bg=BG, fg="#475569",
            font=("Microsoft YaHei UI", 8),
        )
        self.tip_label.pack(side="right")

        self._update_placeholder()

    def _build_toolbar(self, parent: Any) -> None:
        import tkinter as tk

        def field(label: str, values: list[str], width: int, default: str) -> Any:
            tk.Label(parent, text=label, bg=PANEL, fg=MUTED,
                     font=("Microsoft YaHei UI", 8)).pack(side="left", padx=(14, 4))
            var = tk.StringVar(value=default)
            combo = ttk.Combobox(
                parent, textvariable=var, values=values, width=width,
                state="readonly", style="Dark.TCombobox",
                font=("Consolas", 9),
            )
            combo.pack(side="left")
            combo.bind("<<ComboboxSelected>>", lambda _e: self.apply_live_config())
            return var

        from tkinter import ttk

        self.fps_var = field("帧率", ["5", "10", "15", "20", "30"], 4, "15")
        self.quality_var = field("画质", ["45", "60", "75", "85", "92"], 4, "75")
        self.scale_var = field("宽度", ["原始", "1920", "1600", "1280", "960", "800"], 6, "1280")
        self.monitor_var = field("屏幕", ["全部"], 8, "全部")
        self.monitor_combo = parent.winfo_children()[-1]

        spacer = tk.Frame(parent, bg=PANEL)
        spacer.pack(side="left", fill="x", expand=True)

        self.snap_btn = tk.Button(
            parent, text="保存截图", command=self.save_snapshot,
            bg=PANEL_2, fg=TEXT, activebackground=BORDER, activeforeground=TEXT,
            relief="flat", bd=0, font=("Microsoft YaHei UI", 9),
            padx=14, pady=7, cursor="hand2",
        )
        self.snap_btn.pack(side="right", padx=(6, 12))
        self.watch_btn = tk.Button(
            parent, text="开始监视", command=self.toggle_watch,
            bg=VIOLET, fg="#ffffff", activebackground="#a78bfa",
            activeforeground="#ffffff", relief="flat", bd=0,
            font=("Microsoft YaHei UI", 9, "bold"), padx=18, pady=7,
            cursor="hand2",
        )
        self.watch_btn.pack(side="right")

    def _bind_keys(self) -> None:
        self.root.bind("<Escape>", self._on_escape)
        self.root.bind("<F11>", lambda _e: self.toggle_fullscreen())

    # -- networking callbacks -------------------------------------------- #
    def _on_connected(self, session: Session) -> None:
        # Called from the reader thread: no Tk access here.
        pass

    def _on_disconnected(self, session: Session) -> None:
        pass

    # -- UI updates ------------------------------------------------------- #
    def _rows(self) -> tuple:
        return tuple(
            (
                s.id,
                s.info.hostname,
                s.info.address.split(":")[0],
                s.info.username,
                s.watching,
            )
            for s in self.server.snapshot()
        )

    def _refresh_clients(self) -> None:
        rows = self._rows()
        if rows == self._client_rows:
            return
        self._client_rows = rows
        selected = self.selected_id
        self.tree.delete(*self.tree.get_children())
        for sid, host, ip, user, watching in sorted(rows, key=lambda r: r[0]):
            dot = "●" if watching else "○"
            label = f"  {dot}  {host}\n       {ip}"
            self.tree.insert("", "end", iid=str(sid), text=label)
        self.count_badge.config(text=str(len(rows)))

        ids = [r[0] for r in rows]
        if selected not in ids:
            self.selected_id = ids[0] if ids else None
        if self.selected_id is not None:
            try:
                self.tree.selection_set(str(self.selected_id))
            except Exception:
                pass
        if not rows and self.watching_id is not None:
            self.watching_id = None
            self.watch_btn.config(text="开始监视", bg=VIOLET)
        self._sync_monitor_choices()
        self._update_placeholder()

    def _sync_monitor_choices(self) -> None:
        session = self.server.get(self.selected_id) if self.selected_id else None
        values = ["全部"]
        if session:
            for i, m in enumerate(session.info.monitors):
                values.append(f"屏幕 {i + 1}")
        self.monitor_combo.config(values=values)
        if self.monitor_var.get() not in values:
            self.monitor_var.set("全部")

    def _selected_session(self) -> Optional[Session]:
        return self.server.get(self.selected_id) if self.selected_id else None

    def _on_select(self, _event=None) -> None:
        selection = self.tree.selection()
        if selection:
            self.selected_id = int(selection[0])
            self._last_frame_ts = 0.0
            self._sync_monitor_choices()
            self._reset_stats()
            if self.watching_id and self.watching_id != self.selected_id:
                self.stop_watch()

    def _on_canvas_resize(self, _event=None) -> None:
        self._last_fit = (0, 0)
        self._update_placeholder()

    def _config_from_controls(self) -> dict[str, Any]:
        scale = self.scale_var.get()
        monitor_text = self.monitor_var.get()
        monitor = -1
        if monitor_text.startswith("屏幕"):
            try:
                monitor = int(monitor_text.split()[-1]) - 1
            except ValueError:
                monitor = -1
        return {
            "fps": int(self.fps_var.get() or 15),
            "quality": int(self.quality_var.get() or 75),
            "scale_width": 0 if scale == "原始" else int(scale),
            "monitor": monitor,
        }

    def apply_live_config(self) -> None:
        if not self.watching_id:
            return
        session = self.server.get(self.watching_id)
        if session:
            cfg = self._config_from_controls()
            session.send_config(cfg)
            self._set_status(f"已下发配置 · {P.describe_config(cfg)}")

    def toggle_watch(self) -> None:
        if self.watching_id:
            self.stop_watch()
        else:
            self.start_watch()

    def start_watch(self) -> None:
        session = self._selected_session()
        if not session:
            self._set_status("没有可监视的客户端，请先启动客户端", toast=True)
            return
        if self.watching_id and self.watching_id != session.id:
            self.stop_watch()
        cfg = self._config_from_controls()
        session.send_config(cfg)
        self.watching_id = session.id
        self.watch_btn.config(text="停止监视", bg="#dc2626")
        self._set_status(
            f"正在监视 {session.info.hostname}（{session.info.address}）· {P.describe_config(cfg)}"
        )
        self._refresh_clients()

    def stop_watch(self) -> None:
        if not self.watching_id:
            return
        session = self.server.get(self.watching_id)
        if session:
            session.send_stop()
        self.watching_id = None
        self.watch_btn.config(text="开始监视", bg=VIOLET)
        self._set_status("已停止监视，客户端保持连接")
        self._refresh_clients()

    def _on_escape(self, _event=None) -> None:
        if self.root.attributes("-fullscreen"):
            self.root.attributes("-fullscreen", False)
        else:
            self.stop_watch()

    def toggle_fullscreen(self) -> None:
        self.root.attributes("-fullscreen", not self.root.attributes("-fullscreen"))

    def _set_status(self, text: str, toast: bool = False) -> None:
        self.status_label.config(text=text)
        if toast:
            self._toast_until = time.time() + 3

    def _update_placeholder(self) -> None:
        width = max(self.canvas.winfo_width(), 1)
        height = max(self.canvas.winfo_height(), 1)
        if self._photo is None:
            rows = len(self.server.snapshot())
            text = (
                "等待客户端连接…\n\n"
                "① 在客户端填写本机 IP\n"
                "② 点击左侧客户端\n"
                "③ 按「开始监视」"
                if rows == 0 else
                "客户端已连接\n\n选择客户端后点击「开始监视」"
            )
            self.canvas.coords(self._placeholder, width // 2, height // 2)
            self.canvas.itemconfig(self._placeholder, text=text, state="normal")
        else:
            self.canvas.coords(self._placeholder, width // 2, height // 2)

    def tick(self) -> None:
        try:
            self._refresh_clients()
            if self.auto_watch and not self.auto_watched:
                sessions = self.server.snapshot()
                if sessions:
                    self.selected_id = sessions[0].id
                    self.auto_watched = True
                    self.start_watch()

            session = self._selected_session()
            if session:
                frame = session.take_frame()
                if frame and frame[0] != self._last_frame_ts:
                    self._last_frame_ts = frame[0]
                    self._show_frame(*frame)
                self._update_stats(session)

            if self._toast_until and time.time() > self._toast_until:
                self._toast_until = 0.0
                self._set_status("就绪")

            self._update_listen_ui()
        except Exception as exc:  # keep the UI alive no matter what
            log(f"UI tick error: {exc}")
        finally:
            self.root.after(40, self.tick)

    def _show_frame(self, _ts: float, payload: bytes, header: dict[str, Any]) -> None:
        try:
            image = Image.open(BytesIO(payload))
            image.load()
        except Exception as exc:
            log(f"cannot decode frame: {exc}")
            return

        cw = max(self.canvas.winfo_width(), 1)
        ch = max(self.canvas.winfo_height(), 1)
        scale = min(cw / image.width, ch / image.height, 1.0)
        target = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
        self._display = image.resize(target, Image.Resampling.BILINEAR)
        self._last_fit = target

        self._photo = ImageTk.PhotoImage(self._display)
        if self._image_item is None:
            self._image_item = self.canvas.create_image(
                cw // 2, ch // 2, image=self._photo, anchor="center"
            )
        else:
            self.canvas.itemconfig(self._image_item, image=self._photo)
            self.canvas.coords(self._image_item, cw // 2, ch // 2)
        self.canvas.itemconfig(self._placeholder, state="hidden")

    def _update_stats(self, session: Session) -> None:
        s = session.stats.snapshot()
        if s["frames"] <= 0:
            return
        self.fps_label.config(text=f"{s['fps']:.1f}")
        self.detail_label.config(
            text=(
                f"{s['width']}×{s['height']}   {s['kbytes']:.0f} KB/frame   "
                f"{s['mbps']:.1f} Mbps"
            )
        )
        self.encode_label.config(
            text=f"encode {s['encode_ms']:.0f} ms   {s['frames']} frames   "
                 f"{s['mb_total']:.1f} MB"
        )

    def _reset_stats(self) -> None:
        self.fps_label.config(text="—")
        self.detail_label.config(text="尚未开始监视")
        self.encode_label.config(text="")

    def _update_listen_ui(self) -> None:
        if self.server.running:
            self.listen_dot.config(fg=GREEN)
            self.listen_label.config(text="监听中", fg=TEXT)
            if self.listen_btn.cget("text") == "开始监听":
                self.listen_btn.config(text="停止监听", bg=PANEL_2, fg=TEXT)
                self.port_entry.config(state="disabled")
                self.local_label.config(
                    text=f"本机  {primary_ip()}:{self.server.port}"
                )
        else:
            self.listen_dot.config(fg=RED)
            self.listen_label.config(text="未监听", fg=MUTED)
            if self.listen_btn.cget("text") == "停止监听":
                self.listen_btn.config(text="开始监听", bg=ACCENT, fg="#06121f")
                self.port_entry.config(state="normal")

    # -- actions ---------------------------------------------------------- #
    def toggle_listen(self) -> None:
        if self.server.running:
            self.stop_watch()
            self.server.stop()
            self._set_status("已停止监听")
            return
        try:
            port = int(self.port_var.get())
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            self._set_status("端口必须是 1–65535 的整数", toast=True)
            return
        try:
            self.server.start(port)
        except OSError as exc:
            self._set_status(f"监听失败：{exc}（端口可能被占用）", toast=True)
            return
        self._set_status(f"正在监听 {primary_ip()}:{port}，等待客户端连接")

    def save_snapshot(self) -> None:
        session = self._selected_session()
        if not session:
            self._set_status("没有选中客户端", toast=True)
            return
        frame = session.take_frame()
        if not frame:
            self._set_status("还没有收到画面", toast=True)
            return
        os.makedirs(CAPTURE_DIR, exist_ok=True)
        name = f"{session.info.hostname}_{datetime.now():%Y%m%d_%H%M%S}.jpg"
        path = os.path.join(CAPTURE_DIR, name)
        with open(path, "wb") as fh:
            fh.write(frame[1])
        self._set_status(f"已保存截图：captures/{name}", toast=True)

    def on_close(self) -> None:
        try:
            self.stop_watch()
            self.server.stop()
        finally:
            self.root.destroy()


# --------------------------------------------------------------------------- #
# Headless mode
# --------------------------------------------------------------------------- #
def run_headless(server: MonitorServer, duration: float, auto_watch: bool) -> int:
    server.start(server.port)
    watched = False
    started = time.time()
    last_report = 0.0
    frame_mark = 0
    try:
        while time.time() - started < duration:
            time.sleep(0.2)
            sessions = server.snapshot()
            if auto_watch and sessions and not watched:
                sessions[0].send_config(
                    {"fps": 15, "quality": 75, "scale_width": 1280, "monitor": -1}
                )
                watched = True
                log(f"auto-watching {sessions[0].info.hostname}")
            now = time.time()
            if sessions and now - last_report >= 1.0:
                session = sessions[0]
                s = session.stats.snapshot()
                log(
                    f"{session.info.hostname}: fps={s['fps']:.1f} "
                    f"size={s['kbytes']:.0f}KB {s['width']}x{s['height']} "
                    f"{s['mbps']:.1f}Mbps frames={s['frames']}"
                )
                last_report = now
        session = server.snapshot()[0] if server.snapshot() else None
        if session:
            s = session.stats.snapshot()
            summary = {
                "hostname": session.info.hostname,
                "frames": s["frames"],
                "fps_avg": round(s["frames"] / max(s["elapsed"], 1e-6), 2),
                "kbytes_avg": round(s["mb_total"] * 1024 / max(s["frames"], 1), 1),
                "mbps_window": round(s["mbps"], 2),
                "resolution": f"{s['width']}x{s['height']}",
            }
            print(json.dumps(summary, ensure_ascii=False))
        return 0
    finally:
        server.stop()


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="RemoteScreenMonitor control end")
    parser.add_argument("--port", type=int, default=P.DEFAULT_PORT)
    parser.add_argument("--bind", default="0.0.0.0", help="bind address (default all interfaces)")
    parser.add_argument("--token", default=os.environ.get("RSM_TOKEN", ""),
                        help="shared token; clients must send the same value")
    parser.add_argument("--auto-watch", action="store_true",
                        help="start watching the first client automatically")
    parser.add_argument("--headless", action="store_true", help="no GUI (for tests)")
    parser.add_argument("--duration", type=float, default=30.0,
                        help="headless run time in seconds")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    server = MonitorServer(token=args.token, bind=args.bind)

    if args.headless:
        server.port = args.port
        return run_headless(server, args.duration, args.auto_watch)

    import tkinter as tk

    enable_dpi_awareness()
    root = tk.Tk()
    root.tk.call("tk", "scaling", 1.333)
    app = ServerApp(root, server, auto_watch=args.auto_watch)
    app.port_var.set(str(args.port))
    try:
        server.start(args.port)
        app._set_status(f"正在监听 {primary_ip()}:{args.port}，等待客户端连接")
    except OSError as exc:
        app._set_status(f"监听失败：{exc}（端口可能被占用）")
    try:
        root.mainloop()
    except KeyboardInterrupt:
        app.on_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
