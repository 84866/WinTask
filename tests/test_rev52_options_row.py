# -*- coding: utf-8 -*-
"""修订 52 守卫（静态 / 不依赖 Tcl）：跳过节假日落位 + 排除周末改名。

本测试只解析源码文本，不在导入链里加载 tkinter，故在无 Tcl 的 CI 沙箱也能跑。
真实 UI 行为（显隐联动、tooltip）由 tests/test_dialog.py 的 tk 用例在本机 Tcl 环境覆盖。
"""
import os
import ast

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "task_scheduler.py")


def _src_text():
    with open(SRC, encoding="utf-8") as f:
        return f.read()


def _func_source(name):
    tree = ast.parse(_src_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(_src_text(), node) or ""
    return ""


def test_exclude_weekend_renamed():
    t = _src_text()
    # 仅看真实 UI 标签赋值（注释里的「由排除周末改名」不算）
    assert 'text="排除周末"' not in t, "UI 标签「排除周末」应改名为「跳过周末」"
    assert 'text="跳过周末"' in t


def test_skip_holidays_moved_to_schedule_section():
    sched = _func_source("_build_schedule_section")
    adv = _func_source("_build_advanced_section")
    assert 'text="跳过节假日"' in sched, "选项行应包含「跳过节假日」标签"
    assert '_switch_row(self.advanced_frame, "跳过节假日"' not in adv, \
        "高级选项不应再含「跳过节假日」开关行调用"


def test_options_row_section_level_and_layout():
    t = _src_text()
    assert "self.options_frame" in t, "选项行应提升到段级 self.options_frame"
    assert "opt_exclude_weekend" in t and "opt_align" in t, "① ③ 子容器应存在"
    assert "opt_skip_holiday" in t, "② 跳过节假日子容器应存在"
    ui = _func_source("_update_repeat_ui")
    assert "opt_exclude_weekend" in ui and "opt_align" in ui
    assert "opt_skip_holiday" in ui


def test_badge_count_excludes_skip_holidays():
    badge = _func_source("_update_advanced_badge")
    assert "skip_holidays_var" not in badge, "徽章计数应移除 skip_holidays 分支（收紧为 2 类）"
