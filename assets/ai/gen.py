# -*- coding: utf-8 -*-
"""可选的图像资产生成工具（仅用于生成品牌宣传图，运行主程序不需要）。

通过环境变量配置，不内置任何密钥或内网地址：
    ZGCI_API_KEY       — API Key
    ZGCI_IMAGE_ENDPOINT — 图像生成接口地址（含 /v1/images/generations 路径）
    ZGCI_IMAGE_MODEL    — 模型名，默认 qwen-image

示例：
    ZGCI_API_KEY=xxx ZGCI_IMAGE_ENDPOINT=https://... python3 gen.py name "a red seal" 1024x1024
"""
import os
import sys
import base64
import pathlib

import requests

KEY = os.environ.get("ZGCI_API_KEY", "").strip()
ENDPOINT = os.environ.get("ZGCI_IMAGE_ENDPOINT", "").strip()
MODEL = os.environ.get("ZGCI_IMAGE_MODEL", "qwen-image")
OUT = pathlib.Path(__file__).parent


def gen(name, prompt, size="1024x1024", n=1):
    if not KEY or not ENDPOINT:
        raise RuntimeError(
            "请先设置环境变量 ZGCI_API_KEY 与 ZGCI_IMAGE_ENDPOINT。"
            "此脚本仅用于再生成品牌素材，不影响主程序运行。"
        )
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {KEY}"})
    r = s.post(
        ENDPOINT,
        json={"model": MODEL, "prompt": prompt, "size": size, "n": n},
        timeout=300,
    )
    r.raise_for_status()
    data = r.json()["data"]
    paths = []
    for i, item in enumerate(data):
        p = OUT / f'{name}{"" if len(data) == 1 else f"_{i+1}"}.png'
        p.write_bytes(base64.b64decode(item["b64_json"]))
        paths.append(p)
    return paths


if __name__ == "__main__":
    ps = gen(
        sys.argv[1],
        sys.argv[2],
        sys.argv[3] if len(sys.argv) > 3 else "1024x1024",
    )
    for p in ps:
        print(p)
