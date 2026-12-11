"""RemoteScreenMonitor - screen-sharing end (client).

Typical use::

    python client.py --server 192.168.1.100 --port 10061
    python client.py --headless --server 192.168.1.100 --fps 15 --quality 75

The client is deliberately *visible*: a small status window shows who is
watching and offers pause / quit.  Hidden background capture is exactly the
behaviour of spyware and is out of scope for this project.

Only Pillow is required.  Screen capture uses ``PIL.ImageGrab``, JPEG encoding
happens in memory (no per-frame temp files), and frames are pushed to the
server without waiting for per-frame acknowledgements.
"""

from __future__ import annotations

import argparse
import ctypes
import getpass
import json
import os
import platform
import queue
import socket
import sys
import threading
import time
from collections import deque
from io import BytesIO
from typing import Any, Optional

from PIL import Image, ImageGrab, ImageTk

import protocol as P

APP_NAME = "RSM Client"
APP_VERSION = "2.0"

BG = "#0b1220"
PANEL = "#111b2e"
PANEL_2 = "#16233a"
BORDER = "#24344f"
TEXT = "#e2e8f0"
MUTED = "#94a3b8"
ACCENT = "#22d3ee"
GREEN = "#34d399"
AMBER = "#fbbf24"
RED = "#f87171"

BASE_DIR = (
    os.path.dirname(sys.executable)
    if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__))
)
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")


# --------------------------------------------------------------------------- #
# Windows helpers
# --------------------------------------------------------------------------- #
def enable_dpi_awareness() -> None:
    """Capture physical pixels instead of a DPI-virtualised, blurry screen."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def raise_timer_resolution() -> None:
    """Ask Windows for a 1 ms timer so FPS pacing is not quantised to ~15.6 ms."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.winmm.timeBeginPeriod(1)
    except Exception:
        pass


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


def list_monitors() -> list[dict[str, Any]]:
    """Enumerate monitors without pulling in mss / pywin32."""
    if os.name != "nt":
        try:
            width, height = ImageGrab.grab().size
        except OSError:
            width, height = 1920, 1080
        return [{"index": 0, "bbox": [0, 0, width, height],
                 "width": width, "height": height, "primary": True}]

    monitors: list[dict[str, Any]] = []

    def _callback(hmonitor, hdc, lprect, data):
        rect = lprect.contents
        monitors.append(
            {
                "index": len(monitors),
                "bbox": [rect.left, rect.top, rect.right, rect.bottom],
                "width": rect.right - rect.left,
                "height": rect.bottom - rect.top,
                "primary": len(monitors) == 0,
            }
        )
        return 1

    try:
        proc = ctypes.WINFUNCTYPE(
            ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong,
            ctypes.POINTER(_RECT), ctypes.c_double,
        )(_callback)
        ctypes.windll.user32.EnumDisplayMonitors(0, 0, proc, 0)
    except Exception:
        pass
    if not monitors:
        try:
            width, height = ImageGrab.grab().size
        except OSError:
            width, height = 1920, 1080
        monitors = [{"index": 0, "bbox": [0, 0, width, height],
                     "width": width, "height": height, "primary": True}]
    return monitors


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
def load_config() -> dict[str, Any]:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(data: dict[str, Any]) -> None:
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
    except OSError:
        pass


