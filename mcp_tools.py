# -*- coding: utf-8 -*-
"""行政通 MCP 工具逻辑层（纯函数，零第三方依赖）。

核心原则：本文件是**薄封装层**。所有能力都直接调用项目现有的
converter / signature / proc / printer 函数，**不重写任何能力逻辑**。
协议传输交给 mcp_server.py（JSON-RPC over stdio）。

每个 handler 返回 dict，由协议层统一序列化为 MCP tool result。
"""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

import converter
import printer
import proc
import signature
from paths import (DATA_DIR as BASE, OUTPUT_DIR, SIGNED_DIR, MERGED_DIR,
                   WORK_DIR, ensure_dirs)
from app import resolve_file

ensure_dirs()


def _paths(items: list[str]):
    out = []
    for it in items:
        hit = resolve_file(it)
        if hit:
            out.append(hit)
    return out


# ---------- 工具实现 ----------

def workspace_status(args: dict) -> dict:
    def ls(d: Path):
        return sorted(f.name for f in d.iterdir() if f.is_file()) if d.exists() else []
    sig = BASE / "signature_current.png"
    seal = BASE / "seal_current.png"
    return {
        "ok": True, "output": ls(OUTPUT_DIR), "signed": ls(SIGNED_DIR),
        "merged": ls(MERGED_DIR), "signature_ready": sig.exists(),
        "seal_ready": seal.exists(),
        "default_printer": printer.default_printer(), "data_dir": str(BASE),
    }


def import_files(args: dict) -> dict:
    paths = args.get("paths") or []
    if not paths:
        return {"ok": False, "error": "paths 不能为空"}
    real = []
    for p in paths:
        f = Path(p).expanduser()
        if not f.is_file():
            return {"ok": False, "error": f"文件不存在: {p}"}
        real.append(f)
    try:
        results = converter.process_batch(real)
    except Exception as e:
        return {"ok": False, "error": f"导入失败: {e}"}
    ok = [r for r in results if r.get("pdf")]
    fail = [r for r in results if not r.get("pdf")]
    return {"ok": True, "converted": ok, "failed": fail,
            "hint": "用 converted[].name 作为后续 stamp/merge/print 的 files 参数"}


def upload_signature(args: dict) -> dict:
    path = args.get("path")
    tol = int(args.get("tol", 30))
    if not path:
        return {"ok": False, "error": "缺少 path"}
    f = Path(path).expanduser()
    if not f.is_file():
        return {"ok": False, "error": f"文件不存在: {path}"}
    try:
        processed = signature.remove_background(f.read_bytes(), tol=tol)
    except Exception as e:
        return {"ok": False, "error": f"抠图失败: {e}"}
    sig = BASE / "signature_current.png"
    sig.write_bytes(processed)
    return {"ok": True, "signature": str(sig), "size": len(processed),
            "hint": "签名已就绪，可调用 stamp 盖章"}


def upload_seal(args: dict) -> dict:
    path = args.get("path")
    tol = int(args.get("tol", 30))
    if not path:
        return {"ok": False, "error": "缺少 path"}
    f = Path(path).expanduser()
    if not f.is_file():
        return {"ok": False, "error": f"文件不存在: {path}"}
    try:
        processed = signature.remove_background(f.read_bytes(), tol=tol)
    except Exception as e:
        return {"ok": False, "error": f"抠图失败: {e}"}
    seal = BASE / "seal_current.png"
    seal.write_bytes(processed)
    return {"ok": True, "seal": str(seal), "size": len(processed),
            "hint": "电子章已就绪，stamp 时默认会一起盖上；传 use_seal=false 可只用签名"}


def _build_marks(args: dict, override: dict | None = None) -> list[dict]:
    """组装印记列表：签名 + 按 use_seal 决定的电子章。

    不传 pos 时每份文件各自按正文自动避让；override 用于逐文件微调。
    """
    marks: list[dict] = []
    override = override or {}
    sig = BASE / "signature_current.png"
    prefer = args.get("prefer", "bottom_right")
    sig_pos = override.get("pos", args.get("pos"))
    if sig.exists() and args.get("use_signature", True):
        marks.append({"png": sig.read_bytes(),
                      "width": float(args.get("sig_width", 0.24)),
                      "prefer": prefer,
                      "pos": tuple(sig_pos[:2]) if sig_pos and len(sig_pos) >= 2 else None})
    seal = BASE / "seal_current.png"
    # 有章就默认盖，除非显式 use_seal=false
    use_seal = bool(args.get("use_seal", seal.exists()))
    seal_pos = override.get("seal_pos", args.get("seal_pos"))
    if use_seal and seal.exists():
        marks.append({"png": seal.read_bytes(),
                      "width": float(args.get("seal_width", 0.18)),
                      "prefer": args.get("seal_prefer", prefer),
                      "pos": tuple(seal_pos[:2]) if seal_pos and len(seal_pos) >= 2 else None})
    return marks


