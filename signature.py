# -*- coding: utf-8 -*-
"""电子签：上传→抠背景→放置到 PDF 空白处→合成新 PDF"""
import io
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps

from paths import SIGNED_DIR, ensure_dirs
ensure_dirs()


def remove_background(img_bytes: bytes, tol: int = 30) -> bytes:
    """基于边缘取样的纯色背景抠除，返回带透明通道的 PNG bytes"""
    img = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
    w, h = img.size
    # 取四角与边缘像素作为背景色样本
    corners = [
        img.getpixel((1, 1)), img.getpixel((w - 2, 1)),
        img.getpixel((1, h - 2)), img.getpixel((w - 2, h - 2)),
    ]
    # 取最常见的角颜色作为背景
    corner_counts = {}
    for c in corners:
        key = c[:3]
        corner_counts[key] = corner_counts.get(key, 0) + 1
    bg = max(corner_counts, key=corner_counts.get)

    px = img.load()
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y][:3]
            if (abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2])) / 3 <= tol:
                px[x, y] = (r, g, b, 0)
    # 裁掉四周全透明边
    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def find_blank_spot(page: pymupdf.Page, sig_w: float, sig_h: float,
                    prefer: str = "bottom_right") -> tuple[float, float] | None:
    """在页面上找可容纳签名的空白区域（文本块避让），返回坐标"""
    pw, ph = page.rect.width, page.rect.height
    margin = 28
    # 收集文本/图像块矩形
    blocks = []
    for b in page.get_text("blocks"):
        blocks.append(pymupdf.Rect(b[:4]))
    for info in page.get_image_info():
        blocks.append(pymupdf.Rect(info["bbox"]))

    def is_free(rect: pymupdf.Rect) -> bool:
        for br in blocks:
            if rect.intersects(br):
                # 允许轻微重叠（<15% 面积）
                inter = rect & br
                if inter.is_valid and inter.get_area() > rect.get_area() * 0.15:
                    return False
        return True

    # 候选位置：按偏好排序
    y_br = ph - margin - sig_h
    y_bl = y_br
    candidates = {
        "bottom_right": [(pw - margin - sig_w, y_br)],
        "bottom_left": [(margin, y_bl)],
        "top_right": [(pw - margin - sig_w, margin)],
        "top_left": [(margin, margin)],
    }
    order = [prefer] + [k for k in candidates if k != prefer]
    for key in order:
        for (x, y) in candidates[key]:
            rect = pymupdf.Rect(x, y, x + sig_w, y + sig_h)
            if rect.y0 >= 0 and rect.y1 <= ph and is_free(rect):
                return (x, y)
    # 全部被占：退化为右下角固定放置
    return (pw - margin - sig_w, ph - margin - sig_h)


def resolve_target_idx(pages: str, n: int) -> list[int]:
    if pages == "all":
        return list(range(n))
    if pages == "last":
        return [n - 1]
    if pages == "first":
        return [0]
    idx = []
    for part in pages.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            idx.extend(range(int(a) - 1, int(b)))
        elif part:
            idx.append(int(part) - 1)
    return [i for i in idx if 0 <= i < n]


def compute_placement(page, sig_w: float, aspect: float,
                      prefer: str = "bottom_right",
                      pos: tuple[float, float] | None = None) -> tuple[float, float, float, float] | None:
    """只计算签名的落点矩形（比例），不动页面。供预览与盖章共用"""
    pw, ph = page.rect.width, page.rect.height
    sig_h = sig_w * aspect
    if pos:
        x = max(0, min(pos[0] * pw, pw - sig_w))
        y = max(0, min(pos[1] * ph, ph - sig_h))
    else:
        found = find_blank_spot(page, sig_w, sig_h, prefer)
        if not found:
            return None
        x, y = found
    return (x / pw, y / ph, sig_w / pw, sig_h / ph)


def place_signature(page, sig_png: bytes, sig_w: float, aspect: float,
                    prefer: str = "bottom_right",
                    pos: tuple[float, float] | None = None):
    """在单页上放置签名。pos=(x_ratio,y_ratio) 为手动位置（页宽/高比例，左上原点），
    提供时直接放置；否则自动避让寻找空白。返回实际放置比例坐标或 None"""
    rect = compute_placement(page, sig_w, aspect, prefer, pos)
    if not rect:
        return None
    pw, ph = page.rect.width, page.rect.height
    x, y = rect[0] * pw, rect[1] * ph
    page.insert_image(pymupdf.Rect(x, y, x + sig_w, y + sig_w * aspect), stream=sig_png)
    return rect


def stamp_pdf(pdf_path: Path, sig_png: bytes, out_path: Path,
              pages: str = "last", prefer: str = "bottom_right",
              sig_width: float = 0.24, pos: tuple[float, float] | None = None) -> Path:
    """将签名图盖到 PDF 指定页面，另存新 PDF。
    pos 提供时为全局手动位置（比例），复用到所有目标页"""
    doc = pymupdf.open(pdf_path)
    n = doc.page_count
    target_idx = resolve_target_idx(pages, n)

    # 打开签名图拿宽高比
    sig_img = Image.open(io.BytesIO(sig_png))
    aspect = sig_img.height / sig_img.width

    for i in target_idx:
        page = doc[i]
        sig_w = page.rect.width * sig_width  # 签名宽度占页宽比例
        place_signature(page, sig_png, sig_w, aspect, prefer, pos)

    SIGNED_DIR.mkdir(parents=True, exist_ok=True)
    out_path = SIGNED_DIR / out_path.name
    doc.save(out_path)
    doc.close()
    return out_path


def preview_page(pdf_path: Path, sig_png: bytes, pages: str = "last",
                 prefer: str = "bottom_right", sig_width: float = 0.24,
                 pos: tuple[float, float] | None = None) -> tuple[bytes, list[float] | None]:
    """试穿预览：渲染干净页面（不把签名烧进图里），返回 (png, 落点矩形比例或 None)。
    签名浮层由前端按落点摆放，实现真·所见即所得拖拽定位"""
    doc = pymupdf.open(pdf_path)
    n = doc.page_count
    target_idx = resolve_target_idx(pages, n)
    show_idx = target_idx[-1] if target_idx else n - 1
    sig_img = Image.open(io.BytesIO(sig_png))
    aspect = sig_img.height / sig_img.width
    last = None
    for i in target_idx:
        page = doc[i]
        sig_w = page.rect.width * sig_width
        r = compute_placement(page, sig_w, aspect, prefer, pos)
        if i == show_idx and r:
            last = list(r)
    pix = doc[show_idx].get_pixmap(dpi=110)
    png = pix.tobytes("png")
    doc.close()
    return png, last


def render_page_png(pdf_path: Path, page_no: str = "last") -> bytes:
    """渲染 PDF 指定页为 PNG：'last'/'first'/数字"""
    doc = pymupdf.open(pdf_path)
    n = doc.page_count
    if page_no == "last":
        i = n - 1
    elif page_no == "first":
        i = 0
    else:
        i = max(0, min(int(page_no) - 1, n - 1))
    pix = doc[i].get_pixmap(dpi=110)
    png = pix.tobytes("png")
    doc.close()
    return png
