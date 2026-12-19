# -*- coding: utf-8 -*-
"""V1.0.18 功能测试：对齐整点 / 配置原子写与备份恢复 / 执行失败通知 / 单实例互斥。

（P1-1 迁移至 pytest 套件：原脚本在模块顶层顺序执行所有断言，现拆分为独立 test_* 函数。）
"""
import json
import os
import shutil
import tempfile
import tkinter as tk
from datetime import datetime, timedelta

import pytest

import task_scheduler as ts
from task_scheduler import (TaskExecutor, TaskEditDialog, SchedulerApp,
                            compute_next_scheduled, _aligned_time,
                            _atomic_write_json, _restore_config_from_backup,
                            create_single_instance_mutex, release_single_instance_mutex,
                            _platform_has_win32)


# ---------------------------------------------------------------------------
# 1) 对齐整点：_aligned_time 纯函数
# ---------------------------------------------------------------------------

def test_aligned_time():
    t1730 = datetime(2026, 8, 22, 17, 30, 0)
    t1600 = datetime(2026, 8, 22, 16, 0, 0)
    t2350 = datetime(2026, 8, 22, 23, 50, 0)
    assert _aligned_time(t1730, timedelta(hours=2), future=True) == datetime(2026, 8, 22, 18, 0)
    assert _aligned_time(t1730, timedelta(hours=2), future=False) == datetime(2026, 8, 22, 16, 0)
    assert _aligned_time(t1600, timedelta(hours=2), future=True) == datetime(2026, 8, 22, 18, 0)
    assert _aligned_time(t1600, timedelta(hours=2), future=False) == datetime(2026, 8, 22, 16, 0)
    assert _aligned_time(t2350, timedelta(minutes=30), future=True) == datetime(2026, 8, 23, 0, 0)
    assert _aligned_time(t2350, timedelta(minutes=30), future=False) == datetime(2026, 8, 22, 23, 30)
    assert _aligned_time(datetime(2026, 8, 22, 9, 5), timedelta(hours=1), future=True) == datetime(2026, 8, 22, 10, 0)


# ---------------------------------------------------------------------------
# 2) 对齐整点：compute_next_scheduled 显示推算
# ---------------------------------------------------------------------------

def test_compute_next_scheduled_align():
    base = {
        "enabled": True, "repeat": "interval", "every_n": 2, "every_unit": "hours",
        "time": "09:30", "start_date": "2026-08-01",
        "skip_dates": [], "until": "", "exclude_start": "", "exclude_end": "",
    }
    t1730 = datetime(2026, 8, 22, 17, 30, 0)
    nxt = compute_next_scheduled(dict(base, align=True), t1730)
    assert nxt == datetime(2026, 8, 22, 18, 0), f"对齐: 09:30 每2小时 @17:30 -> 18:00 (got {nxt})"
    nxt = compute_next_scheduled(dict(base, align=False), datetime(2026, 8, 22, 16, 57))
    assert nxt == datetime(2026, 8, 22, 17, 30), f"非对齐回归: 09:30 每2小时 @16:57 -> 17:30 (got {nxt})"
    nxt = compute_next_scheduled(dict(base, every_n=30, every_unit="minutes", align=True),
                                  datetime(2026, 8, 22, 12, 5))
    assert nxt == datetime(2026, 8, 22, 12, 30), f"对齐: 每30分钟 @12:05 -> 12:30 (got {nxt})"
    nxt = compute_next_scheduled(dict(base, every_unit="days", align=False), t1730)
    assert nxt is not None and nxt.hour == 9 and nxt.minute == 30, f"天级单位不受 align 影响 (got {nxt})"


# ---------------------------------------------------------------------------
# 3) 配置原子写 + 滚动备份 + 损坏恢复
# ---------------------------------------------------------------------------

