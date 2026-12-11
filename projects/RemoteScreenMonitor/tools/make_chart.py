"""Render benchmark.json into the performance chart for the blog post."""

from __future__ import annotations

import argparse
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

BG = "#0b1220"
PANEL = "#111b2e"
TEXT = "#e2e8f0"
MUTED = "#94a3b8"
CYAN = "#22d3ee"
VIOLET = "#8b5cf6"
GREEN = "#34d399"
AMBER = "#fbbf24"
GRID = "#24344f"

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def setup_font() -> None:
    candidates = [
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
    ]
    for path in candidates:
        if os.path.isfile(path):
            try:
                font_manager.fontManager.addfont(path)
            except Exception:
                pass
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False


def style_axis(ax) -> None:
    ax.set_facecolor(PANEL)
    for spine in ax.spines.values():
        spine.set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=10)
    ax.grid(color=GRID, linewidth=0.7, alpha=0.7)
    ax.set_axisbelow(True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default=os.path.join(HERE, "benchmark.json"))
    parser.add_argument("--out", default=os.path.join(HERE, "docs", "images", "benchmark.png"))
    args = parser.parse_args()

    with open(args.data, encoding="utf-8") as fh:
        runs = json.load(fh)

    setup_font()
    fig, axes = plt.subplots(1, 3, figsize=(16, 5.4), facecolor=BG)
    fig.subplots_adjust(left=0.055, right=0.925, top=0.80, bottom=0.16, wspace=0.34)

    fig.text(0.055, 0.93, "实测性能：截屏 → 编码 → TCP → 解码", color=TEXT,
             fontsize=21, fontweight="bold", ha="left")
    fig.text(0.055, 0.875,
             "2560×1600 全屏 → 1280 px · 局域网回环 · 每档 5 秒稳定窗口",
             color=MUTED, fontsize=10.5, ha="left")
    fig.text(0.97, 0.93, "RSM v2", color=CYAN, fontsize=15, fontweight="bold", ha="right")

    quality = [r for r in runs if r.get("sweep") == "quality"]
    fps = [r for r in runs if r.get("sweep") == "fps"]
    width = [r for r in runs if r.get("sweep") == "width"]

    # 1) quality -> size / bitrate
    ax = axes[0]
    style_axis(ax)
    q = [r["quality"] for r in quality]
    kb = [r["kbytes"] for r in quality]
    mbps = [r["mbps"] for r in quality]
    bars = ax.bar([str(v) for v in q], kb, color=CYAN, alpha=0.85, width=0.6)
    for bar, value in zip(bars, kb):
        ax.text(bar.get_x() + bar.get_width() / 2, value + 2, f"{value:.0f}",
                color=TEXT, ha="center", fontsize=9)
    ax.set_ylim(0, max(kb) * 1.22)
    ax.set_xlabel("JPEG 质量", color=MUTED, fontsize=10)
    ax.set_ylabel("单帧大小 / KB", color=MUTED, fontsize=10)
    ax.set_title("画质 → 单帧体积", color=TEXT, fontsize=13, pad=12)

    ax2 = ax.twinx()
    ax2.plot([str(v) for v in q], mbps, color=VIOLET, marker="o", linewidth=2)
    ax2.set_ylim(0, max(mbps) * 1.4)
    ax2.tick_params(colors=VIOLET, labelsize=9)
    for spine in ax2.spines.values():
        spine.set_color(GRID)
    ax2.set_ylabel("码率 / Mbps（15 FPS）", color=VIOLET, fontsize=9)

    # 2) target -> measured fps
    ax = axes[1]
    style_axis(ax)
    targets = [r["fps_target"] for r in fps]
    measured = [r["fps"] for r in fps]
    ax.plot([5, 30], [5, 30], color=GRID, linestyle="--", linewidth=1.5, label="理想")
    ax.plot(targets, measured, color=GREEN, marker="o", linewidth=2.4, label="实测")
    for x, y in zip(targets, measured):
        ax.annotate(f"{y:.1f}", (x, y), textcoords="offset points", xytext=(0, 9),
                    color=TEXT, fontsize=9, ha="center")
    ax.set_xlim(3, 32)
    ax.set_ylim(3, 32)
    ax.set_xlabel("目标帧率 / FPS", color=MUTED, fontsize=10)
    ax.set_ylabel("实测帧率 / FPS", color=MUTED, fontsize=10)
    ax.set_title("帧率上限：约 15 FPS", color=TEXT, fontsize=13, pad=12)
    ax.legend(facecolor=PANEL, edgecolor=GRID, labelcolor=TEXT, fontsize=9, loc="upper left")

    # 3) width -> size / fps
    ax = axes[2]
    style_axis(ax)
    widths = [r["scale_width"] for r in width]
    kb = [r["kbytes"] for r in width]
    measured = [r["fps"] for r in width]
    bars = ax.bar([str(v) for v in widths], kb, color=VIOLET, alpha=0.85, width=0.6)
    for bar, value in zip(bars, kb):
        ax.text(bar.get_x() + bar.get_width() / 2, value + 4, f"{value:.0f}",
                color=TEXT, ha="center", fontsize=9)
    ax.set_ylim(0, max(kb) * 1.22)
    ax.set_xlabel("缩放宽度 / px（原始 2560）", color=MUTED, fontsize=10)
    ax.set_ylabel("单帧大小 / KB", color=MUTED, fontsize=10)
    ax.set_title("分辨率 → 体积与帧率", color=TEXT, fontsize=13, pad=12)

    ax2 = ax.twinx()
    ax2.plot([str(v) for v in widths], measured, color=AMBER, marker="o", linewidth=2)
    ax2.set_ylim(0, max(max(measured) * 1.5, 20))
    ax2.tick_params(colors=AMBER, labelsize=9)
    for spine in ax2.spines.values():
        spine.set_color(GRID)
    ax2.set_ylabel("实测帧率 / FPS", color=AMBER, fontsize=9)

    fig.text(0.055, 0.035,
             "说明：回环测试排除了 Wi-Fi 抖动，用于比较各参数下的相对开销；真实局域网带宽与丢包会进一步影响帧率。",
             color="#64748b", fontsize=9, ha="left")

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    fig.savefig(args.out, dpi=110, facecolor=BG)
    print(f"saved {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
