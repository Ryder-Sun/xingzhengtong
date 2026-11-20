# -*- coding: utf-8 -*-
"""统一路径解析：源码模式=项目目录，PyInstaller 打包模式=~/Library/Application Support/报销通

打包后 __file__ 指向只读的 bundle 内部，所有可写数据（上传件/PDF/签名/输出）必须落到用户目录。
模板等只读资源仍由 Flask 从 bundle 内的 templates/ 读取，不走这里。
"""
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)

if FROZEN:
    DATA_DIR = Path.home() / "Library" / "Application Support" / "报销通"
else:
    DATA_DIR = Path(__file__).parent

UPLOAD_DIR = DATA_DIR / "uploads"
OUTPUT_DIR = DATA_DIR / "output"
SIGNED_DIR = DATA_DIR / "signed"
MERGED_DIR = DATA_DIR / "merged"
WORK_DIR = DATA_DIR / "work"


def ensure_dirs():
    for d in (UPLOAD_DIR, OUTPUT_DIR, SIGNED_DIR, MERGED_DIR, WORK_DIR):
        d.mkdir(parents=True, exist_ok=True)


ensure_dirs()