def test_atomic_write_and_backup():
    tmpdir = tempfile.mkdtemp(prefix="winsched_test_")
    try:
        cfg = os.path.join(tmpdir, "cfg.json")
        payload1 = {"tasks": [{"id": 1, "name": "A"}], "settings": {"log_retention_days": 90}}
        _atomic_write_json(cfg, payload1)
        assert os.path.exists(cfg) and not os.path.exists(cfg + ".tmp"), "首次写入: 主文件存在、无 tmp 残留"
        with open(cfg, "r", encoding="utf-8") as f:
            assert json.load(f) == payload1, "首次写入内容正确"

        payload2 = {"tasks": [{"id": 2, "name": "B"}], "settings": {"log_retention_days": 30}}
        _atomic_write_json(cfg, payload2)
        with open(cfg + ".bak", "r", encoding="utf-8") as f:
            assert json.load(f) == payload1, "第二次写入后 .bak 保留第一次内容"

        payload3 = {"tasks": [{"id": 3, "name": "C"}], "settings": {}}
        _atomic_write_json(cfg, payload3)
        payload4 = {"tasks": [{"id": 4, "name": "D"}], "settings": {}}
        _atomic_write_json(cfg, payload4)
        assert (os.path.exists(cfg + ".bak") and os.path.exists(cfg + ".bak.1")
                and os.path.exists(cfg + ".bak.2")), "滚动备份 .bak / .bak.1 / .bak.2 均存在"
        with open(cfg + ".bak.2", "r", encoding="utf-8") as f:
            assert json.load(f) == payload1, "最旧备份 .bak.2 内容 = 第一次写入"
        with open(cfg + ".bak", "r", encoding="utf-8") as f:
            assert json.load(f) == payload3, "最新备份 .bak 内容 = 第三次写入"
        with open(cfg, "r", encoding="utf-8") as f:
            assert json.load(f) == payload4, "主文件 = 最新内容"

        # 主文件损坏 -> 从备份恢复
        with open(cfg, "w", encoding="utf-8") as f:
            f.write("{broken json!!")
        restored = _restore_config_from_backup(cfg)
        assert restored is not None, "主配置损坏后可从备份恢复 (返回 payload)"
        with open(cfg, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data.get("tasks") == payload3.get("tasks"), "恢复后主文件回写为最新备份 (.bak) 内容"

        # 全部备份损坏 -> None
        for suf in ("", ".1", ".2"):
            with open(cfg + ".bak" + suf, "w", encoding="utf-8") as f:
                f.write("bad!")
        assert _restore_config_from_backup(cfg) is None, "备份全部损坏时返回 None"
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ---------------------------------------------------------------------------
# 4) 执行失败通知
# ---------------------------------------------------------------------------

def test_failure_notification():
    fired = []
    logs = []

    def on_fail(task, detail):
        fired.append((task.get("name"), detail))

    def on_log(task, level, msg):
        logs.append((level, msg))

    ex = TaskExecutor(get_tasks_callback=lambda: [], on_fail=on_fail, on_log=on_log)
    task = {"name": "坏任务", "action": "启动", "path": "Z:/definitely/not/exist.exe",
            "args": "", "hidden": False, "notify_email": False}
    ex._fire(task, "启动", task["path"], "interval")
    assert len(fired) == 1 and "坏任务" in fired[0][0], f"启动失败触发 on_fail (got {fired})"
    detail = fired[0][1]
    # 跨语言容错：Windows 中文区报 "[WinError 2] 系统找不到指定的文件。"，
    # 英文区报 "No such file or directory"；仅校验「文件未找到」语义，不绑定具体语言。
    assert detail, f"on_fail 携带失败原因 (got {detail!r})"
    assert ("No such file" in detail or "[WinError 2]" in detail
            or "找不到" in detail or "not exist" in detail.lower()), \
        f"on_fail 失败原因为文件未找到 (got {detail!r})"
    assert any(lvl == "执行" and "失败" in msg for lvl, msg in logs), "失败同时写入执行日志"

    ex2 = TaskExecutor(get_tasks_callback=lambda: [], on_fail=None)
    ex2._fire(task, "启动", task["path"], "interval")  # on_fail=None 不报错

    fired.clear()
    ex3 = TaskExecutor(get_tasks_callback=lambda: [], on_fail=on_fail, on_reminder=lambda t: None)
    ex3._fire({"name": "提醒", "action": "显示提醒"}, "显示提醒", "", "once")
    assert len(fired) == 0, "显示提醒动作不触发失败通知"


# ---------------------------------------------------------------------------
# 5) 单实例互斥
# ---------------------------------------------------------------------------

def test_single_instance_mutex():
    if not _platform_has_win32():
        pytest.skip("非 Windows 平台自动放行（跳过）")
    ok1, _ = create_single_instance_mutex()
    assert ok1, "首次创建互斥体成功 (is_first=True)"
    ok2, _ = create_single_instance_mutex()
    assert ok2 is False, "同名互斥体再次创建判定为非首实例"
    release_single_instance_mutex()
    ok3, _ = create_single_instance_mutex()
    assert ok3, "释放后可再次创建 (is_first=True)"
    release_single_instance_mutex()


# ---------------------------------------------------------------------------
# 6) 对话框：align 字段读写
# ---------------------------------------------------------------------------

def test_dialog_align_field():
    root = tk.Tk()
    root.withdraw()
    try:
        edit_task = {"name": "整点提醒", "action": "启动", "path": "C:/Windows/notepad.exe",
                     "time": "09:30", "repeat": "interval", "every_n": 2, "every_unit": "hours",
                     "align": True, "start_date": "2026-08-01"}
        dlg = TaskEditDialog(root, edit_task)
        assert dlg.align_var.get() is True, "编辑已有任务: align 复选框回显为勾选"
        dlg.align_var.set(False)
        dlg.name_var.set("整点提醒")
        dlg._ok()
        assert dlg.result and dlg.result.get("align") is False, "取消勾选后保存 align=False"
        dlg.destroy()

        dlg2 = TaskEditDialog(root, {"name": "新任务", "action": "启动", "path": "C:/Windows/notepad.exe",
                                     "time": "08:00", "repeat": "once"})
        dlg2.name_var.set("新任务")
        dlg2._ok()
        assert dlg2.result and dlg2.result.get("align") is False, "非 interval 任务 align 恒为 False"
        dlg2.destroy()

        # 天级单位：对齐整点应被禁用并置 False
        dlg3 = TaskEditDialog(root, {"name": "天任务", "action": "启动", "path": "C:/Windows/notepad.exe",
                                     "time": "08:00", "repeat": "interval",
                                     "every_n": 1, "every_unit": "days"})
        dlg3._on_unit_change()
        assert dlg3.align_chk.get_state() == "disabled", "天级单位下『对齐整点』置灰"
        dlg3.destroy()
    finally:
        try:
            root.destroy()
        except Exception:
            pass
