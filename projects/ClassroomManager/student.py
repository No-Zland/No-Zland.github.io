"""ClassroomManager student agent (headless).

Runs in the logged-on student session, connects to the teacher console, streams
the screen only while the teacher is watching, and executes a small, fixed set
of classroom actions.

There is no student-facing window.  The agent is still a normal, visible
scheduled task / process to Windows administrators, and it writes an audit
friendly log; it does not hide itself, persist beyond its scheduled task, or
accept arbitrary shell commands.
"""

from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import os
import platform
import socket
import sys
import threading
import time
from io import BytesIO
from typing import Any, Optional

from PIL import Image, ImageGrab

import protocol as P
import winops

APP_VERSION = "1.0"
PROGRAM_DATA = os.environ.get("ProgramData", r"C:\ProgramData")
DEFAULT_HOME = os.path.join(PROGRAM_DATA, "ClassroomAgent")
STATE_HOME = os.path.join(
    os.environ.get("LOCALAPPDATA") or DEFAULT_HOME, "ClassroomAgent"
)
DEFAULT_CONFIG = os.path.join(DEFAULT_HOME, "config.json")
LOCAL_CONFIG = os.path.join(
    os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__)),
    "config.json",
)
log = logging.getLogger("classroom.agent")


class AuthError(Exception):
    pass


def find_config(explicit: Optional[str] = None) -> str:
    candidates = [
        explicit,
        os.environ.get("CLASSROOM_AGENT_CONFIG"),
        LOCAL_CONFIG,
        DEFAULT_CONFIG,
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return explicit or DEFAULT_CONFIG


def load_config(path: str) -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "server": "127.0.0.1",
        "port": P.DEFAULT_PORT,
        "token": "",
        "name": "",
        "simulate": False,
        "allow_input": True,
        "allow_power": True,
        "allow_network": True,
        "view_fps": 15,
        "view_quality": 75,
        "view_width": 1280,
    }
    try:
        with open(path, encoding="utf-8-sig") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            defaults.update(data)
    except (OSError, ValueError) as exc:
        log.warning("cannot read config %s: %s", path, exc)
    return defaults


def setup_logging(home: str, verbose: bool = False) -> None:
    handlers: list[logging.Handler] = []
    if verbose:
        handlers.append(logging.StreamHandler(sys.stdout))
    try:
        os.makedirs(home, exist_ok=True)
        path = os.path.join(home, "agent.log")
        handlers.append(
            logging.handlers.RotatingFileHandler(
                path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
            )
        )
    except OSError:
        pass
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers or [logging.NullHandler()],
    )


def _jpeg(image: Image.Image, width: int, quality: int) -> tuple[bytes, int, int]:
    if width and image.width > width:
        height = max(1, round(image.height * width / image.width))
        image = image.resize((width, height), Image.Resampling.BOX)
    if image.mode != "RGB":
        image = image.convert("RGB")
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=quality, optimize=False, subsampling=2)
    return buffer.getvalue(), image.width, image.height


