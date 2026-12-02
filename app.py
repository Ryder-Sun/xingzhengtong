# -*- coding: utf-8 -*-
"""本地 Web 工具主入口：批量导入→结构化转PDF→电子签→批量打印"""
import io
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import pymupdf
from flask import Flask, jsonify, render_template, request, send_file, send_from_directory

import converter
import printer
import proc
import signature

from paths import DATA_DIR as BASE, UPLOAD_DIR, OUTPUT_DIR, SIGNED_DIR, MERGED_DIR, WORK_DIR, ensure_dirs
ensure_dirs()

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024


def resolve_file(name: str, dirs=(OUTPUT_DIR, SIGNED_DIR, MERGED_DIR), prefer: Path | None = None):
    """把前端传来的（可能 URL 编码/超长的）文件名安全映射到目录内真实文件。

    直接 Path(unquote(name)) 会因编码后超过 255 字节触发 OSError。
    改为：先 unquote，再在候选目录内做「精确匹配 → 前缀匹配 → 去编码前缀匹配」。
    返回真实 Path 或 None，绝不抛异常。"""
    if not name:
        return None
    raw = unquote(str(name))
    base = Path(raw).name          # 去掉任何路径成分，防穿越
    candidates = [prefer] if prefer else list(dirs)
    # 1) 精确匹配
    for d in candidates:
        if d is None:
            continue
        try:
            hit = d / base
            if hit.is_file():
                return hit
        except OSError:
            pass
    # 2) 目录内遍历：去掉 URL 编码前缀/后缀的真实文件
    for d in candidates:
        if d is None:
            continue
        try:
            for f in d.iterdir():
                if not f.is_file():
                    continue
                if f.name == base or f.name.startswith(base) or base.startswith(f.stem):
                    return f
        except OSError:
            pass
    return None

SUPPORTED = {".pdf", ".doc", ".docx", ".wps", ".ppt", ".pptx", ".xls", ".xlsx",
             ".txt", ".rtf", ".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif",
             ".tiff", ".zip"}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/upload", methods=["POST"])
def upload():
    """批量上传文件 → 解压→解析→结构化命名→统一转PDF"""
    files = request.files.getlist("files")
    if not files:
        return jsonify({"ok": False, "error": "no files"}), 400
    saved = []
    for f in files:
        # secure_filename 会丢弃中文，改为自实现的安全清洗（保留中文）
        raw = Path(f.filename or "file").name
        name = converter.safe_name(raw)
        if not name:
            name = f"file_{datetime.now().strftime('%H%M%S%f')}"
        path = UPLOAD_DIR / f"{datetime.now().strftime('%H%M%S%f')}_{name}"
        f.save(path)
        saved.append(path)
    results = converter.process_batch(saved)
    ok = [r for r in results if r["pdf"]]
    fail = [r for r in results if not r["pdf"]]
    return jsonify({"ok": True, "converted": ok, "failed": fail})


@app.route("/output/<path:name>")
def output_file(name):
    return send_from_directory(OUTPUT_DIR, name)


@app.route("/signed/<path:name>")
def signed_file(name):
    return send_from_directory(SIGNED_DIR, name)


@app.route("/export/signed", methods=["POST"])
def export_signed():
    """批量导出签名版 PDF：打包成 zip 下载。

    body.files 为空或省略 → 导出 signed/ 下全部 PDF；
    传入文件名列表（支持 "名字.pdf" 或 "signed/名字.pdf"）→ 只导出这些。
    """
    data = request.get_json(force=True) or {}
    names = data.get("files") or []
    targets: list[Path] = []
    seen: set[str] = set()
    if names:
        for name in names:
            hit = resolve_file(name, dirs=(SIGNED_DIR, MERGED_DIR), prefer=SIGNED_DIR)
            if hit and hit.name not in seen:
                seen.add(hit.name)
                targets.append(hit)
    else:
        targets = sorted(f for d in (SIGNED_DIR, MERGED_DIR) for f in d.iterdir()
                         if f.is_file() and f.suffix.lower() == ".pdf")
    if not targets:
        return jsonify({"ok": False, "error": "没有可导出的签名版 PDF"}), 404
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in targets:
            zf.write(f, arcname=f.name)
    buf.seek(0)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"行政通_签名版_{len(targets)}份_{stamp}.zip"
    return send_file(buf, mimetype="application/zip", as_attachment=True,
                     download_name=filename)


