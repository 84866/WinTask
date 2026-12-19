# -*- coding: utf-8 -*-
"""V1.0.13：每 N 单位（分钟/小时/天/周/月）间隔逻辑单元测试（P1-1 迁移至 pytest）。"""
from datetime import datetime, date, timedelta

import task_scheduler as ts

TE = ts.TaskExecutor


def _t(**kw):
    base = {
        "id": 1, "enabled": True, "name": "t", "action": "启动",
        "path": __file__, "time": "08:00", "repeat": "interval",
        "every_n": 1, "every_unit": "days", "start_date": "2026-07-01",
    }
    base.update(kw)
    return base


def test_subday_period():
    assert TE._subday_period(_t(every_unit="minutes", every_n=5)) == timedelta(minutes=5)
    assert TE._subday_period(_t(every_unit="hours", every_n=2)) == timedelta(hours=2)
    assert TE._subday_period(_t(every_unit="days", every_n=3)) is None
    assert TE._subday_period(_t(every_unit="weeks")) is None
    assert TE._subday_period({"repeat": "once"}) is None


def test_day_matches_days():
    task = _t(every_unit="days", every_n=3, start_date="2026-07-01")
    assert TE._interval_day_matches(task, date(2026, 7, 1))   # delta 0
    assert not TE._interval_day_matches(task, date(2026, 7, 2))
    assert TE._interval_day_matches(task, date(2026, 7, 4))   # delta 3
    assert not TE._interval_day_matches(task, date(2026, 6, 30))  # 早于起始


def test_day_matches_days_exclude_weekends():
    task = _t(every_unit="days", every_n=1, start_date="2026-07-01", exclude_weekends=True)
    # 2026-07-04 是周六, 07-05 周日
    assert not TE._interval_day_matches(task, date(2026, 7, 4))
    assert not TE._interval_day_matches(task, date(2026, 7, 5))
    assert TE._interval_day_matches(task, date(2026, 7, 6))   # 周一


def test_day_matches_weeks():
    # 2026-07-01 是周三
    task = _t(every_unit="weeks", every_n=2, start_date="2026-07-01")
    assert TE._interval_day_matches(task, date(2026, 7, 1))    # 第0周
    assert not TE._interval_day_matches(task, date(2026, 7, 8))  # 第1周
    assert TE._interval_day_matches(task, date(2026, 7, 15))   # 第2周
    assert not TE._interval_day_matches(task, date(2026, 7, 2))  # 非同一星期几


def test_day_matches_months():
    task = _t(every_unit="months", every_n=1, start_date="2026-07-15")
    assert TE._interval_day_matches(task, date(2026, 7, 15))
    assert TE._interval_day_matches(task, date(2026, 8, 15))
    assert TE._interval_day_matches(task, date(2026, 9, 15))
    assert not TE._interval_day_matches(task, date(2026, 8, 16))
    task2 = _t(every_unit="months", every_n=2, start_date="2026-07-15")
    assert not TE._interval_day_matches(task2, date(2026, 8, 15))  # 隔1月
    assert TE._interval_day_matches(task2, date(2026, 9, 15))      # 隔2月


def test_next_scheduled_minutes():
    now = datetime(2026, 7, 26, 8, 3, 30)
    task = _t(every_unit="minutes", every_n=5, start_date="2026-07-26", time="08:00")
    nxt = ts.compute_next_scheduled(task, now)
    # 锚点 08:00，每5分钟 -> 08:00,08:05... now=08:03:30 下一次 08:05
    assert nxt == datetime(2026, 7, 26, 8, 5, 0), nxt


def test_next_scheduled_hours():
    now = datetime(2026, 7, 26, 9, 30, 0)
    task = _t(every_unit="hours", every_n=2, start_date="2026-07-26", time="08:00")
    nxt = ts.compute_next_scheduled(task, now)
    # 08:00,10:00,... now=09:30 下一次 10:00
    assert nxt == datetime(2026, 7, 26, 10, 0, 0), nxt


def test_next_scheduled_days():
    now = datetime(2026, 7, 26, 9, 0, 0)
    task = _t(every_unit="days", every_n=3, start_date="2026-07-01", time="08:00")
    nxt = ts.compute_next_scheduled(task, now)
    # delta%3==0 的日期: 07-01,04,...,25,28 ; now 07-26 09:00 已过当天 -> 07-28 08:00
    assert nxt == datetime(2026, 7, 28, 8, 0, 0), nxt


def test_is_missed_subday_false():
    # 分钟/小时级不参与错过补跑
    now = datetime(2026, 7, 26, 10, 0, 0)
    task = _t(every_unit="minutes", every_n=5, start_date="2026-07-26", time="08:00")
    assert TE._is_missed(task, now) is False


def test_is_missed_days_true():
    now = datetime(2026, 7, 26, 10, 0, 0)  # 目标 08:00 已过
    task = _t(every_unit="days", every_n=1, start_date="2026-07-26", time="08:00")
    assert TE._is_missed(task, now) is True


def test_backward_compat_no_unit():
    # 旧配置无 every_unit -> 视为 days
    task = {"repeat": "interval", "every_n": 2, "start_date": "2026-07-01"}
    assert TE._subday_period(task) is None
    assert TE._interval_day_matches(task, date(2026, 7, 3))
    assert not TE._interval_day_matches(task, date(2026, 7, 2))
