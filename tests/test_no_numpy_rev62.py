# -*- coding: utf-8 -*-
"""修订 62（V1.0.57）回归：程序不依赖 numpy，出包排除科学计算栈。

背景：构建环境装过 numpy 2.5.0（含 19MB OpenBLAS），但程序 6 个源码模块
无一处 import numpy——PyInstaller COLLECT 按环境把它连带收进包，白塞 26MB。
本测试锁定：① 运行源码不 import numpy/scipy；② spec 显式排除；
③ 出包脚本有"包内不得有 numpy"硬断言。全部只读，不建 Tk、不启动 EXE。
"""
import os

import task_scheduler as ts

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_version_bumped():
    assert ts.APP_VERSION.startswith("V1.0.")
    assert ts.APP_VERSION_DISPLAY == ts.APP_VERSION.replace("V", "v")


def test_runtime_sources_do_not_import_numpy():
    """6 个运行模块（非 scripts/ 探针）不得 import numpy/scipy/pandas。"""
    mods = ["task_scheduler.py", "scheduler_core.py", "executor.py",
            "notifier.py", "widgets.py", "theme.py"]
    banned = ("import numpy", "from numpy", "import scipy", "from scipy",
              "import pandas", "from pandas")
    for m in mods:
        p = os.path.join(ROOT, m)
        with open(p, encoding="utf-8") as f:
            src = f.read()
        for b in banned:
            assert b not in src, f"{m} 不应含 {b}"


def test_spec_excludes_scientific_stack():
    """WinTask.spec 的 excludes 必须含 numpy/scipy。"""
    p = os.path.join(ROOT, "WinTask.spec")
    with open(p, encoding="utf-8") as f:
        spec = f.read()
    for name in ("numpy", "scipy"):
        assert f"'{name}'" in spec or f'"{name}"' in spec, f"spec excludes 缺 {name}"


def test_release_script_has_no_numpy_assertion():
    """出包脚本必须有'包内不得有 numpy/scipy'硬断言（源码/构建目录任一处）。"""
    candidates = [
        os.path.join(ROOT, "r64_release.py"),
        os.path.join(os.path.dirname(ROOT), "WinTask_v1.0.46_分享包", "r64_release.py"),
    ]
    p = next((c for c in candidates if os.path.exists(c)), None)
    assert p is not None, "找不到 r64_release.py"
    with open(p, encoding="utf-8") as f:
        src = f.read()
    assert "openblas" in src.lower(), "出包脚本缺 OpenBLAS 检测"
    assert "FATAL" in src and "numpy" in src.lower(), "出包脚本缺 numpy 硬断言"


def test_spec_keeps_bootstrap_files():
    """排除科学计算栈不能误伤 onedir 引导文件（回归修订 32 血训）。"""
    p = os.path.join(ROOT, "WinTask.spec")
    with open(p, encoding="utf-8") as f:
        spec = f.read()
    # datas 里的图标资源仍在；excludes 里不应含会被误伤的引导项
    assert "WinTask.ico" in spec
    assert "_internal/base_library" not in spec  # 从未显式排除引导文件
