"""Capture a few frames of a window into an animated GIF (blog demo)."""

from __future__ import annotations

import argparse
import time

from PIL import ImageGrab

from capture_window import (
    HWND_TOPMOST,
    SWP_NOACTIVATE,
    SWP_SHOWWINDOW,
    client_rect,
    find_windows,
    user32,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--title", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--move", default=None)
    parser.add_argument("--size", default=None)
    parser.add_argument("--frames", type=int, default=16)
    parser.add_argument("--interval", type=float, default=0.3)
    parser.add_argument("--width", type=int, default=900)
    args = parser.parse_args(argv)

    windows = find_windows(args.title)
    if not windows:
        print("window not found")
        return 1
    hwnd = windows[0][0]

    if args.move:
        x, y = (int(v) for v in args.move.split(","))
        w, h = (int(v) for v in args.size.split(",")) if args.size else (0, 0)
        user32.SetWindowPos(
            hwnd, HWND_TOPMOST, x, y, w, h, SWP_SHOWWINDOW | SWP_NOACTIVATE
        )
        time.sleep(0.4)
    user32.ShowWindow(hwnd, 9)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.6)

    frames = []
    for _ in range(args.frames):
        left, top, right, bottom = client_rect(hwnd)
        image = ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
        image = image.convert("RGB")
        if image.width > args.width:
            height = round(image.height * args.width / image.width)
            image = image.resize((args.width, height))
        frames.append(image)
        time.sleep(args.interval)

    frames[0].save(
        args.out,
        save_all=True,
        append_images=frames[1:],
        duration=int(args.interval * 1000),
        loop=0,
        optimize=True,
    )
    print(f"saved {args.out} {frames[0].size} x {len(frames)} frames")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
