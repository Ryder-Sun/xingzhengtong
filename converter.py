# -*- coding: utf-8 -*-
"""文件解析与结构化命名 + 统一转 PDF"""
import os
import re
import shutil
import string
import subprocess
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
import pymupdf
from PIL import Image
import docx


def _soffice_bin() -> str | None:
    """GUI 启动的 PATH 常不含 /opt/homebrew/bin，需显式兜底查找 soffice"""
    for c in ("soffice", "/opt/homebrew/bin/soffice", "/usr/local/bin/soffice",
              "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if c == "soffice":
            if shutil.which("soffice"):
                return "soffice"
        elif Path(c).exists():
            return c
    return None

ILLEGAL_RE = re.compile(r'[/\\:*?"<>|\x00-\x1f]')


def safe_name(name: str, max_bytes: int = 120) -> str:
    """清理文件名中的非法字符（保留中文），并限制 UTF-8 字节长度。
    文件名过长会让 URL 编码后超过系统 255 字节上限，导致 /stamp 等接口 500。"""
    cleaned = ILLEGAL_RE.sub("_", name)
    cleaned = re.sub(r"_{2,}", "_", cleaned).strip(" _")
    # 逐步截断到 max_bytes 以内（留余量给日期/作者前缀与 _signed 后缀）
    while len(cleaned.encode("utf-8")) > max_bytes and cleaned:
        cleaned = cleaned[:-1]
    # 清理末尾截断产生的半个字符/空格
    cleaned = cleaned.strip(" _") or "unnamed"
    # 超长时保留可读前缀 + 省略号（再次确保字节数合规）
    if cleaned != name:
        while len((cleaned + "…").encode("utf-8")) > max_bytes and len(cleaned) > 1:
            cleaned = cleaned[:-1]
        cleaned = cleaned.rstrip(" _") + "…"
    return cleaned

from paths import OUTPUT_DIR, WORK_DIR, UPLOAD_DIR, ensure_dirs
ensure_dirs()


def extract_meta_pdf(path: Path) -> dict:
    meta = {"title": "", "author": "", "date": ""}
    with pymupdf.open(path) as doc:
        m = doc.metadata or {}
        meta["title"] = (m.get("title") or "").strip()
        meta["author"] = (m.get("author") or "").strip()
        d = (m.get("creationDate") or "").strip()
        # PDF date format D:YYYYMMDD...
        mm = re.search(r"D:(\d{4})(\d{2})?(\d{2})?", d or "")
        if mm:
            meta["date"] = "-".join([p for p in [mm.group(1), mm.group(2), mm.group(3)] if p])
    return meta


def extract_meta_docx(path: Path) -> dict:
    meta = {"title": "", "author": "", "date": ""}
    try:
        d = docx.Document(str(path))
        cp = d.core_properties
        meta["title"] = (cp.title or "").strip()
        meta["author"] = (cp.author or "").strip()
        created = cp.created
        if created:
            meta["date"] = created.strftime("%Y-%m-%d")
    except Exception:
        pass
    return meta


def first_text_pdf(path: Path) -> str:
    """取 PDF 第一页前几行文本作为标题候选"""
    try:
        with pymupdf.open(path) as doc:
            if doc.page_count == 0:
                return ""
            text = doc[0].get_text().strip()
            lines = [l.strip() for l in text.splitlines() if l.strip()]
            return " ".join(lines[:3])[:80]
    except Exception:
        return ""


def first_text_docx(path: Path) -> str:
    try:
        d = docx.Document(str(path))
        paras = [p.text.strip() for p in d.paragraphs if p.text.strip()]
        return " ".join(paras[:3])[:80]
    except Exception:
        return ""


def extract_zip(path: Path, dest: Path) -> list[Path]:
    """解压 zip，返回内部文件列表（直接解压到项目 work 目录，避免系统临时目录被沙箱拦截）"""
    dest.mkdir(parents=True, exist_ok=True)
    result = []
    with tempfile.TemporaryDirectory(dir=dest) as td:
        with zipfile.ZipFile(path) as zf:
            zf.extractall(td)
        for root, _, files in os.walk(td):
            for f in files:
                src = Path(root) / f
                target = dest / f"{len(result)}_{safe_name(f)}"
                shutil.copy2(src, target)
                result.append(target)
    return result


def convert_to_pdf(path: Path, out_dir: Path) -> Path | None:
    """任意支持格式 → PDF，返回 PDF 路径"""
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        target = out_dir / f"{path.stem}.pdf"
        if path != target:
            shutil.copy2(path, target)
        return target
    if suffix in (".doc", ".docx", ".wps", ".ppt", ".pptx", ".xls", ".xlsx", ".txt", ".rtf"):
        # LibreOffice headless 转换；找不到 soffice 时优雅降级为 None
        soffice = _soffice_bin()
        if not soffice:
            return None
        try:
            with tempfile.TemporaryDirectory() as td:
                subprocess.run(
                    [soffice, "--headless", "--convert-to", "pdf",
                     "--outdir", td, str(path)],
                    capture_output=True, timeout=120,
                )
                pdfs = list(Path(td).glob("*.pdf"))
                if not pdfs:
                    return None
                target = out_dir / f"{path.stem}.pdf"
                shutil.copy2(pdfs[0], target)
                return target
        except (FileNotFoundError, OSError, subprocess.SubprocessError):
            return None
    if suffix in (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tiff"):
        # 图片 → PDF（A4 比例适配）
        img = Image.open(path)
        if img.mode in ("RGBA", "P", "LA"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            if "A" in img.mode or img.mode == "P":
                img = img.convert("RGBA")
                bg.paste(img, mask=img.split()[-1])
            else:
                img = img.convert("RGB")
                bg = img
        else:
            bg = img.convert("RGB")
        # A4 @150dpi: 1240x1754
        a4_w, a4_h = 1240, 1754
        ratio = min(a4_w / bg.width, a4_h / bg.height)
        new_size = (int(bg.width * ratio), int(bg.height * ratio))
        if ratio < 1:
            bg = bg.resize(new_size, Image.LANCZOS)
        canvas = Image.new("RGB", (a4_w, a4_h), (255, 255, 255))
        canvas.paste(bg, ((a4_w - bg.width) // 2, (a4_h - bg.height) // 2))
        target = out_dir / f"{path.stem}.pdf"
        canvas.save(target, "PDF", resolution=150.0)
        return target
    return None


def structured_name(meta: dict, orig_stem: str, index: int) -> str:
    """生成结构化标准命名: 日期_标题_作者"""
    title = meta.get("title") or meta.get("first_text") or orig_stem
    author = meta.get("author") or ""
    date = meta.get("date") or datetime.now().strftime("%Y-%m-%d")
    parts = [date, safe_name(title)]
    if author:
        parts.append(safe_name(author))
    name = "_".join(p for p in parts if p)
    return f"{index:02d}_{name}"


def process_batch(files: list[Path]) -> list[dict]:
    """批量处理入口：解析→结构化命名→统一转 PDF 到 output 目录
    返回 [{orig, pdf, name}]"""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    results = []
    idx = 1
    queue = list(files)
    while queue:
        f = queue.pop(0)
        if not f.exists():
            continue
        suffix = f.suffix.lower()
        if suffix == ".zip":
            inner = extract_zip(f, WORK_DIR)
            queue.extend(inner)
            continue
        meta = {}
        first_text = ""
        if suffix == ".pdf":
            meta = extract_meta_pdf(f)
            first_text = first_text_pdf(f)
        elif suffix == ".docx":
            meta = extract_meta_docx(f)
            first_text = first_text_docx(f)
        meta["first_text"] = first_text
        pdf = convert_to_pdf(f, OUTPUT_DIR)
        if pdf is None:
            results.append({"orig": str(f), "pdf": None, "name": None,
                            "error": f"unsupported or conversion failed: {suffix}"})
            continue
        new_name = structured_name(meta, f.stem, idx)
        target = OUTPUT_DIR / f"{new_name}.pdf"
        # 防重名
        n = 2
        while target.exists():
            target = OUTPUT_DIR / f"{new_name}_{n}.pdf"
            n += 1
        pdf.rename(target)
        results.append({"orig": str(f), "pdf": str(target), "name": new_name,
                        "title": meta.get("title") or first_text or f.stem})
        idx += 1
    return results
