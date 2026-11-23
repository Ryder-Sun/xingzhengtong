# -*- coding: utf-8 -*-
"""用 dmgbuild 重建带安装引导背景的 dmg（electron-builder 的 dmg 背景在 APFS 下不可靠）。

图标来自 assets/baoxiao.icns，需在打包 .app 时已写入 Contents/Resources/icon.icns。
"""
import shutil
import subprocess
from pathlib import Path

import dmgbuild

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / 'dist-electron' / 'mac-arm64' / '行政通.app'
OUT = ROOT / 'dist-electron' / '行政通-1.0.0-arm64.dmg'
BG = ROOT / 'assets' / 'dmg_background.png'
SRC = Path('/tmp/xingzhengtong_src')
TMP_OUT = ROOT / 'dist-electron' / '.行政通-building.dmg'


def main() -> None:
    assert APP.exists(), f'找不到 {APP}'
    assert BG.exists(), f'找不到 {BG}'

    if SRC.exists():
        shutil.rmtree(SRC)
    SRC.mkdir()
    shutil.copytree(APP, SRC / '行政通.app')
    # 必须是直接指向 /Applications 的软链，不能在里面先 mkdir 再 ln -s
    (SRC / 'Applications').symlink_to('/Applications')

    settings = {
        'background': str(BG),
        'icon_locations': {
            '行政通.app': (180, 216),
            'Applications': (480, 216),
        },
        'window_rect': ((200, 120), (660, 400)),
        'icon_size': 64,
        'text_size': 12,
        'show_icon_preview': True,
        'include_icon_view_settings': 'auto',
        'include_list_view_settings': 'auto',
        'format': 'ULFO',
        'files': [str(SRC / '行政通.app')],
        'symlinks': {'Applications': '/Applications'},
    }

    if TMP_OUT.exists():
        TMP_OUT.unlink()
    dmgbuild.build_dmg(str(TMP_OUT), '行政通', settings=settings)
    shutil.move(str(TMP_OUT), str(OUT))
    print(f'dmg: {OUT}')
    print(f'size: {OUT.stat().st_size / 1024 / 1024:.1f} MB')


if __name__ == '__main__':
    main()
