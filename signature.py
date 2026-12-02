# -*- coding: utf-8 -*-
"""电子印记：电子签名 / 电子章 上传→抠背景→放置到 PDF→合成新 PDF。

数字 Design:
- 印记（mark）= {png, width, prefer, pos}，签名与电子章都是印记，走同一套放置逻辑。
- stamp_pdf_multi / preview_page_multi 是核心，支持同时盖多个印记且互不重叠。
- stamp_pdf / preview_page 是单印记的兼容包装，供旧调用方使用。
"""
import io
from pathlib import Path

import pymupdf
from PIL import Image

from paths import SIGNED_DIR, ensure_dirs

ensure_dirs()


def remove_background(img_bytes: bytes, tol: int = 30) -> bytes:
    """基于边缘取样的纯色背景抠除，返回带透明通道的 PNG bytes。
    签名（白底黑字）与电子章（白底红章）都适用。"""
    img = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
    w, h = img.size
    corners = [
        img.getpixel((1, 1)), img.getpixel((w - 2, 1)),
        img.getpixel((1, h - 2)), img.getpixel((w - 2, h - 2)),
    ]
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
    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def mark_aspect(png: bytes) -> float:
    """印记宽高比（高/宽）"""
    im = Image.open(io.BytesIO(png))
    return im.height / im.width


def find_blank_spot(page: pymupdf.Page, mark_w: float, mark_h: float,
                    prefer: str = "bottom_right",
                    occupied: list[pymupdf.Rect] | None = None) -> tuple[float, float] | None:
    """按当前页真实内容找最合适的空白落点（每份文件各算各的）。

    策略：先把文字块 / 图片块 / 已放印记当成障碍（外扩 4pt 留呼吸空间），
    再在整页网格上逐一算「与内容的重叠面积」；优先选零重叠的点，
    零重叠里选离偏好角最近的；实在没有零重叠就选重叠最少的。
    这样同样 24% 宽度的签名，在右下角空的文件上蹲右下，
    在右下角写满字的文件上会自动挪到左下 / 右上等真正空的地方。
    """
    pw, ph = page.rect.width, page.rect.height
    margin = 24
    mark_w = max(8.0, min(mark_w, pw - 2 * margin))
    mark_h = max(8.0, min(mark_h, ph - 2 * margin))
    limit_x = max(margin, pw - margin - mark_w)
    limit_y = max(margin, ph - margin - mark_h)

    obstacles: list[pymupdf.Rect] = []
    for b in page.get_text("blocks"):
        r = pymupdf.Rect(b[:4])
        if r.is_valid and not r.is_empty:
            obstacles.append(r)
    for i in page.get_image_info():
        r = pymupdf.Rect(i["bbox"])
        if r.is_valid and not r.is_empty:
            obstacles.append(r)
    if occupied:
        obstacles += [r for r in occupied if r and r.is_valid]
    # 外扩一点，避免印记边缘贴着正文看起来像盖住字
    obstacles = [pymupdf.Rect(r.x0 - 4, r.y0 - 4, r.x1 + 4, r.y1 + 4)
                 for r in obstacles if r.x1 > r.x0 and r.y1 > r.y0]

    def overlap(rect: pymupdf.Rect) -> float:
        area = rect.get_area()
        if area <= 0:
            return 1.0
        total = 0.0
        for ob in obstacles:
            if rect.intersects(ob):
                inter = rect & ob
                if inter.is_valid:
                    total += inter.get_area()
        return min(1.0, total / area)

    anchors = {
        "bottom_right": (limit_x, limit_y),
        "bottom_left": (margin, limit_y),
        "top_right": (limit_x, margin),
        "top_left": (margin, margin),
    }
    ax, ay = anchors.get(prefer, anchors["bottom_right"])

    # 网格密度约为印记尺寸的一半，兼顾精度与速度
    nx = max(4, int((limit_x - margin) / max(10.0, mark_w / 2)))
    ny = max(4, int((limit_y - margin) / max(10.0, mark_h / 2)))
    xs = [margin + (limit_x - margin) * i / nx for i in range(nx + 1)]
    ys = [margin + (limit_y - margin) * j / ny for j in range(ny + 1)]
    # 四个角必须在候选里（网格末点已是 limit 值，此处兜底）
    candidates = list(dict.fromkeys(list(anchors.values()) + [(x, y) for y in ys for x in xs]))

    def score(cand: tuple[float, float]) -> tuple[float, float]:
        x, y = cand
        rect = pymupdf.Rect(x, y, x + mark_w, y + mark_h)
        ov = overlap(rect)
        # 归一化距离做次级排序：越靠近偏好角越自然
        dist = ((x - ax) / pw) ** 2 + ((y - ay) / ph) ** 2
        # 重叠量按百倍放大，确保「不压字」绝对优先于「靠角」
        return (round(ov, 4), dist)

    best = min(candidates, key=score)
    return (best[0], best[1])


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


