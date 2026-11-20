# -*- coding: utf-8 -*-
"""批量打印：调用系统 lp 命令打印到本机默认打印机"""
import shutil
import subprocess
from pathlib import Path


LPSTAT = shutil.which("lpstat") or "/usr/bin/lpstat"
LP = shutil.which("lp") or "/usr/bin/lp"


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


def print_pdfs(pdf_paths: list[str], printer: str | None = None) -> list[dict]:
    """批量打印 PDF 到默认打印机，返回每个文件的结果"""
    if printer is None:
        printer = default_printer()
    results = []
    for p in pdf_paths:
        if not p or not Path(LP).exists():
            results.append({"path": p, "ok": False, "msg": "lp command unavailable"})
            continue
        cmd = [LP]
        if printer:
            cmd += ["-d", printer]
        cmd.append(p)
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        ok = r.returncode == 0
        msg = (r.stdout or r.stderr).strip()
        results.append({"path": p, "ok": ok, "msg": msg})
    return results
