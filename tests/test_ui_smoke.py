# -*- coding: utf-8 -*-
"""V1.0.14 界面改造运行时冒烟测试（P1-1 迁移至 pytest 套件）。

验证：
1. 纯函数 _fmt_relative / _ellipsis 输出正确；
2. 实际创建 Tk 应用、注入任务、构建卡片列表不抛异常；
3. 选中 / 悬停 / 筛选 / 搜索 / 切换启用 等交互路径可执行；
4. 下次执行定时刷新回调不报错。
"""
from datetime import datetime, timedelta

import task_scheduler as ts
from tests.conftest import _teardown_app


def test_pure_helpers():
    now = datetime(2026, 7, 26, 12, 0, 0)
    App = ts.SchedulerApp
    assert App._fmt_relative(None, now) == ""
    assert App._fmt_relative(now + timedelta(days=2, hours=1), now) == "2天后"
    assert App._fmt_relative(now + timedelta(hours=3), now) == "3小时后"
    assert App._fmt_relative(now + timedelta(minutes=5), now) == "5分钟后"
    assert App._fmt_relative(now + timedelta(seconds=10), now) == "即将执行"
    assert App._fmt_relative(now - timedelta(hours=1), now) == ""
    assert App._ellipsis("abc", 10) == "abc"
    assert App._ellipsis("abcdefghij", 5) == "abcd…"
    assert App._ellipsis(None, 5) == ""


def test_gui_build(gui_app):
    """真正实例化应用，走一遍界面构建与交互路径。"""
    app = gui_app
    # 注入若干任务（覆盖不同动作/周期/启用态）
    app.tasks = [
        {"id": 1, "name": "每日备份", "action": "启动", "path": r"C:\\tools\\backup.exe",
         "args": "", "hidden": False, "warning": True, "warn_lead": 60,
         "time": "08:00", "repeat": "weekly", "days": [0, 1, 2, 3, 4],
         "enabled": True, "skip_dates": []},
        {"id": 2, "name": "整点提醒", "action": "显示提醒", "path": "",
         "args": "喝水啦", "time": "09:30", "repeat": "interval", "every_n": 2,
         "every_unit": "hours", "enabled": True, "skip_dates": []},
        {"id": 3, "name": "周末关机", "action": "关机", "path": "",
         "args": "", "time": "23:00", "repeat": "interval", "every_n": 1,
         "every_unit": "weeks", "enabled": False, "skip_dates": []},
    ]

    app._refresh_list()
    app.root.update_idletasks()
    assert len(app._row_frames) == 3, f"应渲染 3 行，实际 {len(app._row_frames)}"

    # 选中与悬停
    app._select_row(2)
    app._row_hover(1, True)
    app._row_hover(1, False)
    assert app.selected_id == 2

    # 筛选：仅已启用 => 2 条
    app._set_filter("enabled")
    app.root.update_idletasks()
    assert len(app._row_frames) == 2, f"已启用筛选应 2 条，实际 {len(app._row_frames)}"

    # 筛选：仅已禁用 => 1 条
    app._set_filter("disabled")
    app.root.update_idletasks()
    assert len(app._row_frames) == 1, f"已禁用筛选应 1 条，实际 {len(app._row_frames)}"

    # 搜索：匹配"备份" => 1 条（先回到全部）
    app._set_filter("all")
    app.search_entry._ph_on = False
    app.search_entry.delete(0, "end")
    app.search_entry.insert(0, "备份")
    app._refresh_list()
    app.root.update_idletasks()
    assert len(app._row_frames) == 1, f"搜索'备份'应 1 条，实际 {len(app._row_frames)}"

    # 切换启用状态
    app.search_entry.delete(0, "end")
    app.search_entry._ph_on = True
    app._set_filter("all")
    before = app.tasks[0]["enabled"]
    app._toggle_enabled_by_id(1)
    assert app.tasks[0]["enabled"] != before

    # 下次执行定时刷新回调（只跑一次逻辑，不真的 after 30s）
    now = datetime.now()
    for tid, info in app._row_frames.items():
        task = next((t for t in app.tasks if t.get("id") == tid), None)
        nxt = ts.compute_next_scheduled(task, now) if task.get("enabled", True) else None
        info["next_main"].config(text=app._fmt_next(nxt, now))
        info["next_sub"].config(text=app._fmt_relative(nxt, now))

    # 暂停/恢复指示
    app._toggle_suspend()
    s1 = "已暂停" in app.sched_state_lbl.cget("text")
    app._toggle_suspend()
    s2 = "运行中" in app.sched_state_lbl.cget("text")
    assert s1 and s2
