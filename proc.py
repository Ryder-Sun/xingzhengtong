# -*- coding: utf-8 -*-
"""行政材料加工：页脚页码 / 骑缝章 / 材料包合并 + 自动封面清单"""
import io
from datetime import datetime
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont

FONT_PATH = "/System/Library/Fonts/Hiragino Sans GB.ttc"
from paths import MERGED_DIR, ensure_dirs
ensure_dirs()
INK = (0.13, 0.13, 0.13)  # #212121 近黑


def _font(size: int):
    try:
        return ImageFont.truetype(FONT_PATH, size)
    except Exception:
        return ImageFont.load_default()


def _text_png(text: str, size: int, color=(33, 33, 33)) -> bytes:
    """渲染文字为透明底 PNG bytes"""
    font = _font(size)
    # 先测宽高
    tmp = Image.new("RGBA", (10, 10))
    d = ImageDraw.Draw(tmp)
    bbox = d.textbbox((0, 0), text, font=font)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    img = Image.new("RGBA", (max(w + 8, 4), max(h + 8, 4)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.text((4 - bbox[0], 4 - bbox[1]), text, font=font, fill=color + (255,))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def add_page_footers(pdf_path: Path, out_path: Path, label: str = "附件") -> Path:
    """每页底部加 'label 第X页/共Y页' 页脚"""
    doc = pymupdf.open(pdf_path)
    n = doc.page_count
    for i, page in enumerate(doc):
        png = _text_png(f"{label} 第{i + 1}页/共{n}页", 9)
        img = Image.open(io.BytesIO(png))
        # 缩放：目标文字高约 9pt
        scale = 9 / max(img.height * 72 / 96, 1)  # px→pt 近似
        w = img.width * (9 / img.height)
        x = (page.rect.width - w) / 2
        y = page.rect.height - 22
        page.insert_image(pymupdf.Rect(x, y, x + w, y + (9 / img.height) * img.height), stream=png)
    doc.save(out_path)
    doc.close()
    return out_path


def add_side_seal(pdf_path: Path, out_path: Path, sig_png: bytes,
                  coverage: float = 0.55) -> Path:
    """骑缝章：每页右边缘放等分切片，合起来是完整签名
    多页材料装订后，章跨页缝合，防抽页"""
    doc = pymupdf.open(pdf_path)
    n = doc.page_count
    if n < 2:
        # 单页无需骑缝，直接拷贝
        doc.save(out_path)
        doc.close()
        return out_path
    sig = Image.open(io.BytesIO(sig_png))
    sig_w = 56  # 签章在页面上的总宽度（pt）
    sig_h = sig_w * (sig.height / sig.width)
    total_h = page_h = doc[0].rect.height
    # 每页切一片：等高切片，覆盖页面右侧边缘
    margin_x = 6   # 距右缘
    margin_y = total_h * (1 - coverage) / 2
    for i, page in enumerate(doc):
        # 目标区域：完整签名按页数竖切，取第 i 片
        slice_h_img = sig.height / n
        crop = sig.crop((0, int(sig.height * i / n), sig.width, int(sig.height * (i + 1) / n)))
        buf = io.BytesIO(); crop.save(buf, "PNG"); piece = buf.getvalue()
        # 摆放：片与片在页面上垂直连续（合成视角下拼成完整章）
        piece_h_pt = sig_h / n
        y0 = margin_y + i * piece_h_pt
        if y0 + piece_h_pt > page_h - 10:
            y0 = page_h - 10 - piece_h_pt
        # 右缘横跨：切片整体压在右边缘线附近，装订后可拼合
        page.insert_image(pymupdf.Rect(page.rect.width - margin_x - sig_w, y0,
                                        page.rect.width - margin_x + sig_w * 0.4,
                                        y0 + piece_h_pt + 2), stream=piece)
    doc.save(out_path)
    doc.close()
    return out_path


def merge_pack(pdfs: list[Path], out_path: Path, title: str = "") -> Path:
    """合并材料包：自动生成封面清单页（事项/日期/文件清单/页码范围/总页数）"""
    MERGED_DIR.mkdir(parents=True, exist_ok=True)
    out_path = MERGED_DIR / out_path.name
    merged = pymupdf.open()
    entries = []
    for p in pdfs:
        src = pymupdf.open(p)
        start = merged.page_count + 1
        merged.insert_pdf(src)
        entries.append((p.stem, start, merged.page_count))
        src.close()
    # 生成封面（A4）
    title = title or f"行政/采购材料包 {datetime.now().strftime('%Y-%m-%d')}"
    cover = pymupdf.open()
    page = cover.new_page(width=595, height=842)

    def put(text, x, y, size=14, bold=False):
        png = _text_png(text, 22 if bold else 18, (13, 38, 128) if bold else (33, 33, 33))
        img = Image.open(io.BytesIO(png))
        w = img.width * (size / img.height)
        page.insert_image(pymupdf.Rect(x, y, x + w, y + size), stream=png)

    put("材 料 清 单", 210, 90, 24, bold=True)
    put(f"事项：{title}", 60, 160, 14, bold=True)
    put(f"日期：{datetime.now().strftime('%Y年%m月%d日')}", 60, 190, 12)
    put("────────────────────────────────", 60, 225, 10)
    y = 255
    for i, (name, s, e) in enumerate(entries):
        put(f"{i + 1}. {name[:38]}", 70, y, 11)
        put(f"第{s}–{e}页", 430, y, 10)
        y += 26
        if y > 700:  # 超长清单截断
            put("……（清单过长，仅显示前部分）", 70, y, 10)
            break
    put("────────────────────────────────", 60, y + 15, 10)
    put(f"合计：{len(entries)} 份材料 · {merged.page_count} 页", 70, y + 45, 12, bold=True)
    put("经办人签字：＿＿＿＿＿＿＿＿", 70, y + 95, 12)
    merged.insert_pdf(cover, from_page=0, to_page=0, start_at=0)
    merged.save(out_path)
    merged.close(); cover.close()
    return out_path