class StudentAgent:
    def __init__(self, config: dict[str, Any]):
        self.host = str(config.get("server") or "127.0.0.1")
        self.port = int(config.get("port") or P.DEFAULT_PORT)
        self.token = str(config.get("token") or "")
        self.name = str(config.get("name") or platform.node() or "student")
        self.simulate = bool(config.get("simulate"))
        self.allow_input = bool(config.get("allow_input", True))
        self.allow_power = bool(config.get("allow_power", True))
        self.allow_network = bool(config.get("allow_network", True))

        self.fps = max(1, min(30, int(config.get("view_fps") or 15)))
        self.quality = max(30, min(95, int(config.get("view_quality") or 75)))
        self.width = max(0, min(2560, int(config.get("view_width") or 1280)))
        self.monitor = -1
        self.region: Optional[tuple[int, int, int, int]] = None
        region = config.get("region")
        if isinstance(region, (list, tuple)) and len(region) == 4:
            try:
                x, y, w, h = (int(v) for v in region)
                if w > 0 and h > 0:
                    self.region = (x, y, w, h)
            except (TypeError, ValueError):
                self.region = None

        self.stop_event = threading.Event()
        self.sock: Optional[socket.socket] = None
        self.stream: Optional[P.MessageStream] = None
        self.sock_lock = threading.RLock()
        self.send_lock = threading.RLock()
        self.viewing = False
        self.frames_sent = 0
        self.bytes_sent = 0
        self.last_contact = time.time()

        self.blocker = winops.InputBlocker()
        self.net = winops.NetworkGate(os.path.join(STATE_HOME, "net_state.json"))
        self.state: dict[str, Any] = {
            "locked": False,
            "net_blocked": self.net.blocked,
            "viewing": False,
            "simulate": self.simulate,
        }
        self._heartbeat_at = 0.0

    # -- connection lifecycle -------------------------------------------- #
    def run_forever(self) -> None:
        backoff = 1.0
        while not self.stop_event.is_set():
            try:
                self._connect_once()
                backoff = 1.0
            except AuthError as exc:
                log.error("authentication failed: %s", exc)
                self._sleep(10.0)
            except (P.ConnectionClosed, P.ProtocolError, OSError) as exc:
                if self.stop_event.is_set():
                    break
                log.warning("connection lost: %s", exc)
                self._sleep(backoff)
                backoff = min(backoff * 2, 30.0)
            finally:
                self._cleanup_session()

    def stop(self) -> None:
        self.stop_event.set()
        with self.sock_lock:
            sock = self.sock
        if sock:
            try:
                sock.close()
            except OSError:
                pass

    def _sleep(self, seconds: float) -> None:
        deadline = time.time() + seconds
        while not self.stop_event.is_set() and time.time() < deadline:
            time.sleep(0.1)

    def _cleanup_session(self) -> None:
        self.viewing = False
        self.state["viewing"] = False
        if self.blocker.active:
            self.blocker.stop()
            self.state["locked"] = False
        if not self.simulate:
            # Never leave a mouse button stuck down if the teacher vanished mid-drag.
            for button in ("left", "right", "middle"):
                winops.mouse_button(button, False)
        if self.net.blocked:
            ok, message = self.net.restore(self.simulate)
            log.info("network restore on disconnect: %s (%s)", ok, message)
            self.state["net_blocked"] = False
        with self.sock_lock:
            sock, self.sock = self.sock, None
        self.stream = None
        if sock:
            try:
                sock.close()
            except OSError:
                pass

    def _connect_once(self) -> None:
        log.info("connecting to %s:%s as %s", self.host, self.port, self.name)
        sock = socket.create_connection((self.host, self.port), timeout=8)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(15)
        with self.sock_lock:
            self.sock = sock
        stream = P.MessageStream(sock)
        self.stream = stream

        monitors = winops.list_monitors()
        hello = {
            "type": P.HELLO,
            "version": P.PROTOCOL_VERSION,
            "role": "student",
            "hostname": self.name,
            "username": os.environ.get("USERNAME", ""),
            "os": f"{platform.system()} {platform.release()}",
            "monitors": monitors,
            "capabilities": ["screen", "input", "mouse", "power", "network"],
            "token": self.token,
            "state": dict(self.state),
        }
        P.send_message(sock, hello)

        header, _ = stream.read()
        if header.get("type") == P.ERROR:
            raise AuthError(str(header.get("message") or "teacher rejected the agent"))
        if header.get("type") != P.WELCOME:
            raise P.ProtocolError(f"expected welcome, got {header.get('type')!r}")

        sock.settimeout(None)
        self.last_contact = time.time()
        log.info("connected to teacher %s:%s", self.host, self.port)
        self._session_loop()

    # -- message loop ----------------------------------------------------- #
    def _session_loop(self) -> None:
        assert self.stream is not None
        next_frame = time.perf_counter()
        while not self.stop_event.is_set():
            drained = 0
            while drained < 20:
                message = self.stream.poll(0.0)
                if not message:
                    break
                self._handle_message(*message)
                self.last_contact = time.time()
                drained += 1

            now = time.time()
            if now - self._heartbeat_at >= 5.0:
                self._heartbeat_at = now
                self._send(
                    {
                        "type": P.HEARTBEAT,
                        "ts": P.now_ms(),
                        "state": dict(self.state),
                    }
                )

            # Safety: a blocked default route must not outlive teacher contact.
            if self.state.get("net_blocked") and now - self.last_contact > 120:
                ok, message = self.net.restore(self.simulate)
                log.warning("network auto-restored after control timeout: %s (%s)", ok, message)
                self.state["net_blocked"] = False
                self._send_state("control timeout")

            if self.viewing:
                now_perf = time.perf_counter()
                if now_perf < next_frame:
                    time.sleep(min(0.02, next_frame - now_perf))
                    continue
                self._send_frame()
                next_frame += 1.0 / max(1, self.fps)
                if next_frame < now_perf - 1.0:
                    next_frame = now_perf
            else:
                message = self.stream.poll(0.05)
                if message:
                    self._handle_message(*message)
                    self.last_contact = time.time()

    def _send(self, header: dict[str, Any], payload: bytes = b"") -> None:
        with self.sock_lock:
            sock = self.sock
        if not sock:
            raise P.ConnectionClosed("not connected")
        with self.send_lock:
            P.send_message(sock, header, payload)

    # -- messages --------------------------------------------------------- #
    def _handle_message(self, header: dict[str, Any], payload: bytes) -> None:
        kind = header.get("type")
        if kind == P.HEARTBEAT:
            return
        if kind == P.PING:
            self._send({"type": P.PONG, "ts": header.get("ts")})
            return
        if kind == P.BYE:
            raise P.ConnectionClosed("teacher closed the session")
        if kind == P.ERROR:
            raise P.ProtocolError(str(header.get("message") or "teacher error"))
        if kind in (P.CMD, P.CONFIG, P.STOP):
            self._handle_command(header)
            return

    def _handle_command(self, header: dict[str, Any]) -> None:
        kind = header.get("type")
        if kind == P.CONFIG:
            cmd = "view_start"
        elif kind == P.STOP:
            cmd = "view_stop"
        else:
            cmd = str(header.get("cmd") or "")
        command_id = header.get("id")

        try:
            if cmd == "view_start":
                self._apply_view(header)
                self.viewing = True
                self.state["viewing"] = True
                self._ack(command_id, cmd, True, "开始推流")
            elif cmd == "view_stop":
                self.viewing = False
                self.state["viewing"] = False
                self._ack(command_id, cmd, True, "停止推流")
            elif cmd == "input_lock":
                self._lock_input(header, command_id)
            elif cmd == "input_unlock":
                self.blocker.stop()
                if not self.simulate:
                    for button in ("left", "right", "middle"):
                        winops.mouse_button(button, False)
                self.state["locked"] = False
                self._ack(command_id, cmd, True, "已解锁键鼠")
            elif cmd == "mouse":
                self._mouse(header)
            elif cmd == "power":
                self._power(header, command_id)
            elif cmd == "power_cancel":
                ok, message = winops.cancel_power(self.simulate)
                self._ack(command_id, cmd, ok, message)
            elif cmd == "net":
                self._network(header, command_id)
            elif cmd in ("ping", "sync"):
                self._ack(command_id, cmd, True, "ok")
            else:
                self._ack(command_id, cmd, False, f"未知命令：{cmd}")
        except Exception as exc:
            log.exception("command %s failed", cmd)
            self._ack(command_id, cmd, False, str(exc))

    def _apply_view(self, header: dict[str, Any]) -> None:
        try:
            self.fps = max(1, min(30, int(header.get("fps", self.fps))))
            self.quality = max(30, min(95, int(header.get("quality", self.quality))))
            self.width = max(0, min(2560, int(header.get("scale_width", self.width))))
            self.monitor = int(header.get("monitor", self.monitor))
        except (TypeError, ValueError):
            pass

    def _lock_input(self, header: dict[str, Any], command_id: Any) -> None:
        if not self.allow_input:
            self._ack(command_id, "input_lock", False, "本机策略禁止锁定键鼠")
            return
        try:
            ttl = int(header.get("ttl", 600))
        except (TypeError, ValueError):
            ttl = 600
        ttl = max(30, min(3600, ttl))
        if self.simulate:
            self.state["locked"] = True
            self._ack(command_id, "input_lock", True, "模拟锁定键鼠（未实际拦截）")
            self._send_state("locked")
            return
        ok, message = self.blocker.start(ttl, self._on_input_expired)
        self.state["locked"] = bool(ok)
        self._ack(command_id, "input_lock", ok, message)
        if ok:
            self._send_state("locked")

    def _on_input_expired(self) -> None:
        self.state["locked"] = False
        log.info("input lock expired")
        try:
            self._send_state("ttl")
        except Exception:
            pass

    def _mouse(self, header: dict[str, Any]) -> None:
        if not self.allow_input or self.simulate:
            return
        action = str(header.get("action") or "")
        try:
            monitor = int(header.get("monitor", -1))
        except (TypeError, ValueError):
            monitor = -1
        if action == "move":
            bbox = (self.region[0], self.region[1],
                    self.region[0] + self.region[2],
                    self.region[1] + self.region[3]) if self.region else None
            winops.mouse_move(float(header.get("x", 0)), float(header.get("y", 0)),
                              monitor, bbox=bbox)
        elif action in ("down", "up"):
            winops.mouse_button(str(header.get("button") or "left"), action == "down")
        elif action == "click":
            winops.mouse_click(
                str(header.get("button") or "left"),
                bool(header.get("double")),
            )
        elif action == "scroll":
            winops.mouse_scroll(int(header.get("delta", 0)))

    def _power(self, header: dict[str, Any], command_id: Any) -> None:
        if not self.allow_power:
            self._ack(command_id, "power", False, "本机策略禁止关机/重启")
            return
        mode = str(header.get("mode") or "shutdown")
        try:
            delay = int(header.get("delay", 30))
        except (TypeError, ValueError):
            delay = 30
        message = str(header.get("message") or "课堂管理：计算机将在 30 秒后关闭")
        ok, result = winops.schedule_power(mode, delay, message, self.simulate)
        self._ack(command_id, "power", ok, result)

    def _network(self, header: dict[str, Any], command_id: Any) -> None:
        if not self.allow_network:
            self._ack(command_id, "net", False, "本机策略禁止断网操作")
            return
        want_block = bool(header.get("block"))
        if want_block:
            if self.host in ("127.0.0.1", "localhost") and not self.simulate:
                self._ack(command_id, "net", False, "教师端是本机回环地址，拒绝断网")
                return
            local = winops.local_ip_towards(self.host, self.port)
            try:
                teacher_ip = socket.gethostbyname(self.host)
            except OSError:
                teacher_ip = self.host
            if local and not winops.same_private_subnet(local, teacher_ip) and not header.get("force"):
                self._ack(
                    command_id, "net", False,
                    f"本机 {local} 与教师端 {teacher_ip} 不在同一 /24 网段，断网会失去控制",
                )
                return
        ok, message = (
            self.net.block(self.simulate) if want_block else self.net.restore(self.simulate)
        )
        self.state["net_blocked"] = want_block if self.simulate else self.net.blocked
        self._ack(command_id, "net", ok, message)
        self._send_state("network")

    # -- outgoing --------------------------------------------------------- #
    def _ack(self, command_id: Any, cmd: str, ok: bool, message: str) -> None:
        self._send(
            {
                "type": P.ACK,
                "id": command_id,
                "cmd": cmd,
                "ok": ok,
                "message": message,
                "state": dict(self.state),
                "ts": P.now_ms(),
            }
        )

    def _send_state(self, reason: str) -> None:
        self._send(
            {
                "type": P.STATE,
                "reason": reason,
                "state": dict(self.state),
                "ts": P.now_ms(),
            }
        )

    def _send_frame(self) -> None:
        started = time.perf_counter()
        try:
            if self.region:
                x, y, w, h = self.region
                bbox = (x, y, x + w, y + h)
            else:
                bbox = winops.monitor_bbox(self.monitor)
            image = ImageGrab.grab(bbox=bbox, all_screens=True)
        except OSError as exc:
            log.warning("screen capture failed: %s", exc)
            time.sleep(0.5)
            return
        captured = time.perf_counter()
        payload, width, height = _jpeg(image, self.width, self.quality)
        encoded = time.perf_counter()
        header = {
            "type": P.FRAME,
            "seq": self.frames_sent,
            "ts": P.now_ms(),
            "width": width,
            "height": height,
            "monitor": self.monitor,
            "quality": self.quality,
            "capture_ms": round((captured - started) * 1000, 1),
            "encode_ms": round((encoded - captured) * 1000, 1),
        }
        self._send(header, payload)
        self.frames_sent += 1
        self.bytes_sent += len(payload)


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ClassroomManager student agent")
    parser.add_argument("--config", default=None)
    parser.add_argument("--server", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--token", default=None)
    parser.add_argument("--name", default=None)
    parser.add_argument("--region", default=None,
                        help="capture rectangle x,y,w,h instead of the whole screen")
    parser.add_argument("--simulate", action="store_true",
                        help="log actions instead of locking input / changing routes / shutting down")
    parser.add_argument("--duration", type=float, default=0.0,
                        help="exit after N seconds (tests)")
    parser.add_argument("--restore-network", action="store_true",
                        help="restore the saved default route and exit")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    if os.name != "nt":
        print("ClassroomManager student agent requires Windows.", file=sys.stderr)
        return 2

    config_path = find_config(args.config)
    if args.restore_network:
        setup_logging(STATE_HOME, args.verbose)
        gate = winops.NetworkGate(os.path.join(STATE_HOME, "net_state.json"))
        ok, message = gate.restore(args.simulate)
        print(message)
        return 0 if ok else 1

    config = load_config(config_path)
    for key in ("server", "port", "token", "name"):
        value = getattr(args, key)
        if value is not None:
            config[key] = value
    if args.simulate:
        config["simulate"] = True
    if args.region:
        try:
            parts = [int(p.strip()) for p in args.region.split(",")]
            if len(parts) != 4 or parts[2] <= 0 or parts[3] <= 0:
                raise ValueError
            config["region"] = parts
        except ValueError:
            print("--region must look like x,y,w,h", file=sys.stderr)
            return 2

    setup_logging(STATE_HOME, args.verbose)
    winops.enable_dpi_awareness()

    agent = StudentAgent(config)
    if args.duration > 0:
        timer = threading.Timer(args.duration, agent.stop)
        timer.daemon = True
        timer.start()

    log.info("ClassroomManager student agent %s starting (config=%s, simulate=%s)",
             APP_VERSION, config_path, agent.simulate)
    try:
        agent.run_forever()
    except KeyboardInterrupt:
        pass
    finally:
        agent.stop()
        agent._cleanup_session()
        log.info("agent stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