def ask_server_dialog(defaults: dict[str, Any]) -> Optional[dict[str, Any]]:
    """First-run dialog: the only thing a non-technical user has to type."""
    import tkinter as tk

    root = tk.Tk()
    root.title("RSM 客户端 · 连接设置")
    root.configure(bg=BG)
    root.tk.call("tk", "scaling", 1.333)
    root.geometry("420x300")
    root.resizable(False, False)
    try:
        root.attributes("-topmost", True)
        root.update_idletasks()
        root.attributes("-topmost", False)
    except Exception:
        pass

    result: dict[str, Any] = {}

    tk.Label(root, text="连接到控制端", bg=BG, fg=TEXT,
             font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w", padx=26, pady=(22, 2))
    tk.Label(root, text="填写运行 server.py 那台电脑的局域网 IP", bg=BG, fg=MUTED,
             font=("Microsoft YaHei UI", 9)).pack(anchor="w", padx=26, pady=(0, 14))

    form = tk.Frame(root, bg=BG)
    form.pack(fill="x", padx=26)

    def row(label: str, value: str, show: str = "") -> tk.StringVar:
        tk.Label(form, text=label, bg=BG, fg=MUTED, width=8, anchor="w",
                 font=("Microsoft YaHei UI", 9)).pack(side="left", pady=5)
        var = tk.StringVar(value=value)
        entry = tk.Entry(form, textvariable=var, show=show, width=26,
                         bg=PANEL_2, fg=TEXT, insertbackground=TEXT, relief="flat",
                         font=("Consolas", 10))
        entry.pack(side="left", ipady=5, pady=5)
        return var

    host_var = row("服务端 IP", str(defaults.get("server") or "192.168.1.100"))
    port_var = row("端口", str(defaults.get("port") or P.DEFAULT_PORT))
    token_var = row("令牌", str(defaults.get("token") or ""), show="•")

    error = tk.Label(root, text="", bg=BG, fg=RED, font=("Microsoft YaHei UI", 9))
    error.pack(anchor="w", padx=26, pady=(4, 0))

    def submit() -> None:
        host = host_var.get().strip()
        if not host:
            error.config(text="服务端 IP 不能为空")
            return
        try:
            port = int(port_var.get())
            assert 1 <= port <= 65535
        except (ValueError, AssertionError):
            error.config(text="端口必须是 1–65535 的整数")
            return
        result.update(server=host, port=port, token=token_var.get().strip())
        save_config({**defaults, **result})
        root.destroy()

    def cancel() -> None:
        root.destroy()

    buttons = tk.Frame(root, bg=BG)
    buttons.pack(fill="x", padx=26, pady=16)
    tk.Button(buttons, text="取消", command=cancel, bg=PANEL_2, fg=TEXT,
              relief="flat", bd=0, padx=18, pady=7, cursor="hand2").pack(side="right")
    tk.Button(buttons, text="连接", command=submit, bg=ACCENT, fg="#06121f",
              relief="flat", bd=0, padx=22, pady=7,
              font=("Microsoft YaHei UI", 9, "bold"), cursor="hand2").pack(
        side="right", padx=(0, 10))
    root.bind("<Return>", lambda _e: submit())
    root.bind("<Escape>", lambda _e: cancel())
    root.mainloop()
    return result or None


# --------------------------------------------------------------------------- #
# Screen capture
# --------------------------------------------------------------------------- #
class ScreenSource:
    def __init__(self, monitor: int = -1, region: Optional[tuple[int, int, int, int]] = None):
        self.monitors = list_monitors()
        self.monitor = monitor
        self.region = region

    def grab(self) -> Image.Image:
        if self.region:
            x, y, w, h = self.region
            return ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
        if 0 <= self.monitor < len(self.monitors):
            left, top, right, bottom = self.monitors[self.monitor]["bbox"]
            return ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
        return ImageGrab.grab(all_screens=True)

    def encode(self, image: Image.Image, max_width: int, quality: int) -> tuple[bytes, int, int]:
        if max_width and image.width > max_width:
            height = max(1, round(image.height * max_width / image.width))
            # BOX is area-averaging: much faster than LANCZOS and keeps text
            # readable when a 4K screen is scaled down to 1280 px.
            image = image.resize((max_width, height), Image.Resampling.BOX)
        if image.mode != "RGB":
            image = image.convert("RGB")
        buffer = BytesIO()
        # 4:2:0 chroma subsampling keeps text readable while cutting bytes.
        image.save(buffer, "JPEG", quality=quality, optimize=False, subsampling=2)
        return buffer.getvalue(), image.width, image.height


# --------------------------------------------------------------------------- #
# Networking client
# --------------------------------------------------------------------------- #
class AuthError(Exception):
    pass


class ScreenClient:
    def __init__(self, host: str, port: int, token: str = "",
                 fps: float = 15, quality: int = 75, scale_width: int = 1280,
                 monitor: int = -1, region: Optional[tuple[int, int, int, int]] = None,
                 headless: bool = False, display_name: str = ""):
        self.host = host
        self.port = port
        self.token = token
        self.fps = max(1, min(60, int(fps)))
        self.quality = max(10, min(95, int(quality)))
        self.scale_width = max(0, int(scale_width))
        self.monitor = int(monitor)
        self.region = region
        self.headless = headless
        self.display_name = (display_name or platform.node() or "unknown")[:64]

        self.source = ScreenSource(self.monitor, region)
        self.stop_event = threading.Event()
        self.paused = threading.Event()
        self.ui_queue: queue.Queue = queue.Queue()

        self.state = "正在连接…"
        self.state_color = AMBER
        self.connected_to = ""
        self.frames_sent = 0
        self.bytes_sent = 0
        self.last_res = ""
        self.last_size = 0
        self.last_encode = 0.0
        self.last_capture = 0.0
        self.last_fps = 0.0
        self.fps_window: deque[float] = deque()
        self.started = time.time()
        self._thread: Optional[threading.Thread] = None
        self._sock: Optional[socket.socket] = None
        self._watching = False

        self._monitors = self.source.monitors

    # -- lifecycle -------------------------------------------------------- #
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run_forever, name="rsm-client", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self._send_bye()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass

    def _send_bye(self) -> None:
        sock = self._sock
        if sock is None:
            return
        try:
            P.send_message(sock, {"type": P.BYE})
        except OSError:
            pass

    # -- state helpers ---------------------------------------------------- #
    def _set_state(self, text: str, color: str = MUTED) -> None:
        self.state = text
        self.state_color = color
        self.ui_queue.put(("state", text, color))
        if self.headless:
            print(f"[client] {text}", flush=True)

    def _publish_stats(self) -> None:
        self.ui_queue.put(
            (
                "stats",
                {
                    "fps": self.last_fps,
                    "res": self.last_res,
                    "kbytes": self.last_size / 1024,
                    "encode_ms": self.last_encode,
                    "capture_ms": self.last_capture,
                    "mb_total": self.bytes_sent / (1024 * 1024),
                    "frames": self.frames_sent,
                },
            )
        )

    # -- connection loop -------------------------------------------------- #
    def _run_forever(self) -> None:
        backoff = 1.0
        while not self.stop_event.is_set():
            try:
                self._connect_once()
                backoff = 1.0
            except AuthError as exc:
                self._set_state(f"认证失败：{exc}", RED)
                self._sleep_cancellable(5.0)
            except (P.ConnectionClosed, P.ProtocolError, OSError) as exc:
                if self.stop_event.is_set():
                    break
                self._set_state(f"连接断开：{_short_error(exc)}", AMBER)
                self._sleep_cancellable(backoff)
                backoff = min(backoff * 2, 10.0)
            finally:
                self._close_socket()

    def _close_socket(self) -> None:
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def _sleep_cancellable(self, seconds: float) -> None:
        deadline = time.time() + seconds
        while not self.stop_event.is_set() and time.time() < deadline:
            time.sleep(0.1)

    def _connect_once(self) -> None:
        self._set_state(f"正在连接 {self.host}:{self.port}…", AMBER)
        sock = socket.create_connection((self.host, self.port), timeout=8)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(10)
        self._sock = sock
        stream = P.MessageStream(sock)

        hello = {
            "type": P.HELLO,
            "version": P.PROTOCOL_VERSION,
            "hostname": self.display_name,
            "username": getpass.getuser(),
            "os": f"{platform.system()} {platform.release()}",
            "monitors": self._monitors,
            "token": self.token,
        }
        P.send_message(sock, hello)

        header, _ = stream.read()
        if header.get("type") == P.ERROR:
            raise AuthError(str(header.get("message") or "server rejected the client"))
        if header.get("type") != P.WELCOME:
            raise P.ProtocolError(f"expected welcome, got {header.get('type')!r}")

        self.connected_to = f"{self.host}:{self.port}"
        self._watching = False
        self._set_state("已连接，等待控制端开始监视", GREEN)
        self._session_loop(sock, stream)

    def _session_loop(self, sock: socket.socket, stream: P.MessageStream) -> None:
        next_at = time.perf_counter()
        period = 1.0 / self.fps
        while not self.stop_event.is_set():
            # Control messages are tiny and rare: poll before each frame.
            message = stream.poll(0.0)
            if message:
                header, _ = message
                kind = header.get("type")
                if kind == P.CONFIG:
                    self._apply_config(header)
                    next_at = time.perf_counter()
                    period = 1.0 / self.fps
                    continue
                if kind == P.STOP:
                    self._watching = False
                    self._set_state("控制端已停止监视，等待下一次指令", GREEN)
                    self._publish_stats()
                    continue
                if kind == P.BYE:
                    raise P.ConnectionClosed("server closed the session")
                if kind == P.ERROR:
                    raise P.ProtocolError(str(header.get("message") or "server error"))

            if not self._watching:
                time.sleep(0.05)
                continue

            if self.paused.is_set():
                time.sleep(0.1)
                continue

            now = time.perf_counter()
            delay = next_at - now
            if delay > 0:
                time.sleep(min(delay, 0.05))
                if time.perf_counter() < next_at:
                    continue
            elif -delay > period * 2:
                next_at = now  # recover after a long stall instead of bursting

            capture_start = time.perf_counter()
            try:
                image = self.source.grab()
            except OSError as exc:
                self._set_state(f"截屏失败：{_short_error(exc)}", RED)
                time.sleep(0.5)
                continue
            capture_end = time.perf_counter()

            payload, width, height = self.source.encode(
                image, self.scale_width, self.quality
            )
            encode_end = time.perf_counter()

            header = {
                "type": P.FRAME,
                "seq": self.frames_sent,
                "ts": P.now_ms(),
                "width": width,
                "height": height,
                "monitor": self.monitor,
                "quality": self.quality,
                "capture_ms": round((capture_end - capture_start) * 1000, 1),
                "encode_ms": round((encode_end - capture_end) * 1000, 1),
            }
            try:
                P.send_message(sock, header, payload)
            except OSError as exc:
                raise P.ConnectionClosed(f"send failed: {_short_error(exc)}") from exc

            self.frames_sent += 1
            self.bytes_sent += len(payload)
            self.last_res = f"{width}×{height}"
            self.last_size = len(payload)
            self.last_encode = header["encode_ms"]
            self.last_capture = header["capture_ms"]

            sent_at = time.time()
            self.fps_window.append(sent_at)
            while self.fps_window and self.fps_window[0] < sent_at - 2.0:
                self.fps_window.popleft()
            if len(self.fps_window) >= 2:
                span = max(1e-6, self.fps_window[-1] - self.fps_window[0])
                self.last_fps = (len(self.fps_window) - 1) / span
            self._publish_stats()

            next_at += period
            if next_at < time.perf_counter() - 1.0:
                next_at = time.perf_counter()

    def _apply_config(self, header: dict[str, Any]) -> None:
        try:
            self.fps = max(1, min(60, int(header.get("fps", self.fps))))
            self.quality = max(10, min(95, int(header.get("quality", self.quality))))
            self.scale_width = max(0, int(header.get("scale_width", self.scale_width)))
            new_monitor = int(header.get("monitor", self.monitor))
        except (TypeError, ValueError):
            return
        if new_monitor != self.monitor:
            self.monitor = new_monitor
            self.source.monitor = new_monitor
        self._watching = True
        self._set_state(
            f"正在共享屏幕 · {self.fps} FPS · 画质 {self.quality} · "
            f"{'原始宽度' if not self.scale_width else str(self.scale_width) + 'px'}",
            ACCENT,
        )


def _short_error(exc: BaseException) -> str:
    text = str(exc) or exc.__class__.__name__
    return text if len(text) <= 60 else text[:57] + "…"


# --------------------------------------------------------------------------- #
# Tk status window
# --------------------------------------------------------------------------- #
class ClientApp:
    def __init__(self, root: Any, client: ScreenClient, duration: float = 0.0):
        self.root = root
        self.client = client
        self.duration = duration
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        client.start()
        self.root.after(150, self._poll)
        if duration > 0:
            self.root.after(int(duration * 1000), self.on_close)

    def _build(self) -> None:
        import tkinter as tk

        root = self.root
        root.title(f"{APP_NAME} · 屏幕共享")
        root.geometry("400x252")
        root.minsize(400, 252)
        root.configure(bg=BG)
        root.attributes("-topmost", False)

        header = tk.Frame(root, bg=PANEL, height=58)
        header.pack(fill="x")
        header.pack_propagate(False)
        self.dot = tk.Label(header, text="●", bg=PANEL, fg=AMBER,
                            font=("Microsoft YaHei UI", 13))
        self.dot.pack(side="left", padx=(18, 8))
        titles = tk.Frame(header, bg=PANEL)
        titles.pack(side="left")
        tk.Label(titles, text="屏幕共享客户端", bg=PANEL, fg=TEXT,
                 font=("Microsoft YaHei UI", 11, "bold")).pack(anchor="w")
        self.state_label = tk.Label(titles, text="正在连接…", bg=PANEL, fg=MUTED,
                                    font=("Microsoft YaHei UI", 8), anchor="w",
                                    width=42)
        self.state_label.pack(anchor="w")

        body = tk.Frame(root, bg=BG)
        body.pack(fill="x", padx=18, pady=(12, 0))

        fps_box = tk.Frame(body, bg=BG)
        fps_box.pack(side="left", anchor="n")
        self.fps_label = tk.Label(fps_box, text="0.0", bg=BG, fg=ACCENT,
                                  font=("Consolas", 28, "bold"))
        self.fps_label.pack(side="left")
        tk.Label(fps_box, text="FPS", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left", anchor="s",
                                                      pady=(0, 8), padx=(3, 14))
        info = tk.Frame(body, bg=BG)
        info.pack(side="left", fill="x", expand=True, pady=(2, 0))
        self.server_label = tk.Label(
            info, text=f"服务端 {self.client.host}:{self.client.port}",
            bg=BG, fg="#64748b", font=("Consolas", 7), anchor="w",
        )
        self.server_label.pack(anchor="w")
        self.res_label = tk.Label(info, text="—", bg=BG, fg=TEXT,
                                  font=("Consolas", 10), anchor="w")
        self.res_label.pack(anchor="w")
        self.size_label = tk.Label(info, text="0 KB/frame · 0 ms 编码", bg=BG, fg=MUTED,
                                   font=("Consolas", 8), anchor="w")
        self.size_label.pack(anchor="w")
        self.total_label = tk.Label(info, text="已发送 0.0 MB", bg=BG, fg="#64748b",
                                    font=("Consolas", 8), anchor="w")
        self.total_label.pack(anchor="w")

        footer = tk.Frame(root, bg=BG)
        footer.pack(side="bottom", fill="x", padx=18, pady=(0, 10))
        self.pause_btn = tk.Button(
            footer, text="暂停共享", command=self.toggle_pause,
            bg=PANEL_2, fg=TEXT, activebackground=BORDER, activeforeground=TEXT,
            relief="flat", bd=0, padx=16, pady=6, cursor="hand2",
            font=("Microsoft YaHei UI", 9),
        )
        self.pause_btn.pack(side="left")
        tk.Button(
            footer, text="停止并退出", command=self.on_close,
            bg="#dc2626", fg="#ffffff", activebackground="#ef4444",
            activeforeground="#ffffff", relief="flat", bd=0, padx=16, pady=6,
            cursor="hand2", font=("Microsoft YaHei UI", 9, "bold"),
        ).pack(side="right")
        tk.Label(
            footer, text="窗口可见 · 可随时暂停", bg=BG, fg="#475569",
            font=("Microsoft YaHei UI", 7),
        ).pack(side="right", padx=(0, 10))

    def toggle_pause(self) -> None:
        if self.client.paused.is_set():
            self.client.paused.clear()
            self.pause_btn.config(text="暂停共享")
            self.client._set_state("继续共享屏幕", ACCENT)
        else:
            self.client.paused.set()
            self.pause_btn.config(text="继续共享")
            self.client._set_state("已在本机暂停共享", AMBER)

    def _poll(self) -> None:
        try:
            while True:
                message = self.client.ui_queue.get_nowait()
                kind = message[0]
                if kind == "state":
                    text, color = message[1], message[2]
                    self.state_label.config(text=text, fg=color)
                    self.dot.config(fg=color)
                    if self.client.connected_to:
                        self.server_label.config(
                            text=f"服务端 {self.client.connected_to}"
                        )
                elif kind == "stats":
                    payload = message[1]
                    self.fps_label.config(text=f"{payload['fps']:.1f}")
                    self.res_label.config(text=payload["res"] or "—")
                    self.size_label.config(
                        text=f"{payload['kbytes']:.0f} KB/frame · "
                             f"{payload['encode_ms']:.0f} ms 编码"
                    )
                    self.total_label.config(
                        text=f"已发送 {payload['mb_total']:.1f} MB · "
                             f"{payload['frames']} 帧"
                    )
        except queue.Empty:
            pass
        if not self.client.stop_event.is_set():
            self.root.after(150, self._poll)

    def on_close(self) -> None:
        self.client.stop()
        self.root.after(80, self.root.destroy)


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="RemoteScreenMonitor screen-sharing client")
    parser.add_argument("--server", default=None, help="server IP or hostname")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--token", default=None)
    parser.add_argument("--fps", type=float, default=None)
    parser.add_argument("--quality", type=int, default=None, help="JPEG quality 10-95")
    parser.add_argument("--scale-width", type=int, default=None,
                        help="downscale frames to this width (0 = native)")
    parser.add_argument("--monitor", type=int, default=None,
                        help="-1 = all screens, 0..n = one monitor")
    parser.add_argument("--region", default=None,
                        help="capture rectangle x,y,w,h instead of a full screen")
    parser.add_argument("--name", default=None,
                        help="friendly name shown on the server (default: computer name)")
    parser.add_argument("--headless", action="store_true", help="no status window")
    parser.add_argument("--duration", type=float, default=0.0,
                        help="exit after N seconds (0 = run until closed)")
    parser.add_argument("--list-monitors", action="store_true")
    return parser.parse_args(argv)


