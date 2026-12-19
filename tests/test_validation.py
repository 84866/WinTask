# -*- coding: utf-8 -*-
"""P1-2 任务配置校验测试：脏数据（如 time:"25:99"）不再静默不触发，而是被校验并显式暴露。

分为两部分：
  1) validate_task 纯函数：覆盖各类脏数据应被识别为错误；
  2) GUI 集成：注入非法任务后，列表行内出现红色「配置错误」徽章，且 _task_errors 命中。
"""

import tkinter as tk

import task_scheduler as ts
from scheduler_core import validate_task


def _valid_task(**over):
    """构造一个完全合法的任务（启动 / 仅一次 / 09:30），用于对照。"""
    t = {
        "id": 1,
        "enabled": True,
        "name": "每日备份",
        "action": "启动",
        "path": "C:/x/backup.exe",
        "args": "",
        "hidden": False,
        "warning": True,
        "warn_lead": 60,
        "time": "09:30",
        "repeat": "once",
        "days": [],
        "every_n": 1,
        "every_unit": "days",
        "exclude_weekends": False,
        "align": False,
        "once_date": "2026-09-12",
        "until": "",
        "exclude_start": "",
        "exclude_end": "",
        "start_date": "2026-09-12",
    }
    t.update(over)
    return t


# ----------------------------------------------------------------------
# 1) validate_task 纯函数
# ----------------------------------------------------------------------

def test_valid_task_ok():
    assert validate_task(_valid_task()) == []


# ----------------------------------------------------------------------
# P0-3：程序/进程路径可达性（既不在磁盘也不在 PATH 中 → 启动后会被静默跳过）
# 注：此校验属『应用层 / 环境相关』，落在 SchedulerApp._validate_task_paths
#     （仅 _load_config 启动时调用），而非纯函数 validate_task——
#     以免污染 _validate_all 的纯配置契约（无头测试中 fake 路径应视为合法）。
# ----------------------------------------------------------------------

def test_validate_task_paths_flags_unreachable_enabled(gui_app):
    # 启用任务指向不存在且不在 PATH 的路径 → 必须追加报错（否则调度器会静默跳过）
    gui_app.tasks = [_valid_task(id=1, path="C:/no/such/backup.exe")]
    gui_app._task_errors = {}
    gui_app._validate_task_paths()
    assert 1 in gui_app._task_errors
    assert any("不可达" in e for e in gui_app._task_errors[1]), gui_app._task_errors


def test_validate_task_paths_ok_for_existing_file(gui_app):
    # 指向真实存在的文件（本测试文件）→ 不报路径错误
    gui_app.tasks = [_valid_task(id=1, path=__file__)]
    gui_app._task_errors = {}
    gui_app._validate_task_paths()
    assert 1 not in gui_app._task_errors


def test_validate_task_paths_ignores_disabled(gui_app):
    # 禁用任务即使路径不可达也不报错（不会运行，无需告警）
    gui_app.tasks = [_valid_task(id=1, enabled=False, path="C:/no/such/backup.exe")]
    gui_app._task_errors = {}
    gui_app._validate_task_paths()
    assert 1 not in gui_app._task_errors


def test_validate_task_paths_resolves_via_which(gui_app, monkeypatch):
    # 仅存在于 PATH 的命令（如 notepad.exe）应视为可达，不报错
    monkeypatch.setattr(
        ts.shutil, "which",
        lambda p: r"C:\Windows\System32\notepad.exe" if p == "notepad.exe" else None)
    gui_app.tasks = [_valid_task(id=1, path="notepad.exe")]
    gui_app._task_errors = {}
    gui_app._validate_task_paths()
    assert 1 not in gui_app._task_errors


def test_time_out_of_range_hours():
    errs = validate_task(_valid_task(time="25:00"))
    assert any("time" in e and "永不触发" in e for e in errs)


def test_time_out_of_range_minutes():
    errs = validate_task(_valid_task(time="09:99"))
    assert any("time" in e and "永不触发" in e for e in errs)


