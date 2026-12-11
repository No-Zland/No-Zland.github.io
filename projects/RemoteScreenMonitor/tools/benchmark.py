"""Measure the real capture -> encode -> TCP pipeline.

The script starts a throw-away server socket, launches ``client.py`` against
it, and records frame timing/size for a few seconds.  It is intentionally
separate from the GUI so numbers are reproducible and do not include Tk
rendering.

Usage::

    python tools/benchmark.py --out benchmark.json
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import statistics
import subprocess
import sys
import time
from typing import Any

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import protocol as P  # noqa: E402

CLIENT = os.path.join(HERE, "client.py")


def run_once(fps: int, quality: int, width: int, seconds: float,
             region: str = "") -> dict[str, Any]:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    command = [
        sys.executable, CLIENT,
        "--headless",
        "--server", "127.0.0.1",
        "--port", str(port),
        "--fps", str(fps),
        "--quality", str(quality),
        "--scale-width", str(width),
        "--name", "BENCH",
        "--duration", str(seconds + 8),
    ]
    if region:
        command += ["--region", region]
    proc = subprocess.Popen(
        command,
        cwd=HERE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )

    listener.settimeout(20)
    try:
        sock, _ = listener.accept()
    except socket.timeout:
        proc.terminate()
        raise RuntimeError("client did not connect")

    sock.settimeout(20)
    stream = P.MessageStream(sock)
    try:
        header, _ = stream.read()
        if header.get("type") != P.HELLO:
            raise RuntimeError(f"expected hello, got {header.get('type')}")
        P.send_message(sock, {"type": P.WELCOME, "version": P.PROTOCOL_VERSION,
                              "server": "bench", "session": 1})
        P.send_message(sock, {"type": P.CONFIG, "fps": fps, "quality": quality,
                              "scale_width": width, "monitor": -1})

        started = time.time()
        warmup = 1.2
        arrivals: list[float] = []
        sizes: list[int] = []
        encode_ms: list[float] = []
        capture_ms: list[float] = []
        resolution = ""
        while True:
            header, payload = stream.read()
            if header.get("type") != P.FRAME:
                continue
            now = time.time()
            if now - started < warmup:
                continue
            arrivals.append(now)
            sizes.append(len(payload))
            encode_ms.append(float(header.get("encode_ms") or 0))
            capture_ms.append(float(header.get("capture_ms") or 0))
            resolution = f"{header.get('width')}x{header.get('height')}"
            if now - started >= warmup + seconds:
                break
    finally:
        try:
            P.send_message(sock, {"type": P.STOP})
        except OSError:
            pass
        sock.close()
        listener.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    if len(arrivals) < 3:
        raise RuntimeError("not enough frames received")

    span = arrivals[-1] - arrivals[0]
    intervals = [b - a for a, b in zip(arrivals, arrivals[1:])]
    total_bytes = sum(sizes)
    return {
        "fps_target": fps,
        "quality": quality,
        "scale_width": width,
        "resolution": resolution,
        "frames": len(arrivals),
        "fps": round((len(arrivals) - 1) / span, 2),
        "kbytes": round(total_bytes / len(sizes) / 1024, 1),
        "mbps": round(total_bytes * 8 / span / 1e6, 2),
        "encode_ms": round(statistics.mean(encode_ms), 1),
        "capture_ms": round(statistics.mean(capture_ms), 1),
        "interval_p95_ms": round(
            sorted(intervals)[max(0, int(len(intervals) * 0.95) - 1)] * 1000, 1
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=os.path.join(HERE, "benchmark.json"))
    parser.add_argument("--seconds", type=float, default=5.0)
    parser.add_argument("--region", default="",
                        help="capture rectangle x,y,w,h; empty = whole screen")
    args = parser.parse_args(argv)

    runs: list[dict[str, Any]] = []
    plan = (
        [("quality", q) for q in (45, 60, 75, 85, 92)]
        + [("fps", f) for f in (5, 10, 15, 20, 30)]
        + [("width", w) for w in (800, 1280, 1600, 1920)]
    )
    for kind, value in plan:
        fps, quality, width = 15, 75, 1280
        if kind == "quality":
            quality = value
        elif kind == "fps":
            fps = value
        else:
            width = value
        print(f"running {kind}={value} ...", flush=True)
        result = run_once(fps, quality, width, args.seconds, args.region)
        result["sweep"] = kind
        result["sweep_value"] = value
        result["region"] = args.region or "full-screen"
        runs.append(result)
        print(
            f"  {result['resolution']}  {result['fps']:.1f} fps  "
            f"{result['kbytes']:.0f} KB  {result['mbps']:.1f} Mbps  "
            f"enc {result['encode_ms']:.0f} ms",
            flush=True,
        )

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(runs, fh, ensure_ascii=False, indent=2)
    print(f"saved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
