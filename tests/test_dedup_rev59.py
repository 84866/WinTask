# -*- coding: utf-8 -*-
"""V1.0.54 构建修订 59：主界面重复信息精简（方案2 中度收敛）。

确认的口径：
  - 侧栏大时钟删除（与页头大时钟同一 now，完全冗余）
  - 副标题改「当前筛选：X · 共N条」（统计让位给 KPI）
  - 任务行「下次执行」只留相对时间，删重复日期
  - 底栏 count_lbl 文本置空（统计第三份重复）
  - 侧栏状态行保留「进程在线 · 下次 HH:MM」（语义=进程存活，不与页头调度状态重复）

注意：这些测试用 gui_app 夹具在进程内建 Tk 窗口，不启动任何外部 EXE。
"""
import inspect

import task_scheduler as ts


# ---------------------------------------------------------------- 源码守卫

def test_no_sidebar_big_clock():
    """侧栏大时钟控件必须彻底移除（创建/刷新/主题登记三处无残留）。"""
    src = inspect.getsource(ts.SchedulerApp)
    assert "sidebar_clock_lbl" not in src


def test_subtitle_no_longer_shows_next_time():
    """副标题刷新函数实际输出的文本不得再含「下次执行」（页头倒计时是主位）。"""
    src = inspect.getsource(ts.SchedulerApp._update_header_subtitle)
    # 只取真正的 config(text=...) 调用行，忽略 docstring 里的说明文字
    call_lines = [ln for ln in src.splitlines() if "stats.config" in ln or "time_lbl" in ln]
    rendered = "\n".join(call_lines)
    assert "当前筛选" in rendered
    assert "下次执行" not in rendered
    assert "共 {total} 个任务" not in rendered


def test_next_labels_keep_only_relative():
    """任务行下次执行只留相对时间，日期主标签置空。"""
    src = inspect.getsource(ts.SchedulerApp._set_next_labels)
    assert 'main.config(text="")' in src
    assert "next_sub" in src and "_fmt_relative" in src
    assert "_fmt_next(" not in src, "不应再调用日期格式化"


def test_footer_count_blanked():
    src = inspect.getsource(ts.SchedulerApp._refresh_list)
    assert 'self.count_lbl.config(text="")' in src
    assert "共 {total} 个任务" not in src


# ---------------------------------------------------------------- 真实 Tk 行为

def test_subtitle_text_is_filter_hint(gui_app):
    gui_app._refresh_list()
    lbl = gui_app._sub_stats
    txt = lbl.cget("text")
    assert "当前筛选" in txt, txt
    assert "共" in txt and "条" in txt, txt
    assert "已启用" not in txt or "筛选" in txt  # 不应是旧的「N个已启用」统计式


def test_subtitle_follows_filter_switch(gui_app):
    gui_app.tasks = [
        {"id": 1, "name": "A", "action": "显示提醒", "args": "x",
         "time": "10:00", "repeat": "once", "enabled": True, "skip_dates": []},
        {"id": 2, "name": "B", "action": "显示提醒", "args": "y",
         "time": "11:00", "repeat": "once", "enabled": False, "skip_dates": []},
    ]
    gui_app.filter_mode = "disabled"
    gui_app._refresh_list()
    txt = gui_app._sub_stats.cget("text")
    assert "已禁用" in txt and "共 1 条" in txt, txt


def test_row_next_has_no_date(gui_app):
    """任务行的下次执行描述不应含 MM-DD 日期。"""
    import re
    gui_app.tasks = [
        {"id": 9, "name": "BK80", "action": "启动", "path": "x.exe",
         "time": "16:00", "repeat": "once", "start_date": "2026-12-16",
         "enabled": True, "skip_dates": []},
    ]
    gui_app.filter_mode = "all"
    gui_app._refresh_list()
    info = gui_app._row_frames.get(9)
    assert info is not None
    main_txt = info["next_main"].cget("text")
    sub_txt = info["next_sub"].cget("text")
    assert main_txt == "", main_txt
    assert not re.search(r"\d{2}-\d{2}", sub_txt), sub_txt


def test_footer_count_is_blank(gui_app):
    gui_app._refresh_list()
    assert gui_app.count_lbl.cget("text") == ""


def test_theme_switch_no_error(gui_app):
    """明暗切换不应因删除控件而抛异常。"""
    gui_app._apply_theme("dark")
    gui_app.root.update_idletasks()
    gui_app._apply_theme("light")
    gui_app.root.update_idletasks()
    assert "当前筛选" in gui_app._sub_stats.cget("text")
