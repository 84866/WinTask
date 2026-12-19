# -*- coding: utf-8 -*-
"""R1（回看 N 天 + 对账防重复跑）+ R5（所有跳过留痕）专项测试。

覆盖：
  - collect_backlog：今天/多日漏跑候选生成、子日级任务排除、窗口边界；
  - TaskExecutor._scan_backlog：对账后排除已处理日子（防重复弹窗/重复跑）、无 UI 时不扫描；
  - App._has_run_on：按日期命中执行账本；
  - App._append_history / _apply_catchup：跳过按『真实漏跑日期』写账本（R5）。
"""
from datetime import datetime, timedelta, date

import executor as ex_mod
import scheduler_core as sc
import task_scheduler as ts


def test_collect_backlog_today_and_multiday():
    """日级任务：回看窗口内每一天（含今天）目标已过时都算候选。"""
    now = datetime(2026, 9, 28, 10, 0, 0)  # 周一 10:00，回看 7 天到 9-22
    task = {"id": "a", "enabled": True, "action": "启动",
            "path": "C:\\Windows\\System32\\notepad.exe", "time": "09:00",
            "repeat": "interval", "every_unit": "days", "every_n": 1}
    res = sc.collect_backlog([task], now, backlog_days=7)
    assert len(res) == 7
    assert all(c["task"] is task for c in res)
    dates = sorted(c["date"] for c in res)
    assert dates[0] == date(2026, 9, 22)
    assert dates[-1] == date(2026, 9, 28)


def test_collect_backlog_excludes_subday():
    """子日级（每 N 分/时）任务不在补跑概念内 -> 0 候选。"""
    now = datetime(2026, 9, 28, 10, 0, 0)
    task = {"id": "b", "enabled": True, "action": "启动",
            "path": "C:\\Windows\\System32\\notepad.exe", "time": "09:00",
            "repeat": "interval", "every_unit": "minutes", "every_n": 30}
    assert sc._subday_period(task) is not None
    assert sc.collect_backlog([task], now, backlog_days=7) == []


def test_collect_backlog_future_not_included():
    """今天目标时刻尚未到来 -> 不计入漏跑。"""
    now = datetime(2026, 9, 28, 8, 0, 0)  # 早于 09:00
    task = {"id": "f", "enabled": True, "action": "启动",
            "path": "C:\\Windows\\System32\\notepad.exe", "time": "09:00",
            "repeat": "interval", "every_unit": "days", "every_n": 1}
    res = sc.collect_backlog([task], now, backlog_days=7)
    # 今天 09:00 未到 -> 今天不算；过去 6 天算
    dates = sorted(c["date"] for c in res)
    assert date(2026, 9, 28) not in dates
    assert len(res) == 6


def test_scan_backlog_reconcile_prevents_duplicate():
    """已对账（该日有执行记录）的漏跑不再弹窗，且标记已触发防重复跑。"""
    now = datetime(2026, 9, 28, 10, 0, 0)
    reconciled = {"id": "c", "enabled": True, "action": "启动",
                  "path": "C:\\Windows\\System32\\notepad.exe", "time": "09:00",
                  "repeat": "interval", "every_unit": "days", "every_n": 1}
    fresh = {"id": "d", "enabled": True, "action": "启动",
             "path": "C:\\Windows\\System32\\notepad.exe", "time": "09:00",
             "repeat": "interval", "every_unit": "days", "every_n": 1}
    captured = []
    ex = ex_mod.TaskExecutor(
        get_tasks_callback=lambda: [reconciled, fresh],
        on_catchup=lambda c: captured.append(c),
        backlog_days=7,
        history_lookup=lambda tid, d: tid == "c",  # c 全部已处理，d 全部未处理
    )
    ex._scan_backlog([reconciled, fresh], now)
    assert len(captured) == 1
    missed = captured[0]
    assert all(c["task"].get("id") == "d" for c in missed)   # 仅 fresh 进弹窗
    assert len(missed) == 7                                   # fresh 的 7 天全进弹窗
    # reconciled 任务：每一天均标记已触发（防重复跑），且不进 pending
    for i in range(7):
        dd = date(2026, 9, 22) + timedelta(days=i)
        assert ex._triggered.get(f"c:exec:{dd.isoformat()}") is True
    assert "c" not in ex._pending_catchup
    assert "d" in ex._pending_catchup


def test_scan_backlog_skipped_when_no_handler():
    """on_catchup=None（测试/无 UI）时不扫描，不污染 _pending_catchup。"""
    now = datetime(2026, 9, 28, 10, 0, 0)
    task = {"id": "d", "enabled": True, "action": "启动",
            "path": "C:\\Windows\\System32\\notepad.exe", "time": "09:00",
            "repeat": "interval", "every_unit": "days", "every_n": 1}
    ex = ex_mod.TaskExecutor(
        get_tasks_callback=lambda: [task],
        on_catchup=None,
        backlog_days=7,
        history_lookup=lambda tid, d: False,
    )
    ex._scan_backlog([task], now)
    assert ex._pending_catchup == set()
    assert ex._triggered == {}


def test_has_run_on(gui_app):
    """R1 对账辅助：按日期命中执行账本。"""
    gui_app._append_history("r1_task2", "success", "x", "schedule",
                            ts="2026-09-25 08:30:00")
    assert gui_app._has_run_on("r1_task2", date(2026, 9, 25)) is True
    assert gui_app._has_run_on("r1_task2", date(2026, 9, 26)) is False
    assert gui_app._has_run_on("nonexist", date(2026, 9, 25)) is False


def test_append_history_uses_explicit_ts(gui_app):
    """R5：_append_history 接受 ts 覆盖，按真实漏跑日期写账本。"""
    gui_app._append_history("r1_task", "skip", "测试", "catchup",
                            ts="2026-09-25 09:00:00")
    rec = next(r for r in gui_app._history if r["tid"] == "r1_task")
    assert rec["ts"] == "2026-09-25 09:00:00"
    assert rec["result"] == "skip"


def test_apply_catchup_skip_records_correct_date(gui_app):
    """R5：跳过按『真实漏跑日期』写账本，不被误记为今天。"""
    task = {"id": "r1_skip", "name": "跳过测试", "action": "启动",
            "time": "09:00", "repeat": "once",
            "_missed_date": "2026-09-25",
            "_missed_target": datetime(2026, 9, 25, 9, 0, 0)}
    gui_app._apply_catchup(task, False)
    rec = next(r for r in gui_app._history if r["tid"] == "r1_skip")
    assert rec["result"] == "skip"
    assert rec["ts"] == "2026-09-25 09:00:00"
    assert rec["source"] == "catchup"
