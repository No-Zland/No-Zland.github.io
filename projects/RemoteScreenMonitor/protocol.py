"""RemoteScreenMonitor wire protocol (v2).

Every message on the wire is a length-prefixed JSON header followed by an
optional binary payload::

    +------------------+-------------------------+-------------------+
    | header_len: u32  | header: JSON (UTF-8)    | payload: N bytes  |
    | 4 bytes, BE      | header_len bytes        | payload_len bytes |
    +------------------+-------------------------+-------------------+

The header always carries ``type`` and ``payload_len``.  A frame header looks
like this::

    {
      "type": "frame",
      "payload_len": 48213,
      "seq": 128,
      "ts": 1764567890123,
      "width": 1280,
      "height": 800,
      "monitor": -1,
      "quality": 80,
      "encode_ms": 7.4
    }

Using one self-describing header per frame removes the two round trips of the
original ``size\\n -> ok -> bytes -> ok`` protocol: frames can be streamed
back-to-back and the receiver never has to guess where one image ends.
"""

from __future__ import annotations

import hmac
import json
import select
import socket
import struct
import time
from typing import Any

PROTOCOL_VERSION = 2
DEFAULT_PORT = 10061
DEFAULT_HOST = "127.0.0.1"

MAX_HEADER_BYTES = 64 * 1024
MAX_PAYLOAD_BYTES = 8 * 1024 * 1024
MAX_FRAME_BYTES = 4 * 1024 * 1024

# Message types
HELLO = "hello"
WELCOME = "welcome"
CONFIG = "config"
FRAME = "frame"
STOP = "stop"
BYE = "bye"
PING = "ping"
PONG = "pong"
ERROR = "error"

_HEADER_LEN = struct.Struct("!I")
_JPEG_MAGIC = b"\xff\xd8"


class ProtocolError(Exception):
    """The peer sent something that does not follow the protocol."""


class ConnectionClosed(ConnectionError):
    """The peer closed the TCP connection."""


def now_ms() -> int:
    """Wall-clock milliseconds, used only for latency display."""
    return int(time.time() * 1000)


