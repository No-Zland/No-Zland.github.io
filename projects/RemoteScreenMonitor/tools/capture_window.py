"""Move and capture a top-level window - a dev helper for blog screenshots.

Example::

    python tools/capture_window.py --title "Remote Screen Monitor" \
        --move 1360,40 --out ../assets/server-gui.png
"""

from __future__ import annotations

import argparse
import ctypes
import sys
import time
from ctypes import wintypes

from PIL import ImageGrab

user32 = ctypes.windll.user32

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, ctypes.c_uint,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClientRect.restype = wintypes.BOOL
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ClientToScreen.restype = wintypes.BOOL

HWND_TOPMOST = wintypes.HWND(-1)
SWP_SHOWWINDOW = 0x0040
SWP_NOACTIVATE = 0x0010

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def find_windows(needle: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        if needle.lower() in buffer.value.lower():
            found.append((hwnd, buffer.value))
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return found


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Visible frame bounds (DWM), excluding the invisible resize/shadow ring."""
    rect = wintypes.RECT()
    try:
        dwmapi = ctypes.windll.dwmapi
        dwmapi.DwmGetWindowAttribute.argtypes = [
            wintypes.HWND, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint,
        ]
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
        result = dwmapi.DwmGetWindowAttribute(
            hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)  # DWMWA_EXTENDED_FRAME_BOUNDS
        )
        if result == 0 and rect.right > rect.left:
            return rect.left, rect.top, rect.right, rect.bottom
    except Exception:
        pass
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def client_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Client area in screen coordinates: no OS title bar, no shadow."""
    rect = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    point = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(point))
    return point.x, point.y, point.x + rect.right, point.y + rect.bottom


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--title", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--move", default=None, help="x,y position")
    parser.add_argument("--size", default=None, help="w,h")
    parser.add_argument("--inset", type=int, default=0, help="crop N px from every edge")
    parser.add_argument("--client-area", action="store_true",
                        help="capture only the app content, without the OS title bar")
    args = parser.parse_args(argv)

    windows = find_windows(args.title)
    if not windows:
        print(f"window not found: {args.title}", file=sys.stderr)
        return 1
    hwnd, title = windows[0]
    print(f"found: {title} ({hwnd})")

    if args.move:
        x, y = (int(v) for v in args.move.split(","))
        w, h = (int(v) for v in args.size.split(",")) if args.size else (0, 0)
        ok = user32.SetWindowPos(
            hwnd, HWND_TOPMOST, x, y, w, h, SWP_SHOWWINDOW | SWP_NOACTIVATE
        )
        print(f"SetWindowPos ok={bool(ok)}")
        time.sleep(0.4)

    user32.ShowWindow(hwnd, 9)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.6)

    left, top, right, bottom = (
        client_rect(hwnd) if args.client_area else window_rect(hwnd)
    )
    inset = max(0, args.inset)
    box = (left + inset, top + inset, right - inset, bottom - inset)
    image = ImageGrab.grab(bbox=box, all_screens=True)
    image.save(args.out)
    print(f"saved {args.out} {image.size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