def test_time_bad_format():
    errs = validate_task(_valid_task(time="ab:cd"))
    assert any("time" in e for e in errs)


def test_time_empty():
    errs = validate_task(_valid_task(time=""))
    assert any("time" in e for e in errs)


def test_repeat_unknown():
    errs = validate_task(_valid_task(repeat="foo"))
    assert any("重复类型" in e for e in errs)


def test_weekly_no_days():
    errs = validate_task(_valid_task(repeat="weekly", days=[]))
    assert any("星期" in e and "永不触发" in e for e in errs)


def test_weekly_bad_day():
    errs = validate_task(_valid_task(repeat="weekly", days=[0, 9]))
    assert any("星期取值越界" in e for e in errs)


def test_interval_bad_n():
    errs = validate_task(_valid_task(repeat="interval", every_n=0, every_unit="days"))
    assert any("间隔数无效" in e for e in errs)


def test_interval_bad_unit():
    errs = validate_task(_valid_task(repeat="interval", every_unit="years"))
    assert any("间隔单位" in e for e in errs)


def test_once_missing_date():
    errs = validate_task(_valid_task(repeat="once", once_date=""))
    assert any("once_date" in e and "永不触发" in e for e in errs)


def test_once_bad_date():
    errs = validate_task(_valid_task(repeat="once", once_date="2026/09/12"))
    assert any("once_date" in e for e in errs)


def test_launch_missing_path():
    errs = validate_task(_valid_task(action="启动", path=""))
    assert any("path" in e for e in errs)


def test_unknown_action():
    errs = validate_task(_valid_task(action="未知动作"))
    assert any("动作类型" in e for e in errs)


def test_until_bad_format():
    errs = validate_task(_valid_task(until="2026/09/12"))
    assert any("until" in e for e in errs)


def test_exclude_bad_format():
    errs = validate_task(_valid_task(exclude_start="99:00", exclude_end="06:00"))
    assert any("排除时间段" in e for e in errs)


def test_disabled_task_with_bad_time_still_flagged():
    # 禁用任务的脏数据也暴露，避免用户启用后再次静默不触发
    errs = validate_task(_valid_task(enabled=False, time="99:99"))
    assert any("永不触发" in e for e in errs)


# ----------------------------------------------------------------------
# 2) GUI 集成
# ----------------------------------------------------------------------

def _find_label_with_text(widget, txt):
    if widget.winfo_class() == "Label" and widget.cget("text") == txt:
        return widget
    for c in widget.winfo_children():
        r = _find_label_with_text(c, txt)
        if r is not None:
            return r
    return None


def test_gui_invalid_row_badge(gui_app):
    good = _valid_task(id=1, name="好任务")
    bad = _valid_task(id=2, name="坏任务", time="25:99")
    gui_app.tasks = [good, bad]
    gui_app._refresh_list()

    # 校验结果应只命中坏任务
    assert len(gui_app._task_errors) == 1
    assert 2 in gui_app._task_errors
    assert any("永不触发" in e for e in gui_app._task_errors[2])

    # 坏任务行内应出现红色「配置错误」徽章
    row = gui_app._row_frames.get(2, {}).get("frame")
    assert row is not None, "坏任务行框架应存在"
    badge = _find_label_with_text(row, "配置错误")
    assert badge is not None, "无效任务行应出现红色配置错误徽章"


def test_gui_valid_no_badge(gui_app):
    gui_app.tasks = [_valid_task(id=1, name="好任务")]
    gui_app._refresh_list()
    assert gui_app._task_errors == {}
    row = gui_app._row_frames.get(1, {}).get("frame")
    assert _find_label_with_text(row, "配置错误") is None


def test_validate_all_counts(gui_app):
    gui_app.tasks = [
        _valid_task(id=1),
        _valid_task(id=2, time="99:00"),
        _valid_task(id=3, repeat="weekly", days=[]),
    ]
    n = gui_app._validate_all()
    assert n == 2
    assert set(gui_app._task_errors.keys()) == {2, 3}
