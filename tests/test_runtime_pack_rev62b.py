# -*- coding: utf-8 -*-
"""修订 62b 回归：纯运行包白名单逻辑（P1 拆分两种分发包）。

核心是 r65_runtime_pack.py 的 in_whitelist()：只收 WinTask/ + 校验.txt，
从源头杜绝 tests/scripts/design/根目录开发文件混入。
测试用 importlib 从文件路径加载脚本（不 import 到主程序命名空间），
只测纯函数与源码守卫，不实际打包、不启动 EXE。
"""
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CANDIDATES = [
    os.path.join(ROOT, "r65_runtime_pack.py"),
    os.path.join(os.path.dirname(ROOT), "WinTask_v1.0.46_分享包", "r65_runtime_pack.py"),
]
SCRIPT = next((c for c in CANDIDATES if os.path.exists(c)), None)


def _load():
    assert SCRIPT is not None, "找不到 r65_runtime_pack.py"
    spec = importlib.util.spec_from_file_location("r65_runtime_pack", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_whitelist_accepts_runtime_only():
    mod = _load()
    assert mod.in_whitelist("校验.txt") is True
    assert mod.in_whitelist("WinTask/WinTask.exe") is True
    assert mod.in_whitelist("WinTask/_internal/base_library.zip") is True
    assert mod.in_whitelist("WinTask/_internal/PIL/_imaging.pyd") is True


def test_whitelist_rejects_dev_files():
    mod = _load()
    for p in ["tests/test_x.py", "scripts/audit.py", "design/a.html",
              "task_scheduler.py", "CHANGELOG.md", "build_r36.log",
              "_diag.png", "task_scheduler.py.bak_20260930",
              "WinTask_v1.0.57.zip", "_stash_r64/x.zip"]:
        assert mod.in_whitelist(p) is False, f"不应收 {p}"


def test_whitelist_backslash_normalized():
    """Windows 反斜杠路径要归一化后判定。"""
    mod = _load()
    assert mod.in_whitelist("WinTask\\_internal\\base_library.zip") is True
    assert mod.in_whitelist("tests\\test_x.py") is False


def test_runtime_zip_name_distinct_from_source():
    """运行包名必须带 _运行包 后缀，不覆盖源码分享包。"""
    mod = _load()
    assert mod.ZIP_PATH.endswith("WinTask_v1.0.57_运行包.zip"), mod.ZIP_PATH
    assert "运行包" in os.path.basename(mod.ZIP_PATH)


def test_script_has_all_assertions():
    """脚本须含五条硬断言的关键字。"""
    with open(SCRIPT, encoding="utf-8") as f:
        src = f.read()
    for probe in ["in_whitelist", "REQUIRED_INTERNAL", "BANNED_DEPS",
                  "三处 MD5", "testzip", "条目数"]:
        assert probe in src, f"脚本缺 {probe}"


def test_no_build_no_launch():
    """AST 级验证：脚本不得 import subprocess 或调用进程启动 API。"""
    import ast
    with open(SCRIPT, encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=SCRIPT)
    imported = set()
    called = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            called.add(node.func.id)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            called.add(node.func.attr)
    assert "subprocess" not in imported, "不应 import subprocess"
    assert not ({"system", "Popen", "run", "call"} & called), "不应调用进程 API"
    assert "main" in called, "脚本入口应在 __main__ 调 main()"
