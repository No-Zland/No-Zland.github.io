"""Generate the attack-chain diagram used in the security-awareness post.

The diagram deliberately separates what the demo actually implements from the
stages that are only discussed.  Red boxes are not implemented as code.
"""

from __future__ import annotations

import os

from PIL import Image, ImageDraw, ImageFont

BG = "#0b1220"
PANEL = "#111b2e"
PANEL_2 = "#16233a"
BORDER = "#24344f"
TEXT = "#e2e8f0"
MUTED = "#94a3b8"
CYAN = "#22d3ee"
VIOLET = "#8b5cf6"
GREEN = "#34d399"
AMBER = "#fbbf24"
RED = "#f87171"

FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
OUT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "docs", "threat-chain.png",
)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "msyhbd.ttc" if bold else "msyh.ttc"
    try:
        return ImageFont.truetype(os.path.join(FONT_DIR, name), size)
    except OSError:
        return ImageFont.load_default()


def mono(size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(os.path.join(FONT_DIR, "consola.ttf"), size)
    except OSError:
        return ImageFont.load_default()


def text(draw, xy, value, fnt, fill=TEXT, anchor="la"):
    draw.text(xy, value, font=fnt, fill=fill, anchor=anchor)


def rounded(draw, box, fill, outline=BORDER, radius=14, width=2):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def arrow(draw, start, end, color="#334765", width=3):
    draw.line([start, end], fill=color, width=width)
    # simple triangular head for a horizontal arrow
    x, y = end
    draw.polygon([(x, y), (x - 12, y - 7), (x - 12, y + 7)], fill=color)


def main() -> int:
    width, height = 1680, 820
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)

    # subtle grid
    for y in range(30, height, 44):
        for x in range(30, width, 44):
            draw.ellipse((x, y, x + 2, y + 2), fill="#14203a")

    draw.rounded_rectangle((56, 46, 150, 88), radius=10, fill=CYAN)
    text(draw, (72, 56), "DEMO", font(18, True), "#06121f")
    text(draw, (170, 52), "课堂演示 · 攻击链与实现边界", font(16, True), CYAN)
    text(draw, (56, 108), "一条远控攻击链：哪些真的做了，哪些只讲原理", font(40, True), TEXT)
    text(draw, (58, 168),
         "现有 ClassroomManager 实现透明、可卸载的落地/持久化/远控；抗终止、自删除、痕迹清理只做原理与检测演示。",
         font(17), MUTED)

    stages = [
        {
            "num": "01", "title": "落地", "real": "复制到系统盘\n删除安装包",
            "demo": "复制到 ProgramData\n安装包保留", "status": "部分实现", "color": AMBER,
            "detect": "文件落地 / Amcache",
        },
        {
            "num": "02", "title": "持久化", "real": "登录计划任务\n服务 / Run 键",
            "demo": "登录计划任务\n最高权限、隐藏窗口", "status": "实际实现", "color": GREEN,
            "detect": "Task Scheduler / Autoruns",
        },
        {
            "num": "03", "title": "守护", "real": "看门狗 / 服务恢复\n杀了一个又起来",
            "demo": "仅使用任务失败重启\n不额外加抗终止", "status": "部分/讲解", "color": AMBER,
            "detect": "进程树 / 服务恢复",
        },
        {
            "num": "04", "title": "远控", "real": "C2 通道 / 指令\n任意命令",
            "demo": "TCP + 令牌\n固定动作白名单", "status": "实际实现", "color": GREEN,
            "detect": "netstat / 防火墙 / EDR",
        },
        {
            "num": "05", "title": "采集与控制", "real": "屏幕 / 键鼠 / 文件\n关机 / 断网",
            "demo": "屏幕 / 鼠标 / 关机\n断外网（保留局域网）", "status": "实际实现", "color": GREEN,
            "detect": "屏幕捕获 / 审计日志",
        },
        {
            "num": "06", "title": "清理", "real": "自删除 / 删日志\n时间戳篡改",
            "demo": "只讲原理\n不提供实现", "status": "仅讲解", "color": RED,
            "detect": "内存取证 / 日志外送",
        },
    ]

    box_w, box_h, gap = 250, 300, 20
    start_x, top = 56, 238
    for index, stage in enumerate(stages):
        x = start_x + index * (box_w + gap)
        rounded(draw, (x, top, x + box_w, top + box_h), PANEL, BORDER, 16, 2)
        draw.rounded_rectangle((x, top, x + 7, top + box_h), radius=2, fill=stage["color"])
        text(draw, (x + 22, top + 18), stage["num"], mono(14), stage["color"])
        text(draw, (x + 22, top + 40), stage["title"], font(23, True), TEXT)

        text(draw, (x + 22, top + 84), "真实恶意软件", font(11, True), MUTED)
        text(draw, (x + 22, top + 106), stage["real"], font(15), "#cbd5e1")
        text(draw, (x + 22, top + 170), "本演示", font(11, True), MUTED)
        text(draw, (x + 22, top + 192), stage["demo"], font(14), TEXT)

        chip = stage["status"]
        chip_w = draw.textlength(chip, font=font(12, True)) + 26
        draw.rounded_rectangle(
            (x + 22, top + 258, x + 22 + chip_w, top + 288),
            radius=8, fill=stage["color"],
        )
        text(draw, (x + 35, top + 263), chip, font(12, True), "#06121f")

        text(draw, (x + 22, top + 306), "检测点：" + stage["detect"], font(10), MUTED)
        if index < len(stages) - 1:
            arrow(draw, (x + box_w + 3, top + 150), (x + box_w + gap - 3, top + 150))

    # legend / explanation strip
    legend_y = 598
    rounded(draw, (56, legend_y, 1624, legend_y + 78), "#0d1728", BORDER, 12, 1)
    for i, (label, color) in enumerate([
        ("实际实现", GREEN), ("部分实现 / 条件生效", AMBER), ("只讲原理，不提供实现", RED),
    ]):
        x = 80 + i * 330
        draw.ellipse((x, legend_y + 30, x + 12, legend_y + 42), fill=color)
        text(draw, (x + 22, legend_y + 26), label, font(13), TEXT)

    text(draw, (56, 704),
         "教学结论：真正让远控“可怕”的不是某一项黑科技，而是 落地 + 持久化 + 远程控制 + 采集 + 清理 的组合；",
         font(15), TEXT)
    text(draw, (56, 730),
         "防御也不能只靠“杀进程”，而要同时看任务计划、服务、网络连接、文件落地和审计日志。",
         font(15), MUTED)
    text(draw, (56, 772),
         "ClassroomManager / 安全认知演示 · 仅限授权机房与隔离环境", font(11), "#64748b")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    image.save(OUT, optimize=True)
    print(f"saved {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
