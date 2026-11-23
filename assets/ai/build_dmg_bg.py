# -*- coding: utf-8 -*-
"""生成 dmg 安装引导背景（行政通）。

布局与 electron-src/build_dmg.py 的图标坐标对齐：
  - 左托盘圆（app 拖入位）中心≈(180, 210)
  - 右托盘圆（Applications）中心≈(480, 210)
  - 中间蓝色箭头指向右侧
输出 660x400 与 @2x 两张。
"""
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

OUT = Path(__file__).resolve().parent.parent  # assets/

FONT = "/System/Library/Fonts/Hiragino Sans GB.ttc"
BLUE = (77, 121, 255)
INK = (47, 44, 44)
GREY = (110, 108, 104)


def font(size, bold=False):
    try:
        return ImageFont.truetype(FONT, size, index=1 if bold else 0)
    except Exception:
        return ImageFont.truetype(FONT, size)


def centered(d, text, cx, cy, f, fill, anchor="mm"):
    d.text((cx, cy), text, font=f, fill=fill, anchor=anchor)


def build(scale: int) -> Image.Image:
    W, H = 660 * scale, 400 * scale
    img = Image.new("RGB", (W, H), (252, 251, 248))
    px = img.load()
    # 细微纸纹噪点
    rnd = random.Random(7)
    for y in range(H):
        for x in range(W):
            n = rnd.randint(-3, 3)
            base = 252 + n
            px[x, y] = (max(0, min(255, base)),
                        max(0, min(255, base - 1)),
                        max(0, min(255, base - 4)))
    d = ImageDraw.Draw(img)

    # 标题
    centered(d, "行政通", W * 0.5, 52 * scale, font(58 * scale, bold=True), INK)
    # 副标语
    centered(d, "自动转 PDF · 电子签名 · 电子章 · 批量打印", W * 0.5, 100 * scale, font(15 * scale), GREY)
    centered(d, "拖到 Applications 完成安装", W * 0.5, 124 * scale, font(16 * scale, bold=True), INK)

    # 箭头（从左圆指向右圆）
    ax0, ax1, ay = 250 * scale, 405 * scale, 143 * scale
    d.rounded_rectangle((ax0, ay - 7 * scale, ax1 - 18 * scale, ay + 7 * scale),
                        radius=7 * scale, fill=BLUE)
    d.polygon([(ax1 - 26 * scale, ay - 18 * scale),
               (ax1 + 2 * scale, ay),
               (ax1 - 26 * scale, ay + 18 * scale)], fill=BLUE)

    # 两个蓝色圆形托盘（与 build_dmg.py 图标坐标对应）
    r = 62 * scale
    for cx in (180 * scale, 480 * scale):
        d.ellipse((cx - r, 210 * scale - r, cx + r, 210 * scale + r), fill=BLUE)

    # 底部提示
    centered(d, "安装后从启动台打开 · 首次运行若提示验证，右键图标选「打开」",
             W * 0.5, H - 26 * scale, font(12 * scale), GREY)
    return img


if __name__ == "__main__":
    build(1).save(OUT / "dmg_background.png")
    build(2).resize((1320, 800), Image.Resampling.LANCZOS).save(OUT / "dmg_background@2x.png")
    print("saved dmg_background.png / dmg_background@2x.png")