@app.route("/signature", methods=["POST"])
def upload_signature():
    """上传电子签图片 → 自动抠除背景"""
    f = request.files.get("file")
    if not f:
        return jsonify({"ok": False, "error": "no file"}), 400
    tol = int(request.form.get("tol", 30))
    try:
        processed = signature.remove_background(f.read(), tol=tol)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
    sig_path = BASE / "signature_current.png"
    sig_path.write_bytes(processed)
    return jsonify({"ok": True, "size": len(processed)})


@app.route("/signature/current")
def current_signature():
    """返回抠图后的签名 PNG"""
    sig_path = BASE / "signature_current.png"
    if not sig_path.exists():
        return jsonify({"ok": False}), 404
    resp = send_from_directory(BASE, "signature_current.png", mimetype="image/png")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/seal", methods=["POST"])
def upload_seal():
    """上传电子章图片 → 自动抠除背景"""
    f = request.files.get("file")
    if not f:
        return jsonify({"ok": False, "error": "no file"}), 400
    tol = int(request.form.get("tol", 30))
    try:
        processed = signature.remove_background(f.read(), tol=tol)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
    seal_path = BASE / "seal_current.png"
    seal_path.write_bytes(processed)
    return jsonify({"ok": True, "size": len(processed)})


@app.route("/seal/current")
def current_seal():
    """返回抠图后的电子章 PNG"""
    seal_path = BASE / "seal_current.png"
    if not seal_path.exists():
        return jsonify({"ok": False}), 404
    resp = send_from_directory(BASE, "seal_current.png", mimetype="image/png")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/seal/remove", methods=["POST"])
def remove_seal():
    """移除当前电子章（不影响签名）"""
    seal_path = BASE / "seal_current.png"
    if seal_path.exists():
        seal_path.unlink()
    return jsonify({"ok": True})


def _collect_marks(data: dict, override: dict | None = None) -> list[dict]:
    """从请求体组装印记列表：签名 + 可选电子章。

    override 用于逐文件位置：前端可以为每个 PDF 单独微调，未微调则
    传 None，由 signature.find_blank_spot 按该文件内容自动避让。
    """
    marks: list[dict] = []
    override = override or {}
    prefer = data.get("prefer", "bottom_right")
    pos = override.get("pos", data.get("pos"))
    sig_path = BASE / "signature_current.png"
    if sig_path.exists():
        marks.append({"png": sig_path.read_bytes(),
                      "width": float(data.get("sig_width", 0.24)),
                      "prefer": prefer,
                      "pos": (tuple(pos[:2]) if pos and len(pos) >= 2 else None)})
    seal_path = BASE / "seal_current.png"
    use_seal = bool(data.get("use_seal", seal_path.exists()))
    if use_seal and seal_path.exists():
        seal_pos = override.get("seal_pos", data.get("seal_pos"))
        marks.append({"png": seal_path.read_bytes(),
                      "width": float(data.get("seal_width", 0.18)),
                      "prefer": data.get("seal_prefer", prefer),
                      "pos": (tuple(seal_pos[:2]) if seal_pos and len(seal_pos) >= 2 else None)})
    return marks


