"""ClassroomManager teacher console.

The teacher end listens for student agents, shows one live screen at a time,
and can issue a fixed set of classroom actions.  Every destructive action is
confirmed in the GUI and written to an audit log.  The server never exposes a
"run arbitrary command" primitive.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import logging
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

from PIL import Image, ImageDraw, ImageTk

import protocol as P

APP_VERSION = "1.0"
MAX_CLIENTS = 64
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_AUDIT = os.path.join(BASE_DIR, "teacher-audit.log")
CONFIG_PATH = os.path.join(BASE_DIR, "config.teacher.json")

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

log = logging.getLogger("classroom.teacher")


@dataclass
class StudentInfo:
    hostname: str = "unknown"
    username: str = ""
    os_name: str = ""
    address: str = ""
    version: int = 0
    monitors: list[dict[str, Any]] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)


@dataclass
class StudentState:
    locked: bool = False
    net_blocked: bool = False
    viewing: bool = False
    simulate: bool = False
    last_message: str = ""
    last_error: str = ""

    def update(self, data: dict[str, Any]) -> None:
        if not isinstance(data, dict):
            return
        for key in ("locked", "net_blocked", "viewing", "simulate"):
            if key in data:
                setattr(self, key, bool(data[key]))
        if data.get("last_message"):
            self.last_message = str(data["last_message"])[:200]


class Stats:
    def __init__(self) -> None:
        self.frames = 0
        self.window: deque[tuple[float, int]] = deque()
        self.width = 0
        self.height = 0
        self.last_size = 0
        self.encode_ms = 0.0

    def add(self, size: int, header: dict[str, Any]) -> None:
        now = time.time()
        self.frames += 1
        self.last_size = size
        self.width = int(header.get("width") or 0)
        self.height = int(header.get("height") or 0)
        try:
            self.encode_ms = float(header.get("encode_ms") or 0.0)
        except (TypeError, ValueError):
            pass
        self.window.append((now, size))
        while self.window and self.window[0][0] < now - 2.0:
            self.window.popleft()

    def snapshot(self) -> dict[str, float]:
        fps = mbps = 0.0
        if len(self.window) >= 2:
            span = max(1e-6, self.window[-1][0] - self.window[0][0])
            fps = (len(self.window) - 1) / span
            mbps = sum(n for _, n in self.window) * 8 / span / 1e6
        return {
            "fps": fps, "mbps": mbps, "kbytes": self.last_size / 1024,
            "width": self.width, "height": self.height,
            "encode_ms": self.encode_ms, "frames": self.frames,
        }


class AuthFailed(Exception):
    pass


class Session:
    _next_id = 0

    def __init__(self, server: "ClassroomServer", sock: socket.socket,
                 addr: tuple[str, int]):
        Session._next_id += 1
        self.id = Session._next_id
        self.server = server
        self.sock = sock
        self.addr = addr
        self.stream = P.MessageStream(sock)
        self.info = StudentInfo(address=f"{addr[0]}:{addr[1]}")
        self.state = StudentState()
        self.stats = Stats()
        self.connected_at = time.time()
        self.last_seen = time.time()
        self.last_frame: Optional[tuple[float, bytes, dict[str, Any]]] = None
        self.closed = False
        self.send_lock = threading.RLock()
        self._frame_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._cmd_seq = 0

    # -- send ------------------------------------------------------------- #
    def send(self, header: dict[str, Any], payload: bytes = b"") -> bool:
        with self.send_lock:
            if self.closed:
                return False
            try:
                P.send_message(self.sock, header, payload)
                return True
            except OSError:
                self.close()
                return False

    def send_cmd(self, cmd: str, **params: Any) -> Optional[str]:
        with self.send_lock:
            self._cmd_seq += 1
            command_id = f"{self.id}-{self._cmd_seq}"
        header = {"type": P.CMD, "cmd": cmd, "id": command_id, **params}
        if not self.send(header):
            return None
        return command_id

    def take_frame(self) -> Optional[tuple[float, bytes, dict[str, Any]]]:
        with self._frame_lock:
            return self.last_frame

    def update_state(self, data: dict[str, Any]) -> None:
        with self._state_lock:
            self.state.update(data)

    def state_snapshot(self) -> StudentState:
        with self._state_lock:
            return StudentState(
                locked=self.state.locked, net_blocked=self.state.net_blocked,
                viewing=self.state.viewing, simulate=self.state.simulate,
                last_message=self.state.last_message, last_error=self.state.last_error,
            )

    # -- receive ---------------------------------------------------------- #
    def run(self) -> None:
        try:
            self._handshake()
            self.server.register(self)
            self._loop()
        except AuthFailed as exc:
            log.warning("client %s auth failed: %s", self.info.address, exc)
            self.send({"type": P.ERROR, "message": str(exc)})
        except P.ConnectionClosed:
            pass
        except P.ProtocolError as exc:
            log.warning("client %s protocol error: %s", self.info.address, exc)
            self.send({"type": P.ERROR, "message": str(exc)})
        except OSError as exc:
            log.info("client %s socket closed: %s", self.info.address, exc)
        finally:
            self.close()
            self.server.unregister(self)

    def _handshake(self) -> None:
        self.sock.settimeout(15.0)
        header, _ = self.stream.read()
        if header.get("type") != P.HELLO:
            raise P.ProtocolError("first message must be hello")
        if int(header.get("version") or 0) != P.PROTOCOL_VERSION:
            raise P.ProtocolError("protocol version mismatch")
        if header.get("role") != "student":
            raise P.ProtocolError("only student agents may connect")
        if not P.token_matches(self.server.token, header.get("token")):
            raise AuthFailed("authentication failed")

        self.info.hostname = str(header.get("hostname") or "unknown")[:64]
        self.info.username = str(header.get("username") or "")[:64]
        self.info.os_name = str(header.get("os") or "")[:64]
        self.info.version = int(header.get("version") or 0)
        monitors = header.get("monitors")
        if isinstance(monitors, list):
            self.info.monitors = [m for m in monitors if isinstance(m, dict)][:8]
        caps = header.get("capabilities")
        if isinstance(caps, list):
            self.info.capabilities = [str(c)[:20] for c in caps][:12]
        if isinstance(header.get("state"), dict):
            self.update_state(header["state"])

        self.send({
            "type": P.WELCOME,
            "version": P.PROTOCOL_VERSION,
            "server": socket.gethostname(),
            "session": self.id,
        })
        self.sock.settimeout(None)
        log.info("student connected: %s (%s) %s",
                 self.info.hostname, self.info.username, self.info.address)

    def _loop(self) -> None:
        while not self.closed:
            header, payload = self.stream.read()
            self.last_seen = time.time()
            kind = header.get("type")
            if kind == P.FRAME:
                width, height = P.validate_frame_header(header, payload)
                header["width"], header["height"] = width, height
                self.stats.add(len(payload), header)
                with self._frame_lock:
                    self.last_frame = (time.time(), payload, header)
            elif kind == P.HEARTBEAT:
                self.update_state(header.get("state") or {})
            elif kind == P.STATE:
                self.update_state(header.get("state") or {})
                reason = header.get("reason") or ""
                if reason == "ttl":
                    self.server.audit(self.info.hostname, "input_unlock", "按键鼠锁定到期自动解锁", True)
                elif reason == "control timeout":
                    self.server.audit(self.info.hostname, "net_restore", "控制通道超时，自动恢复网络", True)
            elif kind == P.ACK:
                self.update_state(header.get("state") or {})
                ok = bool(header.get("ok"))
                cmd = str(header.get("cmd") or "?")
                message = str(header.get("message") or "")
                self.server.audit(
                    self.info.hostname, cmd, message, ok,
                )
            elif kind == P.PONG:
                continue
            elif kind == P.BYE:
                break
            else:
                log.debug("student %s: unknown message %s", self.info.address, kind)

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


class ClassroomServer:
    def __init__(self, token: str, bind: str = "0.0.0.0",
                 audit_path: str = DEFAULT_AUDIT):
        self.token = token
        self.bind = bind
        self.audit_path = audit_path
        self.port = 0
        self.running = False
        self.listener: Optional[socket.socket] = None
        self.sessions: dict[int, Session] = {}
        self._lock = threading.RLock()
        self._accept_thread: Optional[threading.Thread] = None
        self.audit_queue: queue.Queue = queue.Queue()
        self._audit_lock = threading.Lock()

    def snapshot(self) -> list[Session]:
        with self._lock:
            return list(self.sessions.values())

    def get(self, session_id: int) -> Optional[Session]:
        with self._lock:
            return self.sessions.get(session_id)

    def register(self, session: Session) -> None:
        with self._lock:
            self.sessions[session.id] = session

    def unregister(self, session: Session) -> None:
        with self._lock:
            self.sessions.pop(session.id, None)
        log.info("student disconnected: %s", session.info.address)

    def start(self, port: int) -> None:
        if self.running:
            return
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((self.bind, port))
        listener.listen(64)
        listener.settimeout(1.0)
        self.listener = listener
        self.port = port
        self.running = True
        self._accept_thread = threading.Thread(
            target=self._accept_loop, name="accept", daemon=True
        )
        self._accept_thread.start()
        log.info("listening on %s:%s", self.bind, port)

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
                target=session.run, name=f"student-{session.id}", daemon=True
            ).start()

    def stop(self) -> None:
        self.running = False
        if self.listener:
            try:
                self.listener.close()
            except OSError:
                pass
            self.listener = None
        for session in self.snapshot():
            session.close()
        log.info("server stopped")

    def audit(self, actor: str, action: str, detail: str, ok: bool) -> None:
        line = (
            f"{datetime.now():%Y-%m-%d %H:%M:%S} | {actor} | {action} | "
            f"{'OK' if ok else 'FAIL'} | {detail}"
        )
        with self._audit_lock:
            try:
                with open(self.audit_path, "a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            except OSError:
                pass
        self.audit_queue.put(line)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def enable_dpi_awareness() -> None:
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


def make_icon() -> Image.Image:
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((6, 10, 58, 44), radius=8, fill=(17, 27, 46, 255),
                           outline=(34, 211, 238, 255), width=3)
    draw.rectangle((16, 20, 48, 34), fill=(34, 211, 238, 255))
    draw.rectangle((30, 44, 34, 52), fill=(34, 211, 238, 255))
    draw.rounded_rectangle((18, 54, 46, 58), radius=2, fill=(34, 211, 238, 255))
    return image


def load_teacher_config() -> dict[str, Any]:
    try:
        with open(CONFIG_PATH, encoding="utf-8-sig") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# --------------------------------------------------------------------------- #
# Tk console
# --------------------------------------------------------------------------- #
class TeacherApp:
    def __init__(self, root: Any, server: ClassroomServer, auto_view: bool = False):
        self.root = root
        self.server = server
        self.auto_view = auto_view
        self.auto_viewed = False
        self.selected_id: Optional[int] = None
        self.watching_id: Optional[int] = None
        self.mouse_mode = False
        self._photo: Optional[ImageTk.PhotoImage] = None
        self._image_item: Optional[int] = None
        self._img_box: Optional[tuple[float, float, float, float]] = None
        self._last_frame_ts = 0.0
        self._rows: tuple = ()
        self._last_canvas = (0, 0)
        self._last_mouse_sent = 0.0
        self._last_audit_count = 0
        self._last_ping = 0.0

        root.title("Classroom Manager · 教师端")
        root.geometry("1320x900")
        root.minsize(1080, 720)
        root.configure(bg=BG)
        self._set_icon()
        self._build_style()
        self._build()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(40, self.tick)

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
            "Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT,
            rowheight=54, borderwidth=0, relief="flat",
            bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL,
            font=("Microsoft YaHei UI", 10),
        )
        style.configure(
            "Treeview.Heading", background=PANEL_2, foreground=MUTED,
            borderwidth=0, relief="flat", font=("Microsoft YaHei UI", 9),
        )
        style.map("Treeview",
                  background=[("selected", "#1d3a63")],
                  foreground=[("selected", "#ffffff")],
                  bordercolor=[("focus", PANEL)],
                  lightcolor=[("focus", PANEL)],
                  darkcolor=[("focus", PANEL)])
        style.configure(
            "Dark.TCombobox", fieldbackground=PANEL_2, background=PANEL_2,
            foreground=TEXT, arrowcolor=MUTED, bordercolor=BORDER,
            lightcolor=BORDER, darkcolor=BORDER, padding=4,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", PANEL_2), ("disabled", PANEL)],
            foreground=[("readonly", TEXT), ("disabled", MUTED)],
            selectbackground=[("readonly", PANEL_2)],
            selectforeground=[("readonly", TEXT)],
        )
        self._style = style

    def _build(self) -> None:
        import tkinter as tk
        from tkinter import ttk

        header = tk.Frame(self.root, bg=BG, height=76)
        header.pack(fill="x", padx=22, pady=(14, 2))
        header.pack_propagate(False)

        badge = tk.Label(header, text="CLASS", bg=ACCENT, fg="#06121f",
                         font=("Microsoft YaHei UI", 11, "bold"), width=6, height=2)
        badge.pack(side="left", padx=(0, 14))
        titles = tk.Frame(header, bg=BG)
        titles.pack(side="left")
        tk.Label(titles, text="课堂管理 · 教师端", bg=BG, fg=TEXT,
                 font=("Microsoft YaHei UI", 18, "bold")).pack(anchor="w")
        tk.Label(titles, text="学生端无界面 · 令牌认证 · 危险操作二次确认 · 全程审计",
                 bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(2, 0))

        right = tk.Frame(header, bg=BG)
        right.pack(side="right")
        self.dot = tk.Label(right, text="●", bg=BG, fg=GREEN,
                            font=("Microsoft YaHei UI", 12))
        self.dot.pack(side="left", padx=(0, 6))
        self.listen_label = tk.Label(right, text="监听中", bg=BG, fg=TEXT,
                                     font=("Microsoft YaHei UI", 10))
        self.listen_label.pack(side="left", padx=(0, 12))
        tk.Label(right, text="端口", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(0, 5))
        self.port_label = tk.Label(right, text=str(self.server.port), bg=PANEL_2, fg=TEXT,
                                   font=("Consolas", 10), padx=10, pady=4)
        self.port_label.pack(side="left", padx=(0, 12))
        tk.Label(right, text="令牌已启用", bg="#12352f", fg=GREEN,
                 font=("Microsoft YaHei UI", 8), padx=10, pady=5).pack(side="left")

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=22, pady=(8, 0))

        sidebar = tk.Frame(body, bg=PANEL, width=330, highlightthickness=1,
                           highlightbackground=BORDER)
        sidebar.pack(side="left", fill="y", padx=(0, 12))
        sidebar.pack_propagate(False)
        head = tk.Frame(sidebar, bg=PANEL)
        head.pack(fill="x", padx=16, pady=(14, 8))
        tk.Label(head, text="在线学生", bg=PANEL, fg=TEXT,
                 font=("Microsoft YaHei UI", 11, "bold")).pack(side="left")
        self.count_badge = tk.Label(head, text="0", bg=PANEL_2, fg=ACCENT,
                                    font=("Consolas", 9, "bold"), padx=8, pady=1)
        self.count_badge.pack(side="right")
        self.tree = ttk.Treeview(sidebar, show="tree", selectmode="browse",
                                 height=14, takefocus=False)
        self.tree.column("#0", width=292, stretch=True)
        self.tree.pack(fill="both", expand=True, padx=10)
        self.tree.tag_configure("normal", foreground=TEXT)
        self.tree.tag_configure("locked", foreground=AMBER)
        self.tree.tag_configure("net", foreground=RED)
        self.tree.tag_configure("view", foreground=ACCENT)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        footer = tk.Frame(sidebar, bg=PANEL)
        footer.pack(fill="x", padx=16, pady=12)
        tk.Label(footer, text=f"本机 {primary_ip()}:{self.server.port}", bg=PANEL,
                 fg=MUTED, font=("Consolas", 8), anchor="w").pack(fill="x")
        tk.Label(footer, text="学生端需已安装并登录同一局域网",
                 bg=PANEL, fg="#64748b", font=("Microsoft YaHei UI", 8),
                 anchor="w").pack(fill="x", pady=(4, 0))

        main = tk.Frame(body, bg=PANEL, highlightthickness=1,
                        highlightbackground=BORDER)
        main.pack(side="left", fill="both", expand=True)
        stats = tk.Frame(main, bg="#0d1728", height=52)
        stats.pack(fill="x")
        stats.pack_propagate(False)
        self.fps_label = tk.Label(stats, text="—", bg="#0d1728", fg=ACCENT,
                                  font=("Consolas", 21, "bold"))
        self.fps_label.pack(side="left", padx=(16, 0))
        tk.Label(stats, text="FPS", bg="#0d1728", fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left", anchor="s",
                                                      pady=(0, 14), padx=(3, 12))
        tk.Frame(stats, bg=BORDER, width=1).pack(side="left", fill="y", pady=11)
        self.detail_label = tk.Label(stats, text="选择学生后点击「开始观看」",
                                     bg="#0d1728", fg="#cbd5e1",
                                     font=("Consolas", 9), anchor="w")
        self.detail_label.pack(side="left", padx=14)
        self.selected_label = tk.Label(stats, text="", bg="#0d1728", fg=MUTED,
                                       font=("Microsoft YaHei UI", 9), anchor="e")
        self.selected_label.pack(side="right", padx=14)

        self.canvas = tk.Canvas(main, bg="#070d18", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<Motion>", self._on_mouse_move)
        self.canvas.bind("<ButtonPress-1>", lambda e: self._mouse_button(e, "left", True))
        self.canvas.bind("<ButtonRelease-1>", lambda e: self._mouse_button(e, "left", False))
        self.canvas.bind("<ButtonPress-3>", lambda e: self._mouse_button(e, "right", True))
        self.canvas.bind("<ButtonRelease-3>", lambda e: self._mouse_button(e, "right", False))
        self.canvas.bind("<Leave>", lambda _e: self._release_all())
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self._placeholder = self.canvas.create_text(
            0, 0, text="", fill="#475569", font=("Microsoft YaHei UI", 12),
            justify="center",
        )

        self._build_actions(main)

        audit_frame = tk.Frame(self.root, bg=BG, height=92)
        audit_frame.pack(fill="x", padx=22, pady=(8, 10))
        audit_frame.pack_propagate(False)
        tk.Label(audit_frame, text="操作审计", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(anchor="w")
        self.audit_text = tk.Text(
            audit_frame, height=4, bg="#070d18", fg="#94a3b8",
            insertbackground=TEXT, relief="flat", bd=0,
            font=("Consolas", 8), wrap="none",
        )
        self.audit_text.pack(fill="both", expand=True, pady=(2, 0))
        self.audit_text.configure(state="disabled")

        self._update_placeholder()

    def _build_actions(self, parent: Any) -> None:
        import tkinter as tk
        from tkinter import ttk

        panel = tk.Frame(parent, bg=PANEL, height=176)
        panel.pack(fill="x")
        panel.pack_propagate(False)

        row1 = tk.Frame(panel, bg=PANEL)
        row1.pack(fill="x", padx=14, pady=(10, 5))
        self.watch_btn = self._btn(row1, "开始观看", self.toggle_watch, ACCENT, "#06121f", "bold")
        self.watch_btn.pack(side="left")
        self.lock_btn = self._btn(row1, "锁定键鼠", self.toggle_lock, AMBER, "#1f1606", "bold")
        self.lock_btn.pack(side="left", padx=(10, 0))
        tk.Label(row1, text="自动解锁", bg=PANEL, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left", padx=(14, 4))
        self.ttl_var = tk.StringVar(value="10 分钟")
        ttk.Combobox(row1, textvariable=self.ttl_var,
                     values=["5 分钟", "10 分钟", "30 分钟", "60 分钟"],
                     state="readonly", width=8, style="Dark.TCombobox",
                     font=("Consolas", 9)).pack(side="left")
        self.mouse_btn = self._btn(row1, "远程鼠标", self.toggle_mouse, PANEL_2, TEXT, "normal")
        self.mouse_btn.pack(side="right")

        row2 = tk.Frame(panel, bg=PANEL)
        row2.pack(fill="x", padx=14, pady=(0, 4))
        self.net_btn = self._btn(row2, "断开外网", self.toggle_net, RED, "#ffffff", "bold")
        self.net_btn.pack(side="left")
        self.power_btn = self._btn(row2, "关机", lambda: self.power("shutdown"), PANEL_2, RED, "normal")
        self.power_btn.pack(side="left", padx=(10, 0))
        self.restart_btn = self._btn(row2, "重启", lambda: self.power("restart"), PANEL_2, AMBER, "normal")
        self.restart_btn.pack(side="left", padx=(8, 0))
        self.cancel_btn = self._btn(row2, "取消关机", self.cancel_power, PANEL_2, TEXT, "normal")
        self.cancel_btn.pack(side="left", padx=(8, 0))
        tk.Label(row2, text="关机 30 秒倒计时；断网保留同一 /24 网段控制",
                 bg=PANEL, fg="#64748b", font=("Microsoft YaHei UI", 8)).pack(side="right")

        self.status_bar = tk.Label(
            panel, text="就绪：选择学生后开始观看", bg="#0d1728", fg=MUTED,
            font=("Microsoft YaHei UI", 8), anchor="w", padx=10, pady=5,
        )
        self.status_bar.pack(fill="x", padx=14, pady=(0, 8))

    def _btn(self, parent, text, command, bg, fg, weight):
        import tkinter as tk
        return tk.Button(
            parent, text=text, command=command, bg=bg, fg=fg,
            activebackground=BORDER, activeforeground=TEXT,
            relief="flat", bd=0, padx=15, pady=7, cursor="hand2",
            font=("Microsoft YaHei UI", 9, weight),
        )

    # -- selection / rows ------------------------------------------------- #
    def _row_data(self) -> tuple:
        rows = []
        for session in self.server.snapshot():
            state = session.state_snapshot()
            online = time.time() - session.last_seen < 25
            rows.append((
                session.id, session.info.hostname, session.info.address.split(":")[0],
                state.locked, state.net_blocked, state.viewing, online,
            ))
        return tuple(sorted(rows, key=lambda r: r[0]))

    def _refresh_students(self) -> None:
        rows = self._row_data()
        if rows == self._rows:
            return
        self._rows = rows
        self.tree.delete(*self.tree.get_children())
        for sid, host, ip, locked, net, viewing, online in rows:
            if not online:
                tag, dot, status = "normal", "○", "离线"
            elif net:
                tag, dot, status = "net", "●", "已断外网"
            elif locked:
                tag, dot, status = "locked", "●", "键鼠锁定"
            elif viewing:
                tag, dot, status = "view", "●", "观看中"
            else:
                tag, dot, status = "normal", "●", "在线"
            label = f"  {dot}  {host}\n       {ip} · {status}"
            self.tree.insert("", "end", iid=str(sid), text=label, tags=(tag,))
        self.count_badge.config(text=str(len(rows)))
        ids = [r[0] for r in rows]
        if self.selected_id not in ids:
            self.selected_id = ids[0] if ids else None
        if self.selected_id is not None:
            try:
                self.tree.selection_set(str(self.selected_id))
            except Exception:
                pass
        self._update_action_buttons()
        self._update_placeholder()

    def _selected(self) -> Optional[Session]:
        return self.server.get(self.selected_id) if self.selected_id else None

    def _on_select(self, _event=None) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        self.selected_id = int(selection[0])
        self._last_frame_ts = 0.0
        if self.watching_id and self.watching_id != self.selected_id:
            self.stop_watch()
        elif not self.watching_id:
            self._clear_preview()
        self._update_action_buttons()

    def _update_action_buttons(self) -> None:
        session = self._selected()
        if not session:
            self.selected_label.config(text="未选择学生")
            return
        state = session.state_snapshot()
        self.selected_label.config(text=f"{session.info.hostname} · {session.info.address}")
        self.watch_btn.config(
            text="停止观看" if self.watching_id == session.id else "开始观看",
            bg="#dc2626" if self.watching_id == session.id else ACCENT,
            fg="#ffffff" if self.watching_id == session.id else "#06121f",
        )
        self.lock_btn.config(
            text="解锁键鼠" if state.locked else "锁定键鼠",
            bg=GREEN if state.locked else AMBER,
            fg="#06121f" if state.locked else "#1f1606",
        )
        self.net_btn.config(
            text="恢复外网" if state.net_blocked else "断开外网",
            bg=GREEN if state.net_blocked else RED,
            fg="#06121f" if state.net_blocked else "#ffffff",
        )
        self.mouse_btn.config(
            bg=VIOLET if self.mouse_mode else PANEL_2,
            fg="#ffffff" if self.mouse_mode else TEXT,
        )

    # -- preview ---------------------------------------------------------- #
    def _on_canvas_resize(self, _event=None) -> None:
        self._last_frame_ts = 0.0
        self._update_placeholder()

    def _update_placeholder(self) -> None:
        if self._photo is None:
            cw = max(self.canvas.winfo_width(), 1)
            ch = max(self.canvas.winfo_height(), 1)
            text = (
                "等待学生端连接…\n\n① 在学生机运行/安装 ClassroomStudent\n"
                "② 确认教师端 IP 和令牌一致\n③ 选择学生 → 开始观看"
                if not self.server.snapshot() else
                "选择左侧学生 → 开始观看\n\n开启「远程鼠标」后可直接在画面上点击"
            )
            self.canvas.coords(self._placeholder, cw // 2, ch // 2)
            self.canvas.itemconfig(self._placeholder, text=text, state="normal")

    def _show_frame(self, _ts: float, payload: bytes, header: dict[str, Any]) -> None:
        try:
            image = Image.open(BytesIO(payload))
            image.load()
        except Exception as exc:
            log.warning("decode frame failed: %s", exc)
            return
        cw = max(self.canvas.winfo_width(), 1)
        ch = max(self.canvas.winfo_height(), 1)
        scale = min(cw / image.width, ch / image.height, 1.0)
        tw, th = max(1, int(image.width * scale)), max(1, int(image.height * scale))
        x0, y0 = (cw - tw) / 2, (ch - th) / 2
        self._img_box = (x0, y0, tw, th)
        self._display = image.resize((tw, th), Image.Resampling.BILINEAR)
        self._photo = ImageTk.PhotoImage(self._display)
        if self._image_item is None:
            self._image_item = self.canvas.create_image(
                cw // 2, ch // 2, image=self._photo, anchor="center"
            )
        else:
            self.canvas.itemconfig(self._image_item, image=self._photo)
            self.canvas.coords(self._image_item, cw // 2, ch // 2)
        self.canvas.itemconfig(self._placeholder, state="hidden")
        self._last_canvas = (cw, ch)

    def _update_stats(self, session: Session) -> None:
        s = session.stats.snapshot()
        if s["frames"] <= 0:
            return
        self.fps_label.config(text=f"{s['fps']:.1f}")
        self.detail_label.config(
            text=f"{s['width']}×{s['height']}   {s['kbytes']:.0f} KB/frame   "
                 f"{s['mbps']:.1f} Mbps   enc {s['encode_ms']:.0f} ms"
        )

    # -- actions ---------------------------------------------------------- #
    def toggle_watch(self) -> None:
        if self.watching_id:
            self.stop_watch()
        else:
            self.start_watch()

    def start_watch(self) -> None:
        session = self._selected()
        if not session:
            self._set_status("请先选择一名学生")
            return
        if self.watching_id and self.watching_id != session.id:
            self.stop_watch()
        session.send_cmd("view_start", fps=15, quality=75,
                         scale_width=1280, monitor=-1)
        self.watching_id = session.id
        self._set_status(f"正在观看 {session.info.hostname}")
        self._update_action_buttons()
        self._update_placeholder()

    def _clear_preview(self) -> None:
        self._photo = None
        self._image_item = None
        self._img_box = None
        self.canvas.delete("all")
        self._placeholder = self.canvas.create_text(
            0, 0, text="", fill="#475569", font=("Microsoft YaHei UI", 12),
            justify="center",
        )
        self._update_placeholder()

    def stop_watch(self) -> None:
        if self.mouse_mode:
            self._release_all()
            self.mouse_mode = False
            self.canvas.config(cursor="")
        session = self.server.get(self.watching_id) if self.watching_id else None
        if session:
            session.send_cmd("view_stop")
        self.watching_id = None
        self._clear_preview()
        self._set_status("已停止观看")
        self._update_action_buttons()

    def _ttl_seconds(self) -> int:
        text = self.ttl_var.get()
        try:
            return max(5, int(text.split()[0])) * 60
        except (ValueError, IndexError):
            return 600

    def toggle_lock(self) -> None:
        session = self._selected()
        if not session:
            self._set_status("请先选择一名学生")
            return
        state = session.state_snapshot()
        if state.locked:
            session.send_cmd("input_unlock")
            self._set_status(f"已请求解锁 {session.info.hostname} 的键鼠")
        else:
            session.send_cmd("input_lock", ttl=self._ttl_seconds())
            self._set_status(
                f"已锁定 {session.info.hostname} 的键鼠，"
                f"{self.ttl_var.get()}后自动解锁"
            )

    def toggle_mouse(self) -> None:
        if not self.watching_id:
            self._set_status("请先开始观看，再开启远程鼠标")
            return
        if self.mouse_mode:
            self._release_all()
        self.mouse_mode = not self.mouse_mode
        self.canvas.config(cursor="crosshair" if self.mouse_mode else "")
        self._set_status(
            "远程鼠标已开启：在画面上移动/左键/右键/滚轮"
            if self.mouse_mode else "远程鼠标已关闭"
        )
        self._update_action_buttons()

    def toggle_net(self) -> None:
        session = self._selected()
        if not session:
            self._set_status("请先选择一名学生")
            return
        state = session.state_snapshot()
        if state.net_blocked:
            session.send_cmd("net", block=False)
            self._set_status(f"已请求恢复 {session.info.hostname} 的外网")
            return
        from tkinter import messagebox
        if not messagebox.askyesno(
            "断开外网",
            "将删除该学生机的 IPv4 默认路由，只保留同一 /24 网段的局域网访问。\n\n"
            "如果教师端不在同一网段，学生机会失联。确定继续？",
            parent=self.root,
        ):
            return
        session.send_cmd("net", block=True)
        self._set_status(f"已请求断开 {session.info.hostname} 的外网")

    def power(self, mode: str) -> None:
        session = self._selected()
        if not session:
            self._set_status("请先选择一名学生")
            return
        from tkinter import messagebox
        action = "关机" if mode == "shutdown" else "重启"
        if not messagebox.askyesno(
            f"确认{action}",
            f"将在 30 秒后{action} {session.info.hostname}。\n"
            "期间可点击「取消关机」撤销。确定继续？",
            parent=self.root,
        ):
            return
        session.send_cmd(
            "power", mode=mode, delay=30,
            message="课堂管理：计算机将在 30 秒后关闭，请保存作业",
        )
        self._set_status(f"已向 {session.info.hostname} 发送{action}指令（30 秒）")

    def cancel_power(self) -> None:
        session = self._selected()
        if not session:
            self._set_status("请先选择一名学生")
            return
        session.send_cmd("power_cancel")
        self._set_status(f"已向 {session.info.hostname} 发送取消关机")

    # -- remote mouse ----------------------------------------------------- #
    def _norm(self, event) -> Optional[tuple[float, float]]:
        if not self._img_box:
            return None
        x0, y0, w, h = self._img_box
        nx = (event.x - x0) / max(1, w)
        ny = (event.y - y0) / max(1, h)
        if not (0 <= nx <= 1 and 0 <= ny <= 1):
            return None
        return nx, ny

    def _mouse_session(self) -> Optional[Session]:
        if not self.mouse_mode or not self.watching_id:
            return None
        return self.server.get(self.watching_id)

    def _on_mouse_move(self, event) -> None:
        session = self._mouse_session()
        if not session:
            return
        point = self._norm(event)
        if not point:
            return
        now = time.time()
        if now - self._last_mouse_sent < 0.03:
            return
        self._last_mouse_sent = now
        session.send_cmd("mouse", action="move", x=point[0], y=point[1], monitor=-1)

    def _mouse_button(self, event, button: str, down: bool) -> None:
        session = self._mouse_session()
        if not session:
            return
        point = self._norm(event)
        if down and not point:
            return
        if point:
            session.send_cmd("mouse", action="move", x=point[0], y=point[1], monitor=-1)
        session.send_cmd("mouse", action="down" if down else "up", button=button)

    def _release_all(self) -> None:
        session = self._mouse_session()
        if not session:
            return
        for button in ("left", "right", "middle"):
            session.send_cmd("mouse", action="up", button=button)

    def _on_wheel(self, event) -> None:
        session = self._mouse_session()
        if not session:
            return
        session.send_cmd("mouse", action="scroll", delta=int(event.delta))

    def _set_status(self, text: str) -> None:
        self.status_bar.config(text=text)

    # -- loop / audit ----------------------------------------------------- #
    def tick(self) -> None:
        try:
            self._refresh_students()
            now = time.time()
            if now - self._last_ping >= 5.0:
                self._last_ping = now
                for session in self.server.snapshot():
                    session.send({"type": P.PING, "ts": P.now_ms()})
            if self.watching_id and not self.server.get(self.watching_id):
                self.watching_id = None
                self._clear_preview()
                self._set_status("观看的学生已离线")
            if self.auto_view and not self.auto_viewed:
                sessions = self.server.snapshot()
                if sessions:
                    self.selected_id = sessions[0].id
                    self.auto_viewed = True
                    self.start_watch()
            session = self._selected()
            if session:
                frame = session.take_frame()
                if frame and frame[0] != self._last_frame_ts:
                    self._last_frame_ts = frame[0]
                    self._show_frame(*frame)
                    self._update_stats(session)
                else:
                    self._update_stats(session)
            self._drain_audit()
            self._update_action_buttons()
        except Exception as exc:
            log.exception("UI tick failed: %s", exc)
        finally:
            self.root.after(40, self.tick)

    def _drain_audit(self) -> None:
        while True:
            try:
                line = self.server.audit_queue.get_nowait()
            except queue.Empty:
                break
            self.audit_text.configure(state="normal")
            self.audit_text.insert("end", line + "\n")
            self.audit_text.see("end")
            self.audit_text.configure(state="disabled")

    def on_close(self) -> None:
        try:
            self.stop_watch()
            self.server.stop()
        finally:
            self.root.destroy()

# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ClassroomManager teacher console")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--bind", default=None)
    parser.add_argument("--token", default=None)
    parser.add_argument("--audit-log", default=None)
    parser.add_argument("--auto-view", action="store_true",
                        help="select the first student and start viewing (demo)")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    cfg = load_teacher_config()
    port = args.port or int(cfg.get("port") or P.DEFAULT_PORT)
    bind = args.bind or str(cfg.get("bind") or "0.0.0.0")
    token = args.token if args.token is not None else str(cfg.get("token") or "")
    audit_path = args.audit_log or str(cfg.get("audit_log") or DEFAULT_AUDIT)

    if not token or token == "CHANGE-ME":
        print("必须设置共享令牌：--token 或 config.teacher.json 的 token 字段（不能是 CHANGE-ME）",
              file=sys.stderr)
        return 2

    enable_dpi_awareness()
    server = ClassroomServer(token=token, bind=bind, audit_path=audit_path)

    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.tk.call("tk", "scaling", 1.333)
    app = TeacherApp(root, server, auto_view=args.auto_view)
    app.port_label.config(text=str(port))
    try:
        server.start(port)
    except OSError as exc:
        messagebox.showerror("监听失败", f"无法监听 {bind}:{port}\n{exc}")
        return 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