def parse_region(text: Optional[str]) -> Optional[tuple[int, int, int, int]]:
    if not text:
        return None
    try:
        parts = [int(p.strip()) for p in text.split(",")]
    except ValueError:
        raise SystemExit("--region must look like x,y,w,h")
    if len(parts) != 4 or parts[2] <= 0 or parts[3] <= 0:
        raise SystemExit("--region must look like x,y,w,h with positive size")
    return parts[0], parts[1], parts[2], parts[3]


def resolve_settings(args: argparse.Namespace) -> dict[str, Any]:
    cfg = load_config()
    explicit = args.server is not None

    def pick(key: str, default: Any) -> Any:
        value = getattr(args, key, None)
        if value is not None:
            return value
        return cfg.get(key, default)

    settings = {
        "server": pick("server", None),
        "port": int(pick("port", P.DEFAULT_PORT)),
        "token": str(pick("token", "") or ""),
        "fps": float(pick("fps", 15)),
        "quality": int(pick("quality", 75)),
        "scale_width": int(pick("scale_width", 1280)),
        "monitor": int(pick("monitor", -1)),
        "region": cfg.get("region"),
        "headless": bool(args.headless or cfg.get("headless", False)),
        "name": str(pick("name", "") or ""),
    }
    if not explicit and not settings["server"] and not settings["headless"]:
        chosen = ask_server_dialog(cfg)
        if not chosen:
            raise SystemExit(0)
        settings.update(chosen)
    if not settings["server"]:
        settings["server"] = "127.0.0.1"
    settings["region_tuple"] = parse_region(args.region or settings["region"])
    return settings


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    enable_dpi_awareness()
    raise_timer_resolution()

    if args.list_monitors:
        print(json.dumps(list_monitors(), ensure_ascii=False, indent=2))
        return 0

    settings = resolve_settings(args)

    client = ScreenClient(
        host=str(settings["server"]),
        port=settings["port"],
        token=str(settings["token"]),
        fps=settings["fps"],
        quality=settings["quality"],
        scale_width=settings["scale_width"],
        monitor=settings["monitor"],
        region=settings["region_tuple"],
        headless=bool(settings["headless"]),
        display_name=str(settings.get("name") or ""),
    )

    if settings["headless"]:
        client.start()
        started = time.time()
        try:
            while not client.stop_event.is_set():
                time.sleep(0.5)
                if args.duration and time.time() - started >= args.duration:
                    break
        except KeyboardInterrupt:
            pass
        finally:
            client.stop()
            if args.duration:
                print(
                    json.dumps(
                        {
                            "frames": client.frames_sent,
                            "mb": round(client.bytes_sent / (1024 * 1024), 2),
                            "fps": round(client.last_fps, 2),
                            "resolution": client.last_res,
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
        return 0

    import tkinter as tk

    root = tk.Tk()
    root.tk.call("tk", "scaling", 1.333)
    app = ClientApp(root, client, duration=args.duration)
    try:
        root.mainloop()
    except KeyboardInterrupt:
        app.on_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