def compute_placement(page, mark_w: float, aspect: float,
                      prefer: str = "bottom_right",
                      pos: tuple[float, float] | None = None,
                      occupied: list[pymupdf.Rect] | None = None) -> tuple[float, float, float, float] | None:
    """计算单个印记的落点矩形（比例），不动页面。供预览与盖章共用。"""
    pw, ph = page.rect.width, page.rect.height
    mark_h = mark_w * aspect
    if pos:
        x = max(0, min(pos[0] * pw, pw - mark_w))
        y = max(0, min(pos[1] * ph, ph - mark_h))
    else:
        found = find_blank_spot(page, mark_w, mark_h, prefer, occupied)
        if not found:
            return None
        x, y = found
    return (x / pw, y / ph, mark_w / pw, mark_h / ph)


def _place_mark(page, png: bytes, mark_w: float, aspect: float,
                prefer: str, pos, occupied) -> tuple[float, float, float, float] | None:
    """在单页放一个印记，返回落点比例矩形。"""
    rect = compute_placement(page, mark_w, aspect, prefer, pos, occupied)
    if not rect:
        return None
    pw, ph = page.rect.width, page.rect.height
    x, y = rect[0] * pw, rect[1] * ph
    mark_h = mark_w * aspect
    page.insert_image(pymupdf.Rect(x, y, x + mark_w, y + mark_h), stream=png)
    if occupied is not None:
        occupied.append(pymupdf.Rect(x, y, x + mark_w, y + mark_h))
    return rect


def stamp_pdf_multi(pdf_path: Path, marks: list[dict], out_path: Path,
                    pages: str = "last") -> Path:
    """把多个印记盖到 PDF 指定页面，另存新 PDF。

    marks: [{"png": bytes, "width": 占页宽比例, "prefer": 位置偏好, "pos": (x,y)比例或None}]
    按顺序放置，后放的印记自动避让先放的。
    """
    doc = pymupdf.open(pdf_path)
    target_idx = resolve_target_idx(pages, doc.page_count)
    for i in target_idx:
        page = doc[i]
        occupied: list[pymupdf.Rect] = []
        for m in marks:
            png = m["png"]
            if not png:
                continue
            aspect = mark_aspect(png)
            mark_w = page.rect.width * float(m.get("width", 0.24))
            _place_mark(page, png, mark_w, aspect,
                        m.get("prefer", "bottom_right"),
                        m.get("pos"), occupied)
    SIGNED_DIR.mkdir(parents=True, exist_ok=True)
    out_path = SIGNED_DIR / out_path.name
    doc.save(out_path)
    doc.close()
    return out_path


def preview_page_multi(pdf_path: Path, marks: list[dict], pages: str = "last"
                       ) -> tuple[bytes, list[list[float] | None]]:
    """试穿预览：渲染干净页面，返回 (png, 每个印记的落点比例矩形列表)。
    落点由前端浮层摆放，实现所见即所得拖拽定位。"""
    doc = pymupdf.open(pdf_path)
    target_idx = resolve_target_idx(pages, doc.page_count)
    show_idx = target_idx[-1] if target_idx else doc.page_count - 1
    # 落点以最后一个目标页为准（与"盖最后一页"的主场景一致）
    rects: list[list[float] | None] = [None] * len(marks)
    if target_idx:
        page = doc[target_idx[-1]]
        occupied: list[pymupdf.Rect] = []
        for k, m in enumerate(marks):
            png = m.get("png")
            if not png:
                continue
            aspect = mark_aspect(png)
            mark_w = page.rect.width * float(m.get("width", 0.24))
            r = compute_placement(page, mark_w, aspect,
                                  m.get("prefer", "bottom_right"),
                                  m.get("pos"), occupied)
            rects[k] = list(r) if r else None
            if r:
                pw, ph = page.rect.width, page.rect.height
                occupied.append(pymupdf.Rect(r[0] * pw, r[1] * ph,
                                             (r[0] + r[2]) * pw, (r[1] + r[3]) * ph))
    pix = doc[show_idx].get_pixmap(dpi=110)
    png = pix.tobytes("png")
    doc.close()
    return png, rects


# ---------- 单印记兼容包装（旧调用方 / 老客户端） ----------

def place_signature(page, sig_png: bytes, sig_w: float, aspect: float,
                    prefer: str = "bottom_right",
                    pos: tuple[float, float] | None = None):
    return _place_mark(page, sig_png, sig_w, aspect, prefer, pos, None)


def stamp_pdf(pdf_path: Path, sig_png: bytes, out_path: Path,
              pages: str = "last", prefer: str = "bottom_right",
              sig_width: float = 0.24, pos: tuple[float, float] | None = None) -> Path:
    return stamp_pdf_multi(
        pdf_path,
        [{"png": sig_png, "width": sig_width, "prefer": prefer, "pos": pos}],
        out_path, pages)


def preview_page(pdf_path: Path, sig_png: bytes, pages: str = "last",
                 prefer: str = "bottom_right", sig_width: float = 0.24,
                 pos: tuple[float, float] | None = None) -> tuple[bytes, list[float] | None]:
    png, rects = preview_page_multi(
        pdf_path,
        [{"png": sig_png, "width": sig_width, "prefer": prefer, "pos": pos}],
        pages)
    return png, rects[0]


def render_page_png(pdf_path: Path, page_no: str = "last") -> bytes:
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
