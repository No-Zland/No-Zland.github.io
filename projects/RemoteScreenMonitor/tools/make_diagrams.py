"""Generate the architecture and protocol diagrams used by the blog post."""

from __future__ import annotations

import argparse
import math
import os
import sys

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
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images")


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


def text(draw: ImageDraw.ImageDraw, xy, value: str, fnt, fill=TEXT, anchor="la"):
    draw.text(xy, value, font=fnt, fill=fill, anchor=anchor)


def rounded(draw, box, fill, outline=BORDER, radius=18, width=2):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def arrow(draw, start, end, color, width=3, head=16):
    draw.line([start, end], fill=color, width=width)
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    for sign in (-1, 1):
        x = end[0] - head * math.cos(angle + sign * 0.55)
        y = end[1] - head * math.sin(angle + sign * 0.55)
        draw.line([end, (x, y)], fill=color, width=width)


def dot_grid(draw, size):
    for y in range(30, size[1], 42):
        for x in range(30, size[0], 42):
            draw.ellipse((x, y, x + 2, y + 2), fill="#14203a")


def architecture(out_path: str) -> None:
    width, height = 1600, 920
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)
    dot_grid(draw, (width, height))

    # Title
    draw.rounded_rectangle((60, 52, 152, 92), radius=10, fill=CYAN)
    text(draw, (76, 62), "RSM", font(20, True), "#06121f")
    text(draw, (172, 58), "RemoteScreenMonitor v2", font(18, True), CYAN)
    text(draw, (60, 112), "局域网屏幕监视 · 系统架构", font(42, True), TEXT)
    text(draw, (62, 176), "一条 TCP 长连接完成拉流控制与画面推送；控制端按需下发参数，客户端按参数采集并编码。",
         font(18), MUTED)

    # Client panel
    rounded(draw, (60, 240, 560, 810), PANEL, BORDER, 22, 2)
    text(draw, (86, 266), "被监视端 · client.py", font(24, True), CYAN)
    text(draw, (86, 302), "Windows · Pillow · 仅一个第三方依赖", font(15), MUTED)

    client_boxes = [
        ("01", "屏幕采集", "ImageGrab · 多显示器 / 区域 / DPI 感知", CYAN),
        ("02", "缩放 + JPEG", "BOX 缩放 · 4:2:0 色度采样 · 内存 BytesIO", VIOLET),
        ("03", "帧封装", "4 字节长度 + JSON 头 + JPEG 负载", GREEN),
        ("04", "会话控制", "令牌 · config / stop · 指数退避重连", AMBER),
    ]
    y = 332
    for index, (num, title, subtitle, color) in enumerate(client_boxes):
        box = (86, y, 534, y + 96)
        rounded(draw, box, PANEL_2, BORDER, 14, 1)
        draw.rounded_rectangle((86, y, 90, y + 96), radius=2, fill=color)
        text(draw, (108, y + 14), num, mono(15), color)
        text(draw, (108, y + 38), title, font(19, True), TEXT)
        text(draw, (108, y + 68), subtitle, font(13), MUTED)
        if index < len(client_boxes) - 1:
            arrow(draw, (310, y + 96), (310, y + 118), "#334765", 2, 9)
        y += 118

    # Server panel
    rounded(draw, (1040, 240, 1540, 810), PANEL, BORDER, 22, 2)
    text(draw, (1066, 266), "控制端 · server.py", font(24, True), VIOLET)
    text(draw, (1066, 302), "Tk · 每客户端一个会话线程 · 滑动窗口统计", font(15), MUTED)

    server_boxes = [
        ("01", "接入与会话", "accept · HELLO / WELCOME · 多客户端", CYAN),
        ("02", "校验与统计", "JPEG 魔数 · 尺寸上限 · 最近 2 秒窗口", VIOLET),
        ("03", "解码与显示", "Tk Canvas · 自适应缩放 · 实时参数下发", GREEN),
        ("04", "数据落地", "captures/ 截图 · 连接日志 · 审计信息", AMBER),
    ]
    y = 332
    for index, (num, title, subtitle, color) in enumerate(server_boxes):
        box = (1066, y, 1514, y + 96)
        rounded(draw, box, PANEL_2, BORDER, 14, 1)
        draw.rounded_rectangle((1066, y, 1070, y + 96), radius=2, fill=color)
        text(draw, (1088, y + 14), num, mono(15), color)
        text(draw, (1088, y + 38), title, font(19, True), TEXT)
        text(draw, (1088, y + 68), subtitle, font(13), MUTED)
        if index < len(server_boxes) - 1:
            arrow(draw, (1290, y + 96), (1290, y + 118), "#334765", 2, 9)
        y += 118

    # Network / transport
    text(draw, (800, 276), "TCP 长连接 · 默认端口 10061", font(20, True), TEXT, "ma")
    text(draw, (800, 306), "局域网内明文传输；跨网请加隧道", font(13), MUTED, "ma")

    # right arrow: frames
    arrow(draw, (576, 400), (1024, 400), CYAN, 4, 18)
    text(draw, (800, 362), "FRAME × N   连续推流", font(18, True), CYAN, "ma")
    text(draw, (800, 420), "无逐帧 ACK · 一帧一次 sendall", font(13), MUTED, "ma")

    # left arrow: control
    arrow(draw, (1024, 704), (576, 704), VIOLET, 4, 18)
    text(draw, (800, 666), "CONFIG / STOP", font(18, True), VIOLET, "ma")
    text(draw, (800, 724), "画质 · 帧率 · 缩放宽度 · 显示器", font(13), MUTED, "ma")

    # frame strip
    rounded(draw, (606, 472, 994, 596), "#0d1728", BORDER, 14, 1)
    text(draw, (626, 486), "一帧的线上形态", font(13, True), MUTED)
    y0 = 516
    segments = [
        (626, 692, "4B 长度", CYAN),
        (692, 846, "JSON 头", VIOLET),
        (846, 974, "JPEG", GREEN),
    ]
    for x1, x2, label, color in segments:
        draw.rectangle((x1, y0, x2, y0 + 50), fill=color)
        text(draw, ((x1 + x2) / 2, y0 + 25), label, font(12, True), "#06121f", "mm")
    text(draw, (626, 574), "字节数由头部 payload_len 精确声明", font(12), MUTED)

    # Bottom chips
    chips = [
        ("零临时文件", "每帧在内存中编码，不写 temp_*.jpg"),
        ("仅 Pillow", "显示用 Tk，不依赖 OpenCV"),
        ("认证可选", "共享令牌 + 连接数上限 + 尺寸校验"),
    ]
    x = 60
    for title, subtitle in chips:
        rounded(draw, (x, 842, x + 480, 892), "#0d1728", BORDER, 10, 1)
        draw.ellipse((x + 16, 858, x + 26, 868), fill=GREEN)
        text(draw, (x + 38, 854), title, font(14, True), TEXT)
        text(draw, (x + 38, 874), subtitle, font(11), MUTED)
        x += 506

    image.save(out_path, optimize=True)
    print(f"saved {out_path}")


