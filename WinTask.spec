# -*- mode: python ; coding: utf-8 -*-

import os

# 资源目录：优先 SPECPATH（PyInstaller 注入的 spec 所在目录），回退当前工作目录
try:
    _HERE = os.path.abspath(SPECPATH)
except NameError:
    _HERE = os.path.abspath(os.getcwd())

_ICO = os.path.join(_HERE, "WinTask.ico")
_AVATAR = os.path.join(_HERE, "avatar.gif")
# V1.0.27 修订 4：侧栏底部品牌图（由 WinTask.ico 的 256x256 帧导出）
_LOGO = os.path.join(_HERE, "logo.png")

a = Analysis(
    ['task_scheduler.py'],
    pathex=[],
    binaries=[],
    datas=[(_AVATAR, '.'), (_ICO, '.'), (_LOGO, '.')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # V1.0.57 修订 62：构建环境装过 numpy 2.5.0（含 OpenBLAS 19MB），但程序源码
    # 无一处 import numpy（仅 scripts/px_probe_ui.py 探针用）——PyInstaller COLLECT
    # 按环境把它连带收进来，白塞 26MB。显式排除 numpy/scipy 及科学计算栈。
    excludes=['numpy', 'scipy', 'pandas', 'matplotlib'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='WinTask',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=_ICO,
)

# 构建修订 16：onedir 打包——二进制/资源随文件夹分发（dist/WinTask/_internal/），
# 启动不再把整个包解压到 %TEMP%\_MEI，消除 onefile 模式下的运行时解压 + 杀软扫描开销。
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='WinTask',
)
