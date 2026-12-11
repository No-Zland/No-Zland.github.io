# -*- coding: utf-8 -*-
"""给书架里的每个 PDF 渲染第一页作封面。

产出：
- assets/shelf/covers/<hash>.webp     封面图（宽 320，WebP）
- assets/shelf/covers.json            封面尺寸 / 页数索引

书的标题、作者、分类等人工信息在 assets/shelf/books.json；
build_blog.py 只读这两个 JSON，不依赖 Pillow 或 Windows 运行时。
"""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

from PIL import Image

try:
    from pypdf import PdfReader
except ImportError:  # 页数只是附加信息，没有 pypdf 也能生成封面
    PdfReader = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POST = os.path.join(ROOT, "content", "post")
OUT = os.path.join(ROOT, "assets", "shelf")
COVERS = os.path.join(OUT, "covers")
TMP = os.path.join(OUT, ".tmp")
PS = os.path.join(ROOT, "tools", "pdfcover.ps1")
INDEX = os.path.join(OUT, "covers.json")
TARGET_WIDTH = 320
RENDER_WIDTH = 480


def shelf_root():
    for name in sorted(os.listdir(POST)):
        if name.endswith("书架") and os.path.isdir(os.path.join(POST, name)):
            return os.path.join(POST, name)
    raise SystemExit("找不到书架目录：content/post/*书架")


def pdf_pages(path):
    if not PdfReader:
        return None
    try:
        return len(PdfReader(path).pages)
    except Exception:
        return None


def render_cover(pdf, png):
    """调用 WinRT 渲染第一页。

    Windows.Data.Pdf 偶尔会在把图片写完之后仍不退出，所以这里轮询输出文件：
    大小连续两次不变就认为画完，主动结束 PowerShell，避免为一个大 PDF 卡几分钟。
    """
    if os.path.exists(png):
        os.remove(png)
    proc = subprocess.Popen(
        [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", PS, "-Pdf", pdf, "-Out", png, "-Width", str(RENDER_WIDTH),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + 120
    last_size = -1
    stable = 0
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        if os.path.exists(png):
            size = os.path.getsize(png)
            if size > 0 and size == last_size:
                stable += 1
                if stable >= 2:
                    break
            else:
                stable = 0
            last_size = size
        time.sleep(0.2)
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    if not os.path.exists(png) or os.path.getsize(png) == 0:
        raise RuntimeError("没有生成封面图片")


def make_webp(pdf, webp, png):
    render_cover(pdf, png)
    try:
        img = Image.open(png)
        img.load()
        img = img.convert("RGB")
        w, h = img.size
        if w > TARGET_WIDTH:
            img = img.resize((TARGET_WIDTH, max(1, round(h * TARGET_WIDTH / w))), Image.LANCZOS)
        img.save(webp, "WEBP", quality=82, method=6)
    finally:
        if os.path.exists(png):
            os.remove(png)


def main():
    if os.name != "nt":
        raise SystemExit("封面渲染依赖 Windows.Data.Pdf，请在 Windows 上运行。")

    root = shelf_root()
    os.makedirs(COVERS, exist_ok=True)
    os.makedirs(TMP, exist_ok=True)

    pdfs = sorted(glob.glob(os.path.join(root, "**", "*.pdf"), recursive=True))
    index = {}
    used = set()
    failed = []

    for i, path in enumerate(pdfs, 1):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        key = hashlib.md5(rel.encode("utf-8")).hexdigest()[:10]
        name = key + ".webp"
        webp = os.path.join(COVERS, name)
        png = os.path.join(TMP, key + ".png")
        used.add(name)

        needs_render = not os.path.exists(webp)
        if not needs_render:
            try:
                needs_render = os.path.getmtime(webp) < os.path.getmtime(path)
            except OSError:
                needs_render = True

        if needs_render:
            try:
                make_webp(path, webp, png)
            except Exception as exc:
                failed.append((rel, exc))
                if os.path.exists(webp):
                    os.remove(webp)
                continue

        try:
            with Image.open(webp) as img:
                w, h = img.size
        except Exception as exc:
            failed.append((rel, exc))
            if os.path.exists(webp):
                os.remove(webp)
            continue

        index[rel] = {
            "cover": "covers/" + name,
            "w": w,
            "h": h,
            "pages": pdf_pages(path),
            "size": os.path.getsize(path),
            "added": int(os.path.getmtime(path)),
        }
        print("[%d/%d] %s" % (i, len(pdfs), rel))

    # 清掉已经不对应任何 PDF 的旧封面，避免仓库里堆垃圾。
    for name in os.listdir(COVERS):
        if name.endswith(".webp") and name not in used:
            try:
                os.remove(os.path.join(COVERS, name))
            except OSError:
                pass
    shutil.rmtree(TMP, ignore_errors=True)

    with open(INDEX, "w", encoding="utf-8", newline="\n") as f:
        json.dump(index, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")

    print("covers:", len(index), "/", len(pdfs))
    for rel, exc in failed:
        print("fail:", rel, "->", exc)
    if failed:
        print("提示：失败的 PDF 会退化为 CSS 生成的文字封面，不影响构建。")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
