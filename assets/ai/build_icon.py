# -*- coding: utf-8 -*-
"""把 qwen-image 生成的图标素材适配为 macOS 应用图标。

流程：
  1. 从四角 flood-fill 去掉生成图的白底（文档本身的白色不与边缘连通，不会被误删）
  2. 边缘轻微羽化，避免白边锯齿
  3. 输出 1024x1024 透明主图
  4. 生成完整 .iconset（16/32/64/128/256/512/1024 及 @2x）
  5. 调用 iconutil 生成 .icns
"""
import sys
import shutil
import subprocess
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent


def remove_white_background(src: Path, dst: Path, threshold: int = 238) -> None:
    im = Image.open(src).convert('RGBA')
    w, h = im.size
    arr = np.array(im).copy()
    rgb = arr[:, :, :3]

    # 从四条边界出发，只把"与边缘连通的近白像素"变透明。
    light = (rgb.min(axis=2) >= threshold)
    visited = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if light[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if light[y, x] and not visited[y, x]:
                visited[y, x] = True
                q.append((y, x))

    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and light[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    # 只清掉真正接近白色的连通区域；稍暗的抗锯齿边缘用羽化 alpha 过渡。
    alpha = arr[:, :, 3].astype(np.float32)
    alpha[visited] = 0
    soft = Image.fromarray(alpha.astype(np.uint8), 'L').filter(ImageFilter.GaussianBlur(0.6))
    arr[:, :, 3] = np.array(soft)

    # 去白边：squircle 轮廓上残留的白底抗锯齿像素，按所在行的背景渐变色回填。
    alpha_now = arr[:, :, 3]
    outer = alpha_now == 0
    near = outer.copy()
    for _ in range(3):
        near |= (np.roll(near, 1, 0) | np.roll(near, -1, 0)
                 | np.roll(near, 1, 1) | np.roll(near, -1, 1))
    rgb = arr[:, :, :3]
    white = rgb.min(axis=2) > 195
    bad = near & (~outer) & white
    bg_rows = np.zeros((h, 3), dtype=np.uint8)
    last = np.array([0, 26, 72], dtype=np.uint8)
    candidates = [int(w * f) for f in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)]
    for y in range(h):
        found = None
        for x in candidates:
            if alpha_now[y, x] > 250 and rgb[y, x].min() < 180:
                found = rgb[y, x].copy()
                break
        if found is None:
            found = last
        else:
            last = found
        bg_rows[y] = found
    ys, xs = np.where(bad)
    arr[ys, xs, :3] = bg_rows[ys]

    Image.fromarray(arr, 'RGBA').save(dst)


def build_iconset(master: Path, iconset: Path) -> None:
    if iconset.exists():
        shutil.rmtree(iconset)
    iconset.mkdir(parents=True)
    src = Image.open(master).convert('RGBA')
    sizes = {
        'icon_16x16.png': 16,
        'icon_16x16@2x.png': 32,
        'icon_32x32.png': 32,
        'icon_32x32@2x.png': 64,
        'icon_64x64.png': 64,
        'icon_128x128.png': 128,
        'icon_128x128@2x.png': 256,
        'icon_256x256.png': 256,
        'icon_256x256@2x.png': 512,
        'icon_512x512.png': 512,
        'icon_512x512@2x.png': 1024,
    }
    for name, size in sizes.items():
        src.resize((size, size), Image.Resampling.LANCZOS).save(iconset / name)


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / 'baoxiao_icon_v2.png'
    master = ASSETS / 'baoxiao_icon_master.png'
    iconset = ASSETS / 'baoxiao.iconset'
    icns = ASSETS / 'baoxiao.icns'

    remove_white_background(src, master)
    build_iconset(master, iconset)
    if icns.exists():
        icns.unlink()
    subprocess.run(['iconutil', '-c', 'icns', str(iconset), '-o', str(icns)], check=True)
    print(f'master : {master}')
    print(f'iconset: {iconset}')
    print(f'icns   : {icns}')


if __name__ == '__main__':
    main()