def stamp(args: dict) -> dict:
    pdfs = args.get("pdfs") or []
    if not pdfs:
        return {"ok": False, "error": "pdfs 不能为空"}
    if not ((BASE / "signature_current.png").exists() or (BASE / "seal_current.png").exists()):
        return {"ok": False, "error": "还没有签名或电子章，请先调用 upload_signature / upload_seal"}
    pages = args.get("pages", "last")
    positions = args.get("positions") or {}
    results = []
    for name in pdfs:
        src = resolve_file(name, dirs=(OUTPUT_DIR, SIGNED_DIR))
        if not src:
            results.append({"pdf": name, "ok": False, "msg": "not found"})
            continue
        marks = _build_marks(args, positions.get(name) or positions.get(src.name) or {})
        try:
            out = signature.stamp_pdf_multi(src, marks, Path(f"{src.stem}_signed.pdf"), pages=pages)
            results.append({"pdf": str(out), "name": out.stem, "ok": True})
        except Exception as e:
            results.append({"pdf": name, "ok": False, "msg": str(e)})
    return {"ok": True, "results": results}


def merge_materials(args: dict) -> dict:
    files = args.get("files") or []
    if not files:
        return {"ok": False, "error": "files 不能为空"}
    paths = _paths(files)
    if not paths:
        return {"ok": False, "error": "文件都没找到"}
    try:
        out = proc.merge_pack(paths, MERGED_DIR / f"材料包_{datetime.now():%H%M%S}.pdf",
                              args.get("title", ""))
        import pymupdf
        pages = pymupdf.open(out).page_count
        return {"ok": True, "pdf": str(out), "name": out.stem, "pages": pages}
    except Exception as e:
        return {"ok": False, "error": f"合并失败: {e}"}


def admin_process(args: dict) -> dict:
    files = args.get("files") or []
    footer = bool(args.get("footer", False))
    side_seal = bool(args.get("side_seal", False))
    if not files or not (footer or side_seal):
        return {"ok": False, "error": "需要 files 且至少选择 footer 或 side_seal"}
    seal = BASE / "seal_current.png"
    sig = BASE / "signature_current.png"
    # 骑缝章优先用电子章，回退到签名
    side_image = seal if seal.exists() else sig
    if side_seal and not side_image.exists():
        return {"ok": False, "error": "骑缝章需要先调用 upload_seal 或 upload_signature"}
    results = []
    for name in files:
        src = resolve_file(name)
        if not src:
            results.append({"pdf": name, "ok": False, "msg": "not found"})
            continue
        try:
            inp = WORK_DIR / "mcp_in.pdf"
            tmp = WORK_DIR / "mcp_proc.pdf"
            shutil.copy2(src, inp)
            cur = inp
            if footer:
                proc.add_page_footers(cur, tmp)
                cur = tmp
            if side_seal:
                sealed = WORK_DIR / "mcp_sealed.pdf"
                proc.add_side_seal(cur, sealed, side_image.read_bytes())
                cur = sealed
            target = OUTPUT_DIR / f"{src.stem}_processed.pdf"
            n = 2
            while target.exists():
                target = OUTPUT_DIR / f"{src.stem}_processed{n}.pdf"
                n += 1
            shutil.move(str(cur), str(target))
            results.append({"pdf": str(target), "name": target.stem, "ok": True})
        except Exception as e:
            results.append({"pdf": name, "ok": False, "msg": str(e)})
    return {"ok": True, "results": results}


def list_printer(args: dict) -> dict:
    pr = printer.default_printer()
    return {"ok": True, "printer": pr, "ready": bool(pr)}


def print_pdfs(args: dict) -> dict:
    pdfs = args.get("pdfs") or []
    if not pdfs:
        return {"ok": False, "error": "pdfs 不能为空"}
    targets = _paths(pdfs)
    if not targets:
        return {"ok": False, "error": "文件都没找到"}
    pr = printer.default_printer()
    if not pr:
        return {"ok": False, "error": "没有找到默认打印机"}
    results = printer.print_pdfs([str(p) for p in targets], pr)
    return {"ok": True, "printer": pr, "results": results}


def clear_workspace(args: dict) -> dict:
    removed = 0
    for d in (OUTPUT_DIR, SIGNED_DIR, MERGED_DIR):
        for f in d.iterdir():
            if f.is_file():
                f.unlink()
                removed += 1
    for name in ("signature_current.png", "seal_current.png"):
        p = BASE / name
        if p.exists():
            p.unlink()
            removed += 1
    return {"ok": True, "removed": removed}


# ---------- 工具注册表（供协议层生成 tools/list） ----------