def protocol(out_path: str) -> None:
    width, height = 1600, 760
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)
    dot_grid(draw, (width, height))

    draw.rounded_rectangle((60, 52, 152, 92), radius=10, fill=CYAN)
    text(draw, (76, 62), "RSM", font(20, True), "#06121f")
    text(draw, (172, 58), "Wire format · v2", font(18, True), CYAN)
    text(draw, (60, 112), "帧格式：长度前缀 + 自描述 JSON 头 + 二进制负载", font(38, True), TEXT)
    text(draw, (62, 172), "接收端先读 4 字节长度，再精确读头部与负载；半包、粘包都由缓冲区处理。",
         font(17), MUTED)

    # Segment bar
    left, top, right = 100, 250, 1500
    header_w = 190
    json_w = 510
    segments = [
        (left, left + header_w, "header_len", "4 字节 · 大端 u32", CYAN),
        (left + header_w, left + header_w + json_w, "header", "UTF-8 JSON · N 字节", VIOLET),
        (left + header_w + json_w, right, "payload", "JPEG 字节 · M 字节", GREEN),
    ]
    for x1, x2, title, subtitle, color in segments:
        draw.rounded_rectangle((x1, top, x2, top + 104), radius=10, fill=color)
        text(draw, ((x1 + x2) / 2, top + 30), title, font(20, True), "#06121f", "mm")
        text(draw, ((x1 + x2) / 2, top + 66), subtitle, font(13), "#06121f", "mm")

    # Byte positions
    marks = [(left, "0"), (left + header_w, "4"), (left + header_w + json_w, "4 + N"),
             (right, "4 + N + M")]
    for x, label in marks:
        draw.line([(x, top - 14), (x, top + 118)], fill="#334765", width=1)
        text(draw, (x, top - 34), label, mono(12), MUTED, "ma")

    # JSON sample
    rounded(draw, (100, 404, 780, 674), "#0d1728", BORDER, 16, 1)
    text(draw, (124, 420), "header 示例（缩进仅用于展示，线上无空格）", font(12), MUTED)
    sample = [
        ('{', TEXT),
        ('  "type": "frame",', CYAN),
        ('  "payload_len": 67432,', GREEN),
        ('  "seq": 128,', TEXT),
        ('  "ts": 1764567890123,', TEXT),
        ('  "width": 1280, "height": 800,', TEXT),
        ('  "quality": 75, "monitor": -1,', TEXT),
        ('  "capture_ms": 41.2, "encode_ms": 2.4', TEXT),
        ('}', TEXT),
    ]
    y = 448
    for line, color in sample:
        text(draw, (124, y), line, mono(19), color)
        y += 25

    # Rules
    rounded(draw, (820, 404, 1500, 674), "#0d1728", BORDER, 16, 1)
    text(draw, (844, 420), "为什么这样设计", font(16, True), TEXT)
    rules = [
        ("长度前缀", "二进制安全，接收端一次 recv_exact 读完"),
        ("自描述头", "帧率、尺寸、耗时随帧到达，无需旁路统计"),
        ("单帧上限", "头 64 KiB / 负载 8 MiB / 帧 4 MiB，拒绝异常输入"),
        ("连续推流", "发送端不等 ACK，避免把 RTT 乘进帧间隔"),
        ("兼容扩展", "未知 type 直接忽略，新增消息不破坏旧端"),
    ]
    y = 456
    for title, body in rules:
        draw.ellipse((844, y + 5, 854, y + 15), fill=CYAN)
        text(draw, (868, y), title, font(15, True), TEXT)
        text(draw, (1000, y), body, font(13), MUTED)
        y += 42

    # Message chips
    text(draw, (100, 706), "消息类型", font(13, True), MUTED)
    x = 224
    for name, color in [
        ("hello", CYAN), ("welcome", CYAN), ("config", VIOLET),
        ("frame", GREEN), ("stop", AMBER), ("bye", MUTED), ("error", RED),
    ]:
        w = draw.textlength(name, font=mono(14)) + 34
        draw.rounded_rectangle((x, 694, x + w, 728), radius=8, fill="#0d1728", outline=color, width=1)
        text(draw, (x + 17, 701), name, mono(14), color)
        x += w + 12

    image.save(out_path, optimize=True)
    print(f"saved {out_path}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=OUT_DIR)
    args = parser.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    architecture(os.path.join(args.out_dir, "architecture.png"))
    protocol(os.path.join(args.out_dir, "protocol.png"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