def encode_message(header: dict[str, Any], payload: bytes = b"") -> bytes:
    """Serialize one message.  ``payload_len`` is always set by us."""
    if not isinstance(header, dict):
        raise ProtocolError("header must be a dict")
    kind = header.get("type")
    if not isinstance(kind, str) or not kind:
        raise ProtocolError("header.type must be a non-empty string")

    payload = payload or b""
    if len(payload) > MAX_PAYLOAD_BYTES:
        raise ProtocolError(
            f"payload too large: {len(payload)} > {MAX_PAYLOAD_BYTES}"
        )

    body = dict(header)
    body["payload_len"] = len(payload)
    try:
        raw = json.dumps(
            body, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ProtocolError(f"header is not JSON serialisable: {exc}") from exc

    if len(raw) > MAX_HEADER_BYTES:
        raise ProtocolError(f"header too large: {len(raw)} > {MAX_HEADER_BYTES}")
    return _HEADER_LEN.pack(len(raw)) + raw + payload


def send_message(sock: socket.socket, header: dict[str, Any], payload: bytes = b"") -> None:
    sock.sendall(encode_message(header, payload))


def recv_exact(sock: socket.socket, size: int) -> bytes:
    """Read exactly ``size`` bytes or raise :class:`ConnectionClosed`."""
    chunks = []
    remaining = size
    while remaining:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ConnectionClosed("peer closed the connection")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_message(sock: socket.socket) -> tuple[dict[str, Any], bytes]:
    """Read and validate one message from ``sock``."""
    (header_len,) = _HEADER_LEN.unpack(recv_exact(sock, 4))
    return _read_body(sock, header_len)


def _read_body(sock: socket.socket, header_len: int) -> tuple[dict[str, Any], bytes]:
    if header_len == 0 or header_len > MAX_HEADER_BYTES:
        raise ProtocolError(f"invalid header length: {header_len}")
    raw = recv_exact(sock, header_len)
    try:
        header = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError(f"header is not valid UTF-8 JSON: {exc}") from exc
    if not isinstance(header, dict):
        raise ProtocolError("header must be a JSON object")

    payload_len = header.get("payload_len", 0)
    if isinstance(payload_len, bool) or not isinstance(payload_len, int):
        raise ProtocolError("payload_len must be an integer")
    if payload_len < 0 or payload_len > MAX_PAYLOAD_BYTES:
        raise ProtocolError(
            f"invalid payload length: {payload_len} (max {MAX_PAYLOAD_BYTES})"
        )

    payload = recv_exact(sock, payload_len) if payload_len else b""
    return header, payload


class MessageStream:
    """Buffered reader for a stream of messages.

    ``read()`` blocks until a full message arrives.  ``poll()`` is used by the
    client between frames to look for ``stop`` / ``config`` control messages
    without blocking the capture loop.
    """

    def __init__(self, sock: socket.socket, max_payload: int = MAX_PAYLOAD_BYTES):
        self.sock = sock
        self.max_payload = max_payload
        self._buf = bytearray()

    def _fill(self, size: int) -> None:
        while len(self._buf) < size:
            chunk = self.sock.recv(max(4096, size - len(self._buf)))
            if not chunk:
                raise ConnectionClosed("peer closed the connection")
            self._buf.extend(chunk)

    def _take(self, size: int) -> bytes:
        if size == 0:
            return b""
        self._fill(size)
        out = bytes(self._buf[:size])
        del self._buf[:size]
        return out

    def read(self) -> tuple[dict[str, Any], bytes]:
        (header_len,) = _HEADER_LEN.unpack(self._take(4))
        return self._read_body(header_len)

    def _read_body(self, header_len: int) -> tuple[dict[str, Any], bytes]:
        if header_len == 0 or header_len > MAX_HEADER_BYTES:
            raise ProtocolError(f"invalid header length: {header_len}")
        raw = self._take(header_len)
        try:
            header = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProtocolError(f"header is not valid UTF-8 JSON: {exc}") from exc
        if not isinstance(header, dict):
            raise ProtocolError("header must be a JSON object")

        payload_len = header.get("payload_len", 0)
        if isinstance(payload_len, bool) or not isinstance(payload_len, int):
            raise ProtocolError("payload_len must be an integer")
        if payload_len < 0 or payload_len > self.max_payload:
            raise ProtocolError(f"invalid payload length: {payload_len}")
        return header, self._take(payload_len)

    def poll(self, timeout: float = 0.0) -> tuple[dict[str, Any], bytes] | None:
        """Return one message if one is ready, else ``None``."""
        if len(self._buf) >= 4:
            (header_len,) = _HEADER_LEN.unpack(bytes(self._buf[:4]))
            # Only parse when the whole message is already buffered; otherwise
            # fall through to select() and let read() block for the rest.
            need = 4 + header_len
            if header_len <= MAX_HEADER_BYTES and len(self._buf) >= need:
                raw_header = bytes(self._buf[4:need])
                try:
                    header = json.loads(raw_header.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    return self.read()
                payload_len = header.get("payload_len", 0) if isinstance(header, dict) else 0
                if isinstance(payload_len, int) and 0 <= payload_len <= self.max_payload:
                    if len(self._buf) >= need + payload_len:
                        return self.read()

        ready, _, _ = select.select([self.sock], [], [], timeout)
        if not ready:
            return None
        return self.read()


def validate_frame_header(header: dict[str, Any], payload: bytes) -> tuple[int, int]:
    """Check a frame header/payload pair before handing it to the UI."""
    if header.get("type") != FRAME:
        raise ProtocolError(f"expected frame, got {header.get('type')!r}")
    if len(payload) > MAX_FRAME_BYTES:
        raise ProtocolError(f"frame too large: {len(payload)} bytes")
    if not payload.startswith(_JPEG_MAGIC):
        raise ProtocolError("frame payload is not a JPEG image")

    width = header.get("width")
    height = header.get("height")
    for name, value in (("width", width), ("height", height)):
        if isinstance(value, bool) or not isinstance(value, int) or not 0 < value <= 16384:
            raise ProtocolError(f"invalid frame {name}: {value!r}")
    return width, height


def token_matches(expected: str | None, supplied: Any) -> bool:
    """Constant-time shared-token check.  An empty token disables auth."""
    if not expected:
        return True
    if not isinstance(supplied, str):
        return False
    return hmac.compare_digest(expected, supplied)


def describe_config(cfg: dict[str, Any]) -> str:
    """One-line summary used in logs and the status bar."""
    return (
        f"fps={cfg.get('fps')} quality={cfg.get('quality')} "
        f"width={cfg.get('scale_width') or 'native'} monitor={cfg.get('monitor', -1)}"
    )
