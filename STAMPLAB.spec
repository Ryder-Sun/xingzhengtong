# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：STAMP·LAB macOS 桌面应用"""
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None

hidden = []
for mod in ("docx", "pymupdf", "PIL", "lxml"):
    hidden += collect_submodules(mod)

a = Analysis(
    ["launcher.py"],
    pathex=[],
    binaries=[],
    datas=[("templates", "templates")],   # Flask 模板随 bundle 打包
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pytest", "IPython"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="STAMP-LAB",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,               # GUI app，不弹终端窗口
    disable_windowed_traceback=False,
    target_arch="arm64",
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="STAMP-LAB",
)

app = BUNDLE(
    coll,
    name="STAMP·LAB.app",
    icon=None,
    bundle_identifier="com.stamplab.desktop",
    info_plist={
        "NSHighResolutionCapable": True,
        "CFBundleShortVersionString": "1.0.0",
        "LSMinimumSystemVersion": "11.0",
    },
)
