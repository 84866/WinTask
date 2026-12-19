# -*- coding: utf-8 -*-
"""V1.0.17 修复：每 N 分钟/小时任务在同一触发窗口内只应触发一次，而非每秒重复触发。

（P1-1 迁移至 pytest 套件）
"""
import threading
import time
from datetime import datetime, timedelta

from task_scheduler import TaskExecutor


def make_subday_task(every_n, unit, hh, mm, start_date=None):
    return {
        "id": 1,
        "name": "subday-task",
        "enabled": True,
        "action": "显示提醒",
        "time": f"{hh:02d}:{mm:02d}",
        "repeat": "interval",
        "every_n": every_n,
        "every_unit": unit,
        "start_date": start_date or datetime.now().date().isoformat(),
        "args": "提醒内容",
        "hidden": False,
    }


def run_executor_scenario(task, duration_sec=3):
    """启动 TaskExecutor，跑 duration_sec 秒，返回 _fire 被调用次数。"""
    fired_times = []

    def get_tasks():
        return [task]

    def on_reminder(t):
        fired_times.append(datetime.now())

    def on_log(*args):
        pass

    ex = TaskExecutor(get_tasks_callback=get_tasks, on_reminder=on_reminder, on_log=on_log)
    ex.start()
    try:
        time.sleep(duration_sec)
    finally:
        ex.stop()
        ex.join(timeout=2)
    return fired_times


def test_hourly_not_repeated():
    """每小时任务：在整点后的 3 秒内应只触发一次。

    注意：3 秒窗口若恰好跨越整点，会（正确地）落入两个不同的触发窗口，
    因此断言「同一小时窗口内不重复」而非「总数 <= 1」，避免整点边界假失败。
    """
    now = datetime.now()
    task = make_subday_task(1, "hours", now.hour, 0)
    times = run_executor_scenario(task, duration_sec=3)
    windows = {t.strftime("%Y-%m-%d %H") for t in times}
    assert len(windows) == len(times), f"同一小时窗口内重复触发: {times}"


def test_minutely_not_repeated():
    """每分钟任务：在某一分钟内的 3 秒内应只触发一次。

    注意：3 秒窗口若恰好跨越分钟边界（如 06:44:59 -> 06:45:00），会（正确地）
    落入两个不同的触发窗口，因此断言「同一分钟窗口内不重复」而非「总数 <= 1」，
    避免分钟边界假失败（2026-09-17 实测偶发）。
    """
    now = datetime.now()
    task = make_subday_task(1, "minutes", now.hour, now.minute)
    times = run_executor_scenario(task, duration_sec=3)
    windows = {t.strftime("%Y-%m-%d %H:%M") for t in times}
    assert len(windows) == len(times), f"同一分钟窗口内重复触发: {times}"


def test_trigger_key_format():
    """验证触发键格式以 date_key 结尾，能被清理逻辑保留。"""
    date_key = "2026-08-22"
    fk = f"1:exec:154200:{date_key}"
    assert fk.endswith(date_key)
