# -*- coding: utf-8 -*-
"""V1.0.19 功能测试（P1-1 迁移为 pytest）：运行历史统计（记录/裁剪/持久化/统计/清空）
+ 批量操作（多选/批量启停/删除）+ 运行历史对话框 + 卡片统计渲染。

源文件：test_v1_0_19_history_batch.py
配置与历史文件通过 gui_app / isolated_config fixture 重定向到临时目录，不污染真实 config/。
"""
import json

import pytest

import task_scheduler as ts
from task_scheduler import (SchedulerApp, TaskExecutor, HistoryDialog,
                            HISTORY_PER_TASK, HISTORY_MAX)


def _safe_join(ex):
    """TaskExecutor 构造后若未 start() 直接调用 _fire，线程并未启动；
    仅在 alive 时 join，避免 RuntimeError（join 未启动线程会抛异常）。"""
    try:
        if ex is not None and ex.is_alive():
            ex.join(timeout=2)
    except Exception:
        pass


def test_history_and_batch(gui_app):
    app = gui_app

    # 注入 3 个测试任务
    t1 = {"id": 1, "name": "任务A", "action": "启动", "path": "C:/Windows/notepad.exe",
          "time": "08:00", "repeat": "once", "enabled": True, "skip_dates": []}
    t2 = {"id": 2, "name": "任务B", "action": "启动", "path": "C:/Windows/notepad.exe",
          "time": "09:00", "repeat": "once", "enabled": True, "skip_dates": []}
    t3 = {"id": 3, "name": "任务C", "action": "显示提醒", "args": "喝水",
          "time": "10:00", "repeat": "once", "enabled": False, "skip_dates": []}
    app.tasks = [t1, t2, t3]

    # ------------------------------------------------------------------
    # [1] 运行历史：追加 / 持久化 / 统计 / 排序
    app._append_history(1, "success", "", "schedule")
    app._append_history(1, "success", "", "manual")
    app._append_history(1, "fail", "文件不存在", "schedule")
    app._append_history(2, "skip", "用户选择不补跑", "catchup")
    assert app._history_stats(1) == (2, 1, 0), f"任务A 统计: 成功2 失败1 跳过0 (got {app._history_stats(1)})"
    assert app._history_stats(2) == (0, 0, 1), f"任务B 统计: 跳过1 (got {app._history_stats(2)})"
    assert app._history_stats(3) == (0, 0, 0), "任务C 无历史: 全 0"
    recs = app._history_for(1)
    assert len(recs) == 3, "任务A 历史条数 = 3"
    assert recs[0]["result"] == "fail" and "文件不存在" in recs[0]["detail"], "最新在前，且携带失败详情"
    assert recs[0]["source"] == "schedule", "来源标记正确"
    app._flush_history()  # P0-3：历史改为缓冲写盘，读取文件前先刷盘
    with open(ts.HISTORY_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert len(data["records"]) == 4, f"历史已持久化到 history.json (4 条, got {len(data['records'])})"

    # 裁剪：单任务超过 HISTORY_PER_TASK 只保留最近 N 条
    for _ in range(HISTORY_PER_TASK + 10):
        app._append_history(3, "success", "", "schedule")
    assert len(app._history_for(3)) == HISTORY_PER_TASK, f"任务C 裁剪后保留 {HISTORY_PER_TASK} 条"

    # 全局裁剪
    for _ in range(4000):
        app._append_history(2, "success", "", "schedule")
    assert len(app._history) <= HISTORY_MAX, f"全局裁剪 <= {HISTORY_MAX} (got {len(app._history)})"

    # 清空
    app._clear_history(1)
    assert app._history_for(1) == [], "清空任务A 历史"
    assert app._history_stats(1) == (0, 0, 0), "清空后统计归零"

    # 重新加载（模拟重启）：写回一条并重载
    app._append_history(2, "success", "", "schedule")
    before = len(app._history)
    app._flush_history()  # P0-3：重载前先把内存历史落盘，确保文件与内存一致
    app._load_history()
    assert len(app._history) == before, "从文件重新加载历史条数一致"

    # ------------------------------------------------------------------
    # [2] 调度线程记录点：on_history 回调
    fired_h = []
    ex = TaskExecutor(get_tasks_callback=lambda: [], on_history=lambda t, r, d, s: fired_h.append((t.get("name"), r, s)))
    task = {"name": "坏任务", "action": "启动", "path": "Z:/no/such.exe",
            "args": "", "hidden": False, "notify_email": False}
    try:
        ex._fire(task, "启动", task["path"], "interval")
    except Exception:
        pass
    assert any(r == "fail" and s == "schedule" for _, r, s in fired_h), "调度失败记录 fail/schedule"
    ex2 = TaskExecutor(get_tasks_callback=lambda: [], on_history=None)
    ex2._fire({"name": "提醒", "action": "显示提醒"}, "显示提醒", "", "once")
    assert True, "on_history=None 向后兼容"
    ex2._fire({"name": "好任务", "action": "显示提醒"}, "显示提醒", "", "once")
    assert True, "提醒动作执行无异常"

    # ------------------------------------------------------------------
    # [3] 批量操作：多选 / 批量启停 / 批量删除
    app._refresh_list()
    app._select_row(1)
    assert app.selected_ids == {1} and app.selected_id == 1, "单击单选"
    app._select_row(2, state=0x0004)  # Ctrl 点击
    assert app.selected_ids == {1, 2}, f"Ctrl 点击追加选中 (got {app.selected_ids})"
    app._select_row(2, state=0x0004)  # Ctrl 再次点击取消
    assert app.selected_ids == {1}, f"Ctrl 再次点击取消选中 (got {app.selected_ids})"
    app._select_row(3, state=0x0001)  # Shift 范围：从 1 到 3
    assert app.selected_ids == {1, 2, 3}, f"Shift 范围选中 1..3 (got {app.selected_ids})"
    assert app.selected_id == 3, "Shift 后主选中为点击行"

    # 批量禁用
    app._batch_set_enabled(False)
    assert app.tasks[0]["enabled"] is False and app.tasks[1]["enabled"] is False \
        and app.tasks[2]["enabled"] is False, "批量禁用 3 个任务"
    # 批量启用
    app._select_row(2)
    app._batch_set_enabled(True)
    assert app.tasks[1]["enabled"] is True, "单选后批量启用仅作用选中任务"
    assert app.tasks[0]["enabled"] is False, "未选中任务保持禁用"

    # 批量删除（确认弹窗打桩）
    app._select_row(1)
    app._select_row(2, state=0x0004)
    app._refresh_list()
    orig_ask = ts.messagebox.askyesno
    ts.messagebox.askyesno = lambda *a, **k: True
    try:
        app._batch_delete()
    finally:
        ts.messagebox.askyesno = orig_ask
    assert len(app.tasks) == 1 and app.tasks[0]["id"] == 3, f"批量删除后仅剩任务C (got {[t['id'] for t in app.tasks]})"
    assert app.selected_id is None and app.selected_ids == set(), "删除后清空选中"

    # ------------------------------------------------------------------
    # [4] 运行历史对话框
    root = app.root
    task3 = app.tasks[0]
    recs = [{"tid": 3, "ts": "2026-08-22 10:00:00", "result": "success", "detail": "", "source": "schedule"},
            {"tid": 3, "ts": "2026-08-22 09:00:00", "result": "fail", "detail": "boom", "source": "manual"}]
    dlg = HistoryDialog(root, task3, recs)
    try:
        assert "运行历史 - 任务C" in dlg.title(), "对话框标题含任务名"
        assert len(dlg.tree.get_children()) == 2, "对话框显示 2 条记录"
        assert len(dlg.records) == 2, "records 数量正确"
    finally:
        dlg.destroy()
    root.update_idletasks()

    # ------------------------------------------------------------------
    # [5] 行内描述统计渲染（V1.0.21：统计并入描述 成功N 失败M）
    # 构建修订 7：「任务」列拆为「动作图标方块 + 文字块」，文字块是第 2 个子 Frame
    app.tasks = [t1, t2, t3]
    app._history = [{"tid": 1, "ts": "2026-08-22 08:00:00", "result": "success", "detail": "", "source": "schedule"}]
    app._refresh_list()

    def _desc_lbl(tid):
        """取某行「任务」列文字块中的描述标签（该块第 1 个子控件是任务名）。"""
        info = app._row_frames.get(tid)
        assert info is not None, f"任务 {tid} 行已渲染"
        col = info["frame"].grid_slaves(column=0, row=0)[0]
        blocks = [c for c in col.winfo_children() if c.winfo_class() == "Frame"]
        assert len(blocks) >= 2, f"任务列应含图标方块与文字块 (got {len(blocks)})"
        return blocks[1].winfo_children()[1]

    sub_text = _desc_lbl(1).cget("text")
    assert "成功 1" in sub_text, f"描述含成功统计 (got {sub_text!r})"
    assert "失败 0" in sub_text, f"描述含失败统计 (got {sub_text!r})"
    sub3 = _desc_lbl(3).cget("text")
    assert "成功" not in sub3 and "失败" not in sub3, f"无历史任务描述无统计 (got {sub3!r})"

    _safe_join(ex)
    _safe_join(ex2)