@app.route("/preview", methods=["POST"])
def preview():
    """试穿预览：内存中盖印记（不落盘），渲染目标页为 PNG 返回。
    返回 JSON：{ok, img(base64), pos, seal_pos, manual:bool}"""
    data = request.get_json(force=True)
    pdf = data.get("pdf", "")
    pages = data.get("pages", "last")
    src = resolve_file(pdf, dirs=(OUTPUT_DIR, SIGNED_DIR))
    if not src:
        return jsonify({"ok": False, "error": "pdf not found"}), 404
    positions = data.get("positions") or {}
    per_file = positions.get(pdf) or positions.get(src.name) or {}
    marks = _collect_marks(data, per_file)
    if not marks:
        return jsonify({"ok": False, "error": "signature or seal not found"}), 404
    try:
        png, rects = signature.preview_page_multi(src, marks, pages=pages)
        import base64
        sig_pos = rects[0] if rects else None
        seal_pos = rects[1] if len(rects) > 1 else None
        return jsonify({"ok": True, "img": base64.b64encode(png).decode(),
                        "pos": sig_pos, "seal_pos": seal_pos,
                        "manual": bool(data.get("pos"))})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/render/<area>/<path:name>")
def render_page(area, name):
    """渲染 PDF 指定页为 PNG（area: output/signed/merged）"""
    page_no = request.args.get("page", "last")
    bases = {"output": (OUTPUT_DIR,), "signed": (SIGNED_DIR,), "merged": (MERGED_DIR,)}
    dirs = bases.get(area, (OUTPUT_DIR, SIGNED_DIR, MERGED_DIR))
    src = resolve_file(name, dirs=dirs)
    if not src:
        return jsonify({"ok": False, "error": "not found"}), 404
    try:
        png = signature.render_page_png(src, page_no)
        return app.response_class(png, mimetype="image/png")
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/clear", methods=["POST"])
def clear_all():
    """一键清空：删除 output/ 与 signed/ 全部文件及当前签名图"""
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
    return jsonify({"ok": True, "removed": removed})


@app.route("/files", methods=["GET"])
def list_files():
    """页面刷新后恢复 output/ 与 signed/ 文件列表"""
    def ls(d: Path):
        return sorted(f.name for f in d.iterdir() if f.is_file())
    return jsonify({"ok": True, "output": ls(OUTPUT_DIR), "signed": ls(SIGNED_DIR),
                    "merged": ls(MERGED_DIR),
                    "signature": (BASE / "signature_current.png").exists(),
                    "seal": (BASE / "seal_current.png").exists()})


@app.route("/merged/<path:name>")
def merged_file(name):
    return send_from_directory(MERGED_DIR, name)


@app.route("/admin_process", methods=["POST"])
def admin_process():
    """行政加工：页脚页码 / 骑缝章（作用于已勾选的 output 或 signed 文件）"""
    data = request.get_json(force=True)
    files = data.get("files", [])
    footer = bool(data.get("footer", False))
    side_seal = bool(data.get("side_seal", False))
    if not files or not (footer or side_seal):
        return jsonify({"ok": False, "error": "no files or no processing selected"}), 400
    # 骑缝章优先用电子章，没上传章则回退到签名
    seal_path = BASE / "seal_current.png"
    sig_path = BASE / "signature_current.png"
    side_image = seal_path if seal_path.exists() else sig_path
    results = []
    for f in files:
        src = resolve_file(f)
        if not src:
            results.append({"pdf": f, "ok": False, "msg": "not found"}); continue
        try:
            tmp_in = WORK_DIR / "work_in.pdf"
            tmp_out = WORK_DIR / "work_proc.pdf"
            shutil.copy2(src, tmp_in)
            cur = tmp_in
            if footer:
                proc.add_page_footers(cur, tmp_out)
                cur = tmp_out
            if side_seal:
                if not side_image.exists():
                    results.append({"pdf": f, "ok": False, "msg": "请先上传签名或电子章"}); continue
                nxt = tmp_in if cur is tmp_out else tmp_out
                proc.add_side_seal(cur, nxt, side_image.read_bytes())
                cur = nxt
            target = OUTPUT_DIR / f"{src.stem}_processed.pdf"
            n = 2
            while target.exists():
                target = OUTPUT_DIR / f"{src.stem}_processed{n}.pdf"; n += 1
            shutil.move(str(cur), str(target))
            for t in (tmp_in, tmp_out):
                if t.exists():
                    t.unlink()
            results.append({"pdf": str(target), "ok": True,
                            "name": target.stem})
        except Exception as e:
            results.append({"pdf": f, "ok": False, "msg": str(e)})
    return jsonify({"ok": True, "results": results})


