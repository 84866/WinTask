"""跳过节假日回归（设计稿 §12 三场景：堵故障 A / 故障 B / 补跑不补假期）。

纯内核测试，不依赖 tkinter；直接驱动 scheduler_core 的 _is_skipped / is_due_now /
compute_next_scheduled / collect_backlog，并模拟「跳过下一次」右键对 skip_dates 的写入。
"""

import os
import sys

import scheduler_core as sc  # noqa: F401  (用于全局日历复位)
from scheduler_core import (
    set_holiday_calendar,
    parse_holiday_calendar,
    is_due_now,
    compute_next_scheduled,
    collect_backlog,
    _is_skipped,
)
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _daily(task_extra=None):
    t = {
        "enabled": True,
        "time": "08:00",
        "repeat": "interval",
        "every_unit": "days",
        "every_n": 1,
        "skip_dates": [],
    }
    if task_extra:
        t.update(task_extra)
    return t


def test_is_due_now_skips_holiday_fault_a():
    """故障 A：元旦当天 is_due_now 必须 False（不会真触发）。"""
    set_holiday_calendar(["2026-01-01"], [])
    task = _daily({"skip_holidays": True})
    due, _ = is_due_now(task, datetime(2026, 1, 1, 9, 0))
    assert due is False, "元旦应被节假日跳过"
    # 未勾选则照常
    task_off = _daily({"skip_holidays": False})
    due2, _ = is_due_now(task_off, datetime(2026, 1, 1, 9, 0))
    assert due2 is True, "未勾选节假日开关的任务元旦应照常"


def test_skip_once_hits_next_real_day_fault_b():
    """故障 B：『跳过下一次』应命中假期后首日（01-02），只占 1 个名额。"""
    set_holiday_calendar(["2026-01-01"], [])
    task = _daily({"skip_holidays": True})
    # 模拟右键 _ctx_skip_once：把 compute_next_scheduled 的结果日 append 进 skip_dates
    nxt = compute_next_scheduled(task, datetime(2026, 1, 1, 9, 0))
    assert nxt is not None and nxt.date().isoformat() == "2026-01-02", \
        "跳过下一次应命中假期后首日 01-02（非 01-01）"
    task["skip_dates"] = [nxt.date().isoformat()]
    assert task["skip_dates"][-1] == "2026-01-02"
    # 01-02 当天 is_due_now 应为 False（被本次跳过占用），且仅 1 个名额
    due, _ = is_due_now(task, datetime(2026, 1, 2, 9, 0))
    assert due is False, "跳过下一次命中的 01-02 应被跳过"
    assert len(task["skip_dates"]) == 1, "跳过下一次只占 1 个名额"
    # 假期本身（01-01）不在 skip_dates，但仍因节假日不触发——验证两机制独立
    assert _is_skipped(task, datetime(2026, 1, 1).date()) is True


def test_collect_backlog_skips_holiday():
    """补跑窗口不把假期当漏跑补跑。"""
    set_holiday_calendar(["2026-01-01"], [])
    task = _daily({"skip_holidays": True})
    # 1-05 回看 7 天，01-01 是假期，不应进补跑候选
    backlog = collect_backlog([task], datetime(2026, 1, 5, 9, 0), backlog_days=7)
    dates = {x["date"].isoformat() for x in backlog}
    assert "2026-01-01" not in dates, "假期不应被补跑"


def test_holiday_range_expands_and_crosses():
    """真实 3 天假期区间：展开 + 下次执行跨过整段。"""
    raw = ["2026-01-01~2026-01-03"]
    good, bad = parse_holiday_calendar(raw)
    assert len(good) == 3 and not bad
    set_holiday_calendar(raw, [])
    task = _daily({"skip_holidays": True})
    assert is_due_now(task, datetime(2026, 1, 1, 9, 0))[0] is False
    assert is_due_now(task, datetime(2026, 1, 2, 9, 0))[0] is False
    assert is_due_now(task, datetime(2026, 1, 3, 9, 0))[0] is False
    nxt = compute_next_scheduled(task, datetime(2026, 1, 1, 9, 0))
    assert nxt is not None and nxt.date().isoformat() == "2026-01-04"


def test_holiday_full_year_2026():
    """用户提供的 2026 全年 14 段应展开为 33 天。"""
    raw = ["20260101,20260103", "20260215,20260223", "20260404,20260406",
           "20260501,20260505", "20260619,20260621", "20260925,20260927",
           "20261001,20261007"]
    good, bad = parse_holiday_calendar(raw)
    assert len(good) == 33 and not bad


def test_parse_holiday_bad_lines_reported():
    """坏行返回供 UI 标红，且单日/自动交换端点正确。"""
    good, bad = parse_holiday_calendar(
        ["2026-10-08", "20260103,20260101", "not-a-date", ""])
    # 10-08(1) + 01-01~01-03(3) = 4 个合法日；第 3 行坏
    assert len(good) == 4
    assert bad == [(2, "not-a-date")]


def teardown_module(module):
    # 复位全局日历，避免污染其它用例
    set_holiday_calendar([], [])
