"""Windows actions used by the classroom student agent.

Everything here is deliberately a fixed, named action.  There is no generic
"run this command" function: the teacher console can lock input, inject mouse
events, cut the default route, or schedule a shutdown - nothing else.

The agent must run inside the logged-on user's interactive session for screen
capture and input injection to work.  A Windows service in session 0 cannot
see the student's desktop; that is why the installer registers a "at logon"
scheduled task instead of a boot service.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import ipaddress
import json
import logging
import os
import socket
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

IS_WINDOWS = os.name == "nt"
log = logging.getLogger("classroom.winops")

CREATE_NO_WINDOW = 0x08000000

# --------------------------------------------------------------------------- #
# Display / DPI
# --------------------------------------------------------------------------- #
def enable_dpi_awareness() -> None:
    """Required before ImageGrab / SetCursorPos on a scaled display."""
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long), ("top", ctypes.c_long),
        ("right", ctypes.c_long), ("bottom", ctypes.c_long),
    ]


def list_monitors() -> list[dict[str, Any]]:
    """Return monitor bounding boxes in virtual-screen coordinates."""
    if not IS_WINDOWS:
        return [{"index": 0, "bbox": [0, 0, 1920, 1080], "width": 1920, "height": 1080}]

    monitors: list[dict[str, Any]] = []

    def _callback(hmonitor, hdc, lprect, data):
        rect = lprect.contents
        monitors.append({
            "index": len(monitors),
            "bbox": [rect.left, rect.top, rect.right, rect.bottom],
            "width": rect.right - rect.left,
            "height": rect.bottom - rect.top,
        })
        return 1

    try:
        proc = ctypes.WINFUNCTYPE(
            ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong,
            ctypes.POINTER(_RECT), ctypes.c_double,
        )(_callback)
        ctypes.windll.user32.EnumDisplayMonitors(0, 0, proc, 0)
    except Exception as exc:
        log.warning("EnumDisplayMonitors failed: %s", exc)
    return monitors or [{"index": 0, "bbox": [0, 0, 1920, 1080], "width": 1920, "height": 1080}]


def virtual_screen() -> tuple[int, int, int, int]:
    if not IS_WINDOWS:
        return 0, 0, 1920, 1080
    user32 = ctypes.windll.user32
    return (
        user32.GetSystemMetrics(76),  # SM_XVIRTUALSCREEN
        user32.GetSystemMetrics(77),  # SM_YVIRTUALSCREEN
        user32.GetSystemMetrics(78),  # SM_CXVIRTUALSCREEN
        user32.GetSystemMetrics(79),  # SM_CYVIRTUALSCREEN
    )


def monitor_bbox(index: int) -> tuple[int, int, int, int]:
    monitors = list_monitors()
    if 0 <= index < len(monitors):
        left, top, right, bottom = monitors[index]["bbox"]
        return left, top, right, bottom
    return virtual_screen()


def normalize_point(x: float, y: float) -> tuple[float, float]:
    """Clamp a normalized teacher-side coordinate to [0, 1]."""
    return min(1.0, max(0.0, float(x))), min(1.0, max(0.0, float(y)))


# --------------------------------------------------------------------------- #
# Mouse injection
# --------------------------------------------------------------------------- #
class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD), ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wt.ULONG)),
    ]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT)]

    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
INPUT_MOUSE = 0

_BUTTON_FLAGS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


def _send_mouse(flags: int, data: int = 0) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        event = _INPUT(type=INPUT_MOUSE)
        event.mi = _MOUSEINPUT(0, 0, data, flags, 0, None)
        sent = ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))
        return sent == 1
    except Exception as exc:
        log.warning("SendInput failed: %s", exc)
        return False


def mouse_move(nx: float, ny: float, monitor: int = -1,
               bbox: Optional[tuple[int, int, int, int]] = None) -> bool:
    """Move the real cursor to a normalized position in a screen/region."""
    if not IS_WINDOWS:
        return False
    x, y = normalize_point(nx, ny)
    left, top, right, bottom = bbox or monitor_bbox(monitor)
    px = int(left + x * max(1, right - left - 1))
    py = int(top + y * max(1, bottom - top - 1))
    return bool(ctypes.windll.user32.SetCursorPos(px, py))


def mouse_button(button: str, down: bool) -> bool:
    flags = _BUTTON_FLAGS.get(button)
    if not flags:
        return False
    return _send_mouse(flags[0] if down else flags[1])


def mouse_click(button: str = "left", double: bool = False, interval: float = 0.04) -> bool:
    ok = mouse_button(button, True)
    time.sleep(interval)
    ok = mouse_button(button, False) and ok
    if double:
        time.sleep(interval)
        ok = mouse_button(button, True) and ok
        time.sleep(interval)
        ok = mouse_button(button, False) and ok
    return ok


def mouse_scroll(delta: int) -> bool:
    return _send_mouse(MOUSEEVENTF_WHEEL, int(delta))


# --------------------------------------------------------------------------- #
# Input lock (low-level hooks)
# --------------------------------------------------------------------------- #
LLKHF_INJECTED = 0x10
LLMHF_INJECTED = 0x01
WM_QUIT = 0x0012

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
        ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(wt.ULONG)),
    ]


class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wt.POINT), ("mouseData", wt.DWORD), ("flags", wt.DWORD),
        ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(wt.ULONG)),
    ]


class InputBlocker:
    """Swallow physical keyboard/mouse while allowing injected events.

    Injected events (``SendInput``) carry the INJECTED flag, so the teacher can
    still move the student's cursor while the student's own keyboard/mouse is
    locked.  Auto-unlock after ``ttl_seconds`` is a safety net.
    """

    def __init__(self) -> None:
        self.active = False
        self._thread: Optional[threading.Thread] = None
        self._thread_id = 0
        self._kb_hook = None
        self._ms_hook = None
        self._kb_proc = None
        self._ms_proc = None
        self._ready = threading.Event()
        self._result: tuple[bool, str] = (False, "not started")
        self._lock = threading.RLock()
        self._timer: Optional[threading.Timer] = None
        self.on_expire: Optional[Callable[[], None]] = None

    def start(self, ttl_seconds: int = 0,
              on_expire: Optional[Callable[[], None]] = None) -> tuple[bool, str]:
        if not IS_WINDOWS:
            return False, "Windows only"
        with self._lock:
            if self.active:
                return True, "already locked"
            self.on_expire = on_expire
            self._ready.clear()
            self._result = (False, "hook thread did not start")
            self._thread = threading.Thread(
                target=self._run, name="input-blocker", daemon=True
            )
            self._thread.start()
        if not self._ready.wait(3.0):
            return False, "input hook timed out"
        ok, message = self._result
        if not ok:
            return False, message

        self.active = True
        if ttl_seconds > 0:
            self._timer = threading.Timer(ttl_seconds, self._expire)
            self._timer.daemon = True
            self._timer.start()
        return True, "input locked"

    def _run(self) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        try:
            user32.SetWindowsHookExW.argtypes = [
                ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD,
            ]
            user32.SetWindowsHookExW.restype = wt.HHOOK
            user32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
            user32.CallNextHookEx.restype = LRESULT
            user32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
            user32.UnhookWindowsHookEx.restype = wt.BOOL
            kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
            kernel32.GetModuleHandleW.restype = wt.HMODULE
            kernel32.GetCurrentThreadId.restype = wt.DWORD
            user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
            user32.PostThreadMessageW.restype = wt.BOOL

            self._thread_id = kernel32.GetCurrentThreadId()
            self._kb_proc = HOOKPROC(self._keyboard_callback)
            self._ms_proc = HOOKPROC(self._mouse_callback)
            hmod = kernel32.GetModuleHandleW(None)
            self._kb_hook = user32.SetWindowsHookExW(13, self._kb_proc, hmod, 0)
            self._ms_hook = user32.SetWindowsHookExW(14, self._ms_proc, hmod, 0)
            if not self._kb_hook or not self._ms_hook:
                error = kernel32.GetLastError()
                self._result = (False, f"SetWindowsHookEx failed (error {error})")
                self._ready.set()
                return

            self._result = (True, "hooks installed")
            # Create this thread's message queue before stop() can post WM_QUIT.
            peek = wt.MSG()
            user32.PeekMessageW(ctypes.byref(peek), None, 0, 0, 0)
            self._ready.set()
            msg = wt.MSG()
            while True:
                result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if result <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:
            log.exception("input hook crashed")
            self._result = (False, f"input hook error: {exc}")
            if not self._ready.is_set():
                self._ready.set()
        finally:
            self.active = False
            try:
                if self._kb_hook:
                    user32.UnhookWindowsHookEx(self._kb_hook)
                if self._ms_hook:
                    user32.UnhookWindowsHookEx(self._ms_hook)
            except Exception:
                pass
            self._kb_hook = self._ms_hook = None

    def _keyboard_callback(self, n_code, w_param, l_param):
        try:
            if n_code == 0 and self.active:
                info = ctypes.cast(l_param, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
                if not (info.flags & LLKHF_INJECTED):
                    return 1
        except Exception:
            pass
        return ctypes.windll.user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _mouse_callback(self, n_code, w_param, l_param):
        try:
            if n_code == 0 and self.active:
                info = ctypes.cast(l_param, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
                if not (info.flags & LLMHF_INJECTED):
                    return 1
        except Exception:
            pass
        return ctypes.windll.user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _expire(self) -> None:
        self.stop()
        callback, self.on_expire = self.on_expire, None
        if callback:
            try:
                callback()
            except Exception:
                log.exception("input unlock callback failed")

    def stop(self) -> bool:
        with self._lock:
            self.active = False
            if self._timer:
                self._timer.cancel()
                self._timer = None
            if self._thread_id:
                try:
                    ctypes.windll.user32.PostThreadMessageW(
                        self._thread_id, WM_QUIT, 0, 0
                    )
                except Exception:
                    pass
            thread = self._thread
            self._thread = None
        if thread and thread is not threading.current_thread():
            thread.join(timeout=1.5)
        return True


# --------------------------------------------------------------------------- #
# Power
# --------------------------------------------------------------------------- #
def build_power_command(mode: str, delay: int = 30, message: str = "") -> list[str]:
    """Pure command builder, unit-testable without touching the machine."""
    if mode not in ("shutdown", "restart"):
        raise ValueError("mode must be shutdown or restart")
    delay = int(delay)
    if not 0 <= delay <= 600:
        raise ValueError("delay must be 0..600 seconds")
    args = ["shutdown.exe", "/s" if mode == "shutdown" else "/r", "/t", str(delay)]
    if message:
        args += ["/c", str(message)[:200]]
    return args


def schedule_power(mode: str, delay: int = 30, message: str = "",
                   simulate: bool = False) -> tuple[bool, str]:
    try:
        args = build_power_command(mode, delay, message)
    except ValueError as exc:
        return False, str(exc)
    if simulate:
        log.info("[simulate] %s", args)
        return True, f"模拟执行：{' '.join(args)}"
    try:
        subprocess.Popen(args, creationflags=CREATE_NO_WINDOW)
        return True, f"已计划 {mode}，{delay} 秒后执行"
    except OSError as exc:
        return False, f"关机命令失败：{exc}"


def cancel_power(simulate: bool = False) -> tuple[bool, str]:
    if simulate:
        return True, "模拟执行：shutdown.exe /a"
    try:
        subprocess.Popen(
            ["shutdown.exe", "/a"], creationflags=CREATE_NO_WINDOW
        )
        return True, "已取消关机/重启"
    except OSError as exc:
        return False, f"取消失败：{exc}"


# --------------------------------------------------------------------------- #
# Network: remove the default route but keep the local subnet reachable
# --------------------------------------------------------------------------- #
def same_private_subnet(a: str, b: str) -> bool:
    """Conservative /24 check used to refuse a self-locking network cut."""
    try:
        net = ipaddress.ip_network(f"{a}/24", strict=False)
        return ipaddress.ip_address(b) in net
    except ValueError:
        return False


def local_ip_towards(host: str, port: int) -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect((host, port))
        return sock.getsockname()[0]
    except OSError:
        return ""
    finally:
        sock.close()


def _run_powershell(script: str, timeout: int = 20) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            [
                "powershell.exe", "-NoProfile", "-NonInteractive",
                "-ExecutionPolicy", "Bypass", "-Command", script,
            ],
            capture_output=True, text=True, timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, "", str(exc)


class NetworkGate:
    """Cut Internet access by deleting the IPv4 default route.

    The teacher console must be on the same /24 (default) so the existing TCP
    connection keeps working.  The original routes are saved first and restored
    on demand, on agent exit, or after a 2-minute control-channel timeout.
    """

    def __init__(self, state_path: str):
        self.state_path = state_path
        self._lock = threading.Lock()

    @property
    def blocked(self) -> bool:
        return os.path.isfile(self.state_path)

    def _read_state(self) -> dict[str, Any]:
        try:
            with open(self.state_path, encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def block(self, simulate: bool = False) -> tuple[bool, str]:
        with self._lock:
            if self.blocked:
                return True, "已经处于断网状态"
            if simulate:
                log.info("[simulate] remove default route")
                return True, "模拟断网：已删除默认路由（未实际执行）"

            script = (
                "$r = Get-NetRoute -DestinationPrefix '0.0.0.0/0' "
                "-ErrorAction SilentlyContinue | "
                "Select-Object ifIndex,NextHop,RouteMetric,InterfaceMetric; "
                "if ($r) { $r | ConvertTo-Json -Compress } else { '[]' }"
            )
            code, out, err = _run_powershell(script)
            if code != 0:
                return False, f"读取路由失败：{err or out}"
            try:
                routes = json.loads(out) if out else []
            except ValueError:
                return False, "路由表解析失败"
            if isinstance(routes, dict):
                routes = [routes]
            if not routes:
                return False, "未找到 IPv4 默认路由，可能已经断网"
            state = {"routes": routes, "blocked_at": time.time()}
            try:
                os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
                with open(self.state_path, "w", encoding="utf-8") as fh:
                    json.dump(state, fh, ensure_ascii=False, indent=2)
            except OSError as exc:
                return False, f"保存路由状态失败：{exc}"

            code, out, err = _run_powershell(
                "Remove-NetRoute -DestinationPrefix '0.0.0.0/0' "
                "-Confirm:$false -ErrorAction Stop"
            )
            if code != 0:
                try:
                    os.remove(self.state_path)
                except OSError:
                    pass
                return False, f"删除默认路由失败：{err or out}"
            log.warning("default route removed; LAN control remains")
            return True, "已断开外网，保留局域网控制"

    def restore(self, simulate: bool = False) -> tuple[bool, str]:
        with self._lock:
            state = self._read_state()
            routes = state.get("routes") or []
            if not routes:
                try:
                    if os.path.isfile(self.state_path):
                        os.remove(self.state_path)
                except OSError:
                    pass
                return True, "没有需要恢复的路由"
            if simulate:
                log.info("[simulate] restore %s", routes)
                return True, "模拟恢复网络（未实际执行）"

            failed = []
            for route in routes:
                gateway = str(route.get("NextHop") or "").strip()
                if_index = int(route.get("ifIndex") or 0)
                metric = int(route.get("RouteMetric") or 0)
                if not gateway or gateway == "0.0.0.0" or not if_index:
                    continue
                script = (
                    f"New-NetRoute -DestinationPrefix '0.0.0.0/0' "
                    f"-NextHop '{gateway}' -InterfaceIndex {if_index} "
                    f"-RouteMetric {metric} -ErrorAction Stop"
                )
                code, out, err = _run_powershell(script)
                if code != 0:
                    failed.append(f"{gateway}: {err or out}")
            if failed:
                return False, "部分路由恢复失败：" + "; ".join(failed)
            try:
                os.remove(self.state_path)
            except OSError:
                pass
            log.warning("default route restored")
            return True, "已恢复外网连接"


# --------------------------------------------------------------------------- #
# Misc
# --------------------------------------------------------------------------- #
def describe_session() -> dict[str, str]:
    try:
        user = os.environ.get("USERNAME") or ""
        computer = os.environ.get("COMPUTERNAME") or socket.gethostname()
        return {"hostname": computer, "username": user}
    except Exception:
        return {"hostname": "unknown", "username": ""}
