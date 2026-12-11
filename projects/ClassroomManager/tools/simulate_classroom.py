"""End-to-end simulation: real student process, fake teacher, simulated actions.

This never locks input, changes routes, or shuts anything down.  It verifies the
handshake, screen frames and command/ACK path (the student runs with
``--simulate``).
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from typing import Any, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import protocol as P  # noqa: E402

STUDENT = os.path.join(HERE, "student.py")


def send_cmd(sock: socket.socket, cmd: str, cid: str, **params: Any) -> None:
    P.send_message(sock, {"type": P.CMD, "cmd": cmd, "id": cid, **params})


def wait_ack(stream: P.MessageStream, cid: str, timeout: float = 8.0,
             frames: Optional[list[int]] = None) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        header, payload = stream.read()
        if header.get("type") == P.FRAME:
            if frames is not None:
                frames.append(len(payload))
            continue
        if header.get("type") == P.ACK and header.get("id") == cid:
            return header
        if header.get("type") == P.STATE:
            continue
    raise TimeoutError(f"no ACK for {cid}")


def main() -> int:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        [
            sys.executable, STUDENT,
            "--server", "127.0.0.1", "--port", str(port),
            "--token", "sim-token", "--name", "SIM-STUDENT",
            "--simulate", "--duration", "40",
        ],
        cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )

    results: dict[str, Any] = {}
    listener.settimeout(20)
    try:
        sock, _ = listener.accept()
        sock.settimeout(20)
        stream = P.MessageStream(sock)

        hello, _ = stream.read()
        assert hello.get("type") == P.HELLO, hello
        assert hello.get("role") == "student", hello
        assert hello.get("token") == "sim-token", "token mismatch"
        results["hello"] = {
            "role": hello.get("role"),
            "hostname": hello.get("hostname"),
            "monitors": len(hello.get("monitors") or []),
        }
        P.send_message(sock, {
            "type": P.WELCOME, "version": P.PROTOCOL_VERSION,
            "server": "SIM-TEACHER", "session": 1,
        })

        frames: list[int] = []
        send_cmd(sock, "view_start", "1-1", fps=10, quality=70,
                 scale_width=960, monitor=-1)
        ack = wait_ack(stream, "1-1", frames=frames)
        assert ack["ok"], ack
        deadline = time.time() + 2.0
        while time.time() < deadline:
            header, payload = stream.read()
            if header.get("type") == P.FRAME:
                frames.append(len(payload))
        results["frames"] = {
            "count": len(frames),
            "avg_kb": round(sum(frames) / max(1, len(frames)) / 1024, 1),
        }

        send_cmd(sock, "input_lock", "1-2", ttl=120)
        ack = wait_ack(stream, "1-2")
        results["input_lock"] = {"ok": ack["ok"], "locked": ack["state"]["locked"]}

        send_cmd(sock, "mouse", "1-3", action="move", x=0.5, y=0.5, monitor=-1)
        send_cmd(sock, "mouse", "1-4", action="click", button="left")
        time.sleep(0.2)

        send_cmd(sock, "power", "1-5", mode="shutdown", delay=30,
                 message="simulation only")
        ack = wait_ack(stream, "1-5")
        results["power"] = {"ok": ack["ok"], "message": ack["message"]}

        send_cmd(sock, "power_cancel", "1-6")
        ack = wait_ack(stream, "1-6")
        results["power_cancel"] = {"ok": ack["ok"], "message": ack["message"]}

        send_cmd(sock, "net", "1-7", block=True)
        ack = wait_ack(stream, "1-7")
        results["net_block"] = {"ok": ack["ok"], "blocked": ack["state"]["net_blocked"]}

        send_cmd(sock, "net", "1-8", block=False)
        ack = wait_ack(stream, "1-8")
        results["net_restore"] = {"ok": ack["ok"], "blocked": ack["state"]["net_blocked"]}

        send_cmd(sock, "input_unlock", "1-9")
        ack = wait_ack(stream, "1-9")
        results["input_unlock"] = {"ok": ack["ok"], "locked": ack["state"]["locked"]}

        send_cmd(sock, "view_stop", "1-10")
        ack = wait_ack(stream, "1-10")
        results["view_stop"] = {"ok": ack["ok"]}

        P.send_message(sock, {"type": P.BYE})
        sock.close()
    finally:
        listener.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    results["ok"] = (
        results["frames"]["count"] >= 5
        and results["input_lock"]["ok"]
        and results["power"]["ok"]
        and results["net_block"]["ok"]
        and results["net_restore"]["ok"]
    )
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if results["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
