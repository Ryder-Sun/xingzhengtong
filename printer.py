# -*- coding: utf-8 -*-
"""批量打印：统一适配 A4 → 调用系统 lp 打印到本机默认打印机"""
import shutil
import subprocess
from pathlib import Path

import pymupdf

from paths import WORK_DIR, ensure_dirs

LPSTAT = shutil.which("lpstat") or "/usr/bin/lpstat"
LP = shutil.which("lp") or "/usr/bin/lp"
A4 = pymupdf.paper_rect("a4")   # Rect(0, 0, 595, 842)，A4 纵向(pt)


def default_printer() -> str | None:
    try:
        r = subprocess.run([LPSTAT, "-d"], capture_output=True, text=True, timeout=10)
    except (FileNotFoundError, OSError, subprocess.SubprocessError):
        return None   # 无 lpstat（如云端沙箱）：打印能力不可用，不崩溃
    out = r.stdout.strip()
    if "no system default destination" in out:
        return None
    # "system default destination: NAME"
    return out.split(":")[-1].strip() if ":" in out else None


def normalize_to_a4(src: Path) -> Path:
    """把 PDF 每一页内容等比缩放并居中放到 A4 纸上，返回临时 PDF。

    源文件可能是 Letter / 自定义尺寸 / 图片转出的大尺寸 / 横向页；
    统一在这里解决"打印出来尺寸不对"的问题，不动原文件。
    等比适配意味着横向页会上下留白，而不是被拉伸变形。
    """
    src = Path(src)
    ensure_dirs()
    out = WORK_DIR / f"_a4_print_{src.stem}_{src.stat().st_mtime_ns}.pdf"
    doc = pymupdf.open(src)
    a4_doc = pymupdf.open()
    try:
        for page in doc:
            target = a4_doc.new_page(width=A4.width, height=A4.height)
            r = page.rect
            if r.is_empty or r.width <= 0 or r.height <= 0:
                continue
            scale = min(A4.width / r.width, A4.height / r.height)
            w, h = r.width * scale, r.height * scale
            x, y = (A4.width - w) / 2, (A4.height - h) / 2
            target.show_pdf_page(pymupdf.Rect(x, y, x + w, y + h),
                                 doc, page.number, keep_proportion=True)
        a4_doc.save(out, garbage=4, deflate=True)
    finally:
        a4_doc.close()
        doc.close()
    return out


def print_pdfs(pdf_paths: list[str], printer: str | None = None,
               a4: bool = True) -> list[dict]:
    """批量打印 PDF 到默认打印机；默认先把每份适配成 A4。

    返回每份结果，附带 a4_source 字段说明实际送进打印队列的文件，
    便于排查"尺寸还是不对"时确认用的是标准化副本。
    """
    if printer is None:
        printer = default_printer()
    results = []
    for p in pdf_paths:
        src = Path(p) if p else None
        if not src or not src.is_file() or not Path(LP).exists():
            results.append({"path": p, "ok": False, "msg": "lp command unavailable or file missing"})
            continue
        print_src = src
        try:
            if a4:
                print_src = normalize_to_a4(src)
            cmd = [LP]
            if printer:
                cmd += ["-d", printer]
            # CUPS 侧再声明一次 A4，避免驱动按默认 Letter 出纸
            cmd += ["-o", "media=A4", "-o", "fit-to-page", str(print_src)]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            ok = r.returncode == 0
            msg = (r.stdout or r.stderr).strip()
            results.append({"path": p, "ok": ok, "msg": msg,
                            "a4": a4, "a4_source": str(print_src) if a4 else str(src)})
        except Exception as e:
            results.append({"path": p, "ok": False, "msg": f"A4 适配/打印失败: {e}"})
        finally:
            if a4 and print_src != src:
                try:
                    print_src.unlink(missing_ok=True)
                except OSError:
                    pass
    return results