@app.route("/merge", methods=["POST"])
def merge_pack():
    """合并材料包：勾选的 PDF 按列表顺序合并 + 自动封面清单"""
    data = request.get_json(force=True)
    files = data.get("files", [])
    title = (data.get("title") or "").strip()
    if not files:
        return jsonify({"ok": False, "error": "no files"}), 400
    paths = []
    for f in files:
        hit = resolve_file(f)
        if hit:
            paths.append(hit)
    if not paths:
        return jsonify({"ok": False, "error": "files not found"}), 404
    try:
        stamp = datetime.now().strftime("%H%M%S")
        out = proc.merge_pack(paths, MERGED_DIR / f"材料包_{stamp}.pdf", title)
        return jsonify({"ok": True, "pdf": str(out), "name": out.stem,
                        "pages": pymupdf.open(out).page_count})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/stamp", methods=["POST"])
def stamp():
    """对指定 PDF 盖签名 / 电子章 → 生成新 PDF 到 signed/ 目录"""
    data = request.get_json(force=True)
    pdfs = data.get("pdfs", [])
    pages = data.get("pages", "last")
    if not ((BASE / "signature_current.png").exists() or
            (BASE / "seal_current.png").exists()):
        return jsonify({"ok": False, "error": "请先上传签名或电子章"}), 400
    positions = data.get("positions") or {}
    results = []
    for p in pdfs:
        src = resolve_file(p, dirs=(OUTPUT_DIR, SIGNED_DIR))
        if not src:
            results.append({"pdf": p, "ok": False, "msg": "not found"})
            continue
        per_file = positions.get(p) or positions.get(src.name) or {}
        marks = _collect_marks(data, per_file)
        out_name = f"{src.stem}_signed.pdf"
        try:
            out = signature.stamp_pdf_multi(src, marks, Path(out_name), pages=pages)
            results.append({"pdf": str(out), "ok": True})
        except Exception as e:
            results.append({"pdf": p, "ok": False, "msg": str(e)})
    return jsonify({"ok": True, "results": results})


@app.route("/printer")
def get_printer():
    pr = printer.default_printer()
    return jsonify({"ok": bool(pr), "printer": pr})


@app.route("/print", methods=["POST"])
def print_files():
    """批量打印到默认打印机"""
    data = request.get_json(force=True)
    pdfs = data.get("pdfs", [])
    if not pdfs:
        return jsonify({"ok": False, "error": "no files"}), 400
    pr = printer.default_printer()
    if not pr:
        return jsonify({"ok": False, "error": "no default printer found"}), 500
    # 前端传的是 "signed/xxx.pdf" / "merged/xxx.pdf" / "output/xxx.pdf" 这类相对标识，
    # 后端进程 cwd 不固定（客户端里尤其如此），先解析成绝对路径再交给 lp。
    area_dirs = {"output": OUTPUT_DIR, "signed": SIGNED_DIR, "merged": MERGED_DIR}
    resolved = []
    for p in pdfs:
        raw = unquote(str(p))
        head = raw.split("/", 1)[0]
        if head in area_dirs:
            hit = resolve_file(raw, dirs=(area_dirs[head],), prefer=area_dirs[head])
        else:
            hit = resolve_file(raw)
        resolved.append(str(hit) if hit else raw)
    results = printer.print_pdfs(resolved, pr, a4=True)
    return jsonify({"ok": True, "printer": pr, "a4": True, "results": results})


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 8742))
    print(f"行政通启动: http://0.0.0.0:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)
