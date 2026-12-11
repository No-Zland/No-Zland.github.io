"""Synthetic 'work desktop' used for demo screenshots.

It contains no personal data - every number, name and log line is generated -
so the screen-capture pipeline can be demonstrated without exposing the real
desktop.  The client is pointed at this window with ``--region``.
"""

from __future__ import annotations

import argparse
import ctypes
import math
import random
import time
import tkinter as tk

BG = "#0b1220"
SIDEBAR = "#0d1728"
PANEL = "#111b2e"
BORDER = "#1f2d45"
TEXT = "#e2e8f0"
MUTED = "#94a3b8"
CYAN = "#22d3ee"
VIOLET = "#8b5cf6"
GREEN = "#34d399"
AMBER = "#fbbf24"
RED = "#f87171"

CHINESE = "Microsoft YaHei UI"
MONO = "Consolas"


class DemoApp:
    def __init__(self, root: tk.Tk, width: int, height: int):
        self.root = root
        self.width = width
        self.height = height
        self.values = [40 + 18 * math.sin(i / 6) + random.random() * 8 for i in range(48)]
        self.phase = 0

        root.overrideredirect(True)
        root.title("OPS Data Workspace")
        root.geometry(f"{width}x{height}+0+0")
        root.configure(bg=BG)
        root.attributes("-topmost", True)
        self.canvas = tk.Canvas(root, width=width, height=height, bg=BG, highlightthickness=0)
        self.canvas.pack()

        self._draw_static()
        self._draw_sidebar()
        self._draw_kpis()
        self._draw_tasks()
        self._draw_logs()
        self._draw_chart()
        self._tick()

    # -- static chrome ---------------------------------------------------- #
    def _draw_static(self) -> None:
        c = self.canvas
        c.create_rectangle(0, 0, self.width, 64, fill="#0d1728", outline="")
        c.create_rectangle(0, 63, self.width, 64, fill=BORDER, outline="")
        c.create_text(26, 20, text="OPS", anchor="nw", fill="#06121f",
                      font=(CHINESE, 13, "bold"))
        c.create_rectangle(18, 12, 70, 50, fill=CYAN, outline="")
        c.create_text(26, 20, text="OPS", anchor="nw", fill="#06121f",
                      font=(CHINESE, 13, "bold"))
        c.create_text(84, 20, text="数据工作台", anchor="nw", fill=TEXT,
                      font=(CHINESE, 13, "bold"))
        c.create_text(84, 42, text="生产环境 · 只读", anchor="nw", fill=MUTED,
                      font=(CHINESE, 8))
        c.create_oval(1030, 24, 1040, 34, fill=GREEN, outline="")
        c.create_text(1050, 22, text="全部系统正常", anchor="nw", fill=GREEN,
                      font=(CHINESE, 9))
        self.clock = c.create_text(1240, 44, text="", anchor="ne", fill=MUTED,
                                   font=(MONO, 8))

        # main background
        c.create_rectangle(190, 64, self.width, self.height, fill=BG, outline="")
        c.create_text(210, 88, text="实时运行概览", anchor="nw", fill=TEXT,
                      font=(CHINESE, 16, "bold"))
        c.create_text(210, 116, text="最近 4 小时 · 每 30 秒刷新", anchor="nw", fill=MUTED,
                      font=(CHINESE, 8))

    def _draw_sidebar(self) -> None:
        c = self.canvas
        c.create_rectangle(0, 64, 190, self.height, fill=SIDEBAR, outline="")
        c.create_rectangle(189, 64, 190, self.height, fill=BORDER, outline="")
        c.create_text(24, 92, text="工作区", anchor="nw", fill="#475569",
                      font=(CHINESE, 8))
        items = [("▦", "概览", True), ("◉", "实时监控", False), ("▤", "任务队列", False),
                 ("◫", "日志检索", False), ("⚙", "设置", False)]
        y = 118
        for icon, label, active in items:
            if active:
                c.create_rectangle(12, y - 8, 178, y + 26, fill="#16233a", outline="")
                c.create_rectangle(12, y - 8, 15, y + 26, fill=CYAN, outline="")
            c.create_text(28, y, text=icon, anchor="nw", fill=CYAN if active else MUTED,
                          font=(CHINESE, 11))
            c.create_text(54, y + 1, text=label, anchor="nw",
                          fill=TEXT if active else MUTED, font=(CHINESE, 10))
            y += 44

        c.create_text(24, 640, text="集群", anchor="nw", fill="#475569",
                      font=(CHINESE, 8))
        for i, (name, ok) in enumerate([("edge-01", True), ("edge-02", True), ("worker-03", False)]):
            yy = 666 + i * 24
            c.create_oval(24, yy + 4, 32, yy + 12, fill=GREEN if ok else AMBER, outline="")
            c.create_text(42, yy, text=name, anchor="nw", fill=MUTED, font=(MONO, 8))
        c.create_text(24, 736, text="v3.8.1 · build 20261130", anchor="nw",
                      fill="#475569", font=(MONO, 7))

    # -- cards ------------------------------------------------------------ #
    def _draw_kpis(self) -> None:
        c = self.canvas
        cards = [
            ("请求量 / 小时", "128.4k", "+12.6%", CYAN),
            ("P95 延迟", "86 ms", "-8 ms", GREEN),
            ("错误率", "0.12%", "-0.03%", VIOLET),
            ("在线设备", "1,284", "+36", AMBER),
        ]
        x = 210
        self.kpi_values = []
        for title, value, delta, color in cards:
            c.create_rectangle(x, 140, x + 240, 240, fill=PANEL, outline=BORDER)
            c.create_rectangle(x, 140, x + 240, 143, fill=color, outline="")
            c.create_text(x + 18, 156, text=title, anchor="nw", fill=MUTED,
                          font=(CHINESE, 9))
            item = c.create_text(x + 18, 180, text=value, anchor="nw", fill=TEXT,
                                 font=(MONO, 22, "bold"))
            self.kpi_values.append((item, value))
            c.create_text(x + 18, 220, text=delta, anchor="nw", fill=color,
                          font=(MONO, 8))
            c.create_text(x + 220, 220, text="较昨日", anchor="ne", fill="#475569",
                          font=(CHINESE, 7))
            x += 255

    # -- chart ------------------------------------------------------------ #
    def _draw_chart(self) -> None:
        c = self.canvas
        left, top, right, bottom = 210, 270, 930, 570
        c.create_rectangle(left, top, right, bottom, fill=PANEL, outline=BORDER)
        c.create_text(left + 18, top + 16, text="请求量 / 分钟", anchor="nw",
                      fill=TEXT, font=(CHINESE, 10, "bold"))
        c.create_text(right - 18, top + 16, text="live", anchor="ne", fill=GREEN,
                      font=(MONO, 8))
        for i, label in enumerate(["09:00", "10:00", "11:00", "12:00", "13:00"]):
            x = left + 40 + i * (right - left - 60) / 4
            c.create_text(x, bottom - 18, text=label, anchor="n", fill="#475569",
                          font=(MONO, 7))
        for i in range(4):
            y = top + 60 + i * 55
            c.create_line(left + 40, y, right - 20, y, fill="#1b2a42", dash=(2, 4))
            c.create_text(left + 30, y, text=f"{120 - i * 30}", anchor="e",
                          fill="#475569", font=(MONO, 7))
        self.chart = (left + 40, top + 60, right - 20, bottom - 40)

    def _redraw_chart(self) -> None:
        c = self.canvas
        if hasattr(self, "_chart_line"):
            c.delete(self._chart_line)
            c.delete(self._chart_area)
        left, top, right, bottom = self.chart
        n = len(self.values)
        points = []
        for i, value in enumerate(self.values):
            x = left + (right - left) * i / (n - 1)
            y = bottom - (bottom - top) * min(1.0, max(0.0, value / 100))
            points.extend([x, y])
        area = points + [right, bottom, left, bottom]
        self._chart_area = c.create_polygon(area, fill="#0c3b52", outline="")
        self._chart_line = c.create_line(points, fill=CYAN, width=2, smooth=True)

    # -- right panel ------------------------------------------------------ #
    def _draw_tasks(self) -> None:
        c = self.canvas
        left, top, right, bottom = 950, 270, 1260, 570
        c.create_rectangle(left, top, right, bottom, fill=PANEL, outline=BORDER)
        c.create_text(left + 18, top + 16, text="最近任务", anchor="nw", fill=TEXT,
                      font=(CHINESE, 10, "bold"))
        c.create_text(right - 18, top + 18, text="查看全部", anchor="ne", fill=CYAN,
                      font=(CHINESE, 8))
        rows = [
            ("数据导出", "已完成", GREEN, "12:41"),
            ("模型重训", "进行中", CYAN, "12:38"),
            ("索引重建", "已完成", GREEN, "12:22"),
            ("日志归档", "排队中", AMBER, "12:10"),
            ("节点扩容", "失败", RED, "11:58"),
        ]
        y = top + 52
        for name, status, color, when in rows:
            c.create_text(left + 18, y, text=name, anchor="nw", fill=TEXT,
                          font=(CHINESE, 9))
            c.create_text(left + 18, y + 18, text=when, anchor="nw", fill="#475569",
                          font=(MONO, 7))
            c.create_oval(right - 96, y + 3, right - 88, y + 11, fill=color, outline="")
            c.create_text(right - 80, y + 1, text=status, anchor="nw", fill=color,
                          font=(CHINESE, 8))
            c.create_line(left + 18, y + 36, right - 18, y + 36, fill="#1b2a42")
            y += 54

    # -- logs ------------------------------------------------------------- #
    def _draw_logs(self) -> None:
        c = self.canvas
        left, top, right, bottom = 210, 590, 1260, 730
        c.create_rectangle(left, top, right, bottom, fill=PANEL, outline=BORDER)
        c.create_text(left + 18, top + 14, text="部署日志", anchor="nw", fill=TEXT,
                      font=(CHINESE, 10, "bold"))
        c.create_text(right - 18, top + 16, text="tail -f", anchor="ne", fill="#475569",
                      font=(MONO, 8))
        lines = [
            ("12:44:02", "api", "deploy", "canary 20% -> 50%, health check passed", GREEN),
            ("12:43:55", "edge", "sync", "config version 2026.11.30-3 pushed to 12 nodes", CYAN),
            ("12:43:11", "worker", "queue", "batch inference queue drained in 4.2s", MUTED),
            ("12:42:47", "db", "warn", "replica lag 1.8s, above 1.0s threshold", AMBER),
        ]
        y = top + 40
        for ts, service, level, message, color in lines:
            c.create_text(left + 18, y, text=ts, anchor="nw", fill="#475569",
                          font=(MONO, 8))
            c.create_text(left + 80, y, text=f"{service:>6}", anchor="nw", fill=CYAN,
                          font=(MONO, 8))
            c.create_text(left + 140, y, text=f"{level:<5}", anchor="nw", fill=color,
                          font=(MONO, 8))
            c.create_text(left + 190, y, text=message, anchor="nw", fill="#cbd5e1",
                          font=(MONO, 8))
            y += 22

    # -- animation -------------------------------------------------------- #
    def _tick(self) -> None:
        self.phase += 1
        self.values = self.values[1:] + [
            min(98, max(18, self.values[-1] + random.uniform(-8, 8)))
        ]
        self._redraw_chart()
        self.canvas.itemconfigure(
            self.clock, text=time.strftime("%Y-%m-%d  %H:%M:%S")
        )
        # a subtle "live" pulse on the first KPI
        if self.phase % 4 == 0:
            value = self.kpi_values[0][1]
            self.canvas.itemconfigure(self.kpi_values[0][0], text=value)
        self.root.after(300, self._tick)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=760)
    args = parser.parse_args()
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    root = tk.Tk()
    root.tk.call("tk", "scaling", 1.333)
    DemoApp(root, args.width, args.height)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