def _schema(props: dict, required: list | None = None) -> dict:
    s = {"type": "object", "properties": props}
    if required:
        s["required"] = required
    return s


TOOLS = [
    {"name": "workspace_status",
     "description": "查看行政通当前工作区：有哪些已转好的 PDF、是否已上传签名/电子章、默认打印机。编排开头调用它判断还缺什么材料。",
     "inputSchema": _schema({}), "handler": workspace_status},
    {"name": "import_files",
     "description": "把本地材料文件导入行政通并自动转 PDF（dws / 邮件下载后的入口）。paths 是本地文件路径列表，支持 pdf/doc/docx/wps/ppt/pptx/xls/xlsx/txt/rtf/图片/zip。返回结构化命名结果，后续工具用返回的 name 引用。",
     "inputSchema": _schema({"paths": {"type": "array", "items": {"type": "string"}, "description": "本地文件路径列表"}}, ["paths"]),
     "handler": import_files},
    {"name": "upload_signature",
     "description": "从本地图片设置当前电子签名，自动抠除白底/浅色背景。盖章工具会使用它。tol 默认 30，去不干净可增大。",
     "inputSchema": _schema({"path": {"type": "string", "description": "签名图片本地路径"}, "tol": {"type": "integer", "description": "抠图容差，默认 30"}}, ["path"]),
     "handler": upload_signature},
    {"name": "upload_seal",
     "description": "从本地图片设置当前电子章（圆形/椭圆印章照片），自动抠除白底。stamp 时默认与签名一起盖上；tol 默认 30，去不干净可增大。",
     "inputSchema": _schema({"path": {"type": "string", "description": "电子章图片本地路径"}, "tol": {"type": "integer", "description": "抠图容差，默认 30"}}, ["path"]),
     "handler": upload_seal},
    {"name": "stamp",
     "description": "给指定 PDF 盖签名和/或电子章，生成新的 *_signed.pdf（原文件保留）。默认把已上传的签名与电子章都盖上，每份文件按自身正文各自自动避让落点，不会所有文件盖同一处；use_signature/use_seal 可分别关闭。positions 可按文件名传入 {\"pos\":[x,y],\"seal_pos\":[x,y]} 做单文件微调（x/y 为页面比例）。pages: last/all/1,2,3/first。",
     "inputSchema": _schema({"pdfs": {"type": "array", "items": {"type": "string"}},
                             "pages": {"type": "string", "description": "盖章页，默认 last"},
                             "prefer": {"type": "string", "description": "签名落点，默认 bottom_right"},
                             "sig_width": {"type": "number", "description": "签名宽度比例，默认 0.24"},
                             "use_signature": {"type": "boolean", "description": "是否盖签名，默认 true"},
                             "use_seal": {"type": "boolean", "description": "是否盖电子章，有章时默认 true"},
                             "seal_width": {"type": "number", "description": "电子章宽度比例，默认 0.18"},
                             "seal_prefer": {"type": "string", "description": "电子章落点，默认跟随 prefer"},
                             "positions": {"type": "object", "description": "可选：按文件名指定单文件落点 {\"文件名.pdf\": {\"pos\": [x,y], \"seal_pos\": [x,y]}}；未指定则自动避让"}}, ["pdfs"]),
     "handler": stamp},
    {"name": "merge_materials",
     "description": "把多份 PDF 按顺序合并成一个材料包并自动生成封面清单。files 按页序排列，title 为标题。",
     "inputSchema": _schema({"files": {"type": "array", "items": {"type": "string"}},
                             "title": {"type": "string"}}, ["files"]),
     "handler": merge_materials},
    {"name": "admin_process",
     "description": "行政加工：加页脚页码（footer）、骑缝章（side_seal）。骑缝章优先用电子章、否则用签名，需先上传其中之一。返回加工后的新 PDF。",
     "inputSchema": _schema({"files": {"type": "array", "items": {"type": "string"}},
                             "footer": {"type": "boolean"}, "side_seal": {"type": "boolean"}}, ["files"]),
     "handler": admin_process},
    {"name": "list_printer",
     "description": "查询本机默认打印机，打印前确认是否就绪。",
     "inputSchema": _schema({}), "handler": list_printer},
    {"name": "print_pdfs",
     "description": "把 PDF 批量打印到默认打印机，所有页统一等比适配成 A4 出纸（客户端会自动拉起 Print Client）。pdfs 通常传 *_signed 或材料包的 name。",
     "inputSchema": _schema({"pdfs": {"type": "array", "items": {"type": "string"}}}, ["pdfs"]),
     "handler": print_pdfs},
    {"name": "clear_workspace",
     "description": "清空行政通工作区全部中间文件和当前签名、电子章。仅在用户明确要求时调用。",
     "inputSchema": _schema({}), "handler": clear_workspace},
]

TOOL_MAP = {t["name"]: t for t in TOOLS}
