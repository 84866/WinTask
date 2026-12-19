# -*- coding: utf-8 -*-
"""V1.0.27 方案A 新增组件回归测试。

背景：V1.0.27 首次构建的 EXE 启动即崩：
    NameError: name 'datetime' is not defined（widgets.py MiniCalendar.__init__）
根因是 widgets.py 缺 datetime 导入；而 py_compile 只做语法检查，查不到未定义名。
本文件直接实例化新组件并走一遍行为路径，防止同类回归。

覆盖：MiniCalendar（构造/跨年导航/打点/选中）、BigClock（时钟+倒计时）、
WeekdayChips（命中高亮）、主窗口（KPI / 月历打点 / 按日筛选）。
"""
import datetime as dt

from theme import UI_DARK
from widgets import BigClock, MiniCalendar, WeekdayChips


# ---------- 组件级：构造不崩（本次回归的核心）----------

def test_mini_calendar_constructs_and_draws(tk_root):
    """回归：曾因 widgets.py 缺 datetime 导入，MiniCalendar.__init__ 直接 NameError。"""
    cal = MiniCalendar(tk_root, on_select=lambda d: None)
    today = dt.date.today()
    assert (cal._year, cal._month) == (today.year, today.month)
    assert len(cal._cells) == 42, "月历应为 6×7 网格"
    assert cal.title_lbl.cget("text") == f"{today.year}年{today.month}月"


def test_big_clock_constructs_and_formats(tk_root):
    clock = BigClock(tk_root)
    now = dt.datetime(2026, 9, 16, 15, 4, 5)
    clock.set_now(now)
    assert "2026年09月16日" in clock.date_lbl.cget("text")
    assert "周三" in clock.date_lbl.cget("text")
    assert clock.time_lbl.cget("text") == "15:04:05"
    clock.set_countdown("距下一个任务 5分钟")
    assert clock.cd_lbl.cget("text") == "距下一个任务 5分钟"


def test_weekday_chips_constructs_and_highlights(tk_root):
    chips = WeekdayChips(tk_root, active_days=[0, 2, 4])
    assert len(chips._chips) == 7, "应为 7 个星期胶囊"
    on = [i for i, c in chips._chips if c.cget("bg") == chips._pal["primary"]]
    off = [i for i, c in chips._chips if c.cget("bg") == chips._pal["muted_bg"]]
    assert on == [0, 2, 4], f"命中星期应为 一/三/五，实际 {on}"
    assert off == [1, 3, 5, 6], f"未命中应为 二/四/六/日，实际 {off}"


# ---------- 组件级：行为正确 ----------

def test_mini_calendar_nav_across_year_boundary(tk_root):
    cal = MiniCalendar(tk_root)
    cal._year, cal._month = 2026, 1
    cal._nav(-1)
    assert (cal._year, cal._month) == (2025, 12), "1 月往回应到上一年 12 月"
    cal._nav(1)
    assert (cal._year, cal._month) == (2026, 1), "12 月往前应回到次年 1 月"
    cal._year, cal._month = 2026, 12
    cal._nav(1)
    assert (cal._year, cal._month) == (2027, 1)


def test_mini_calendar_due_dots(tk_root):
    cal = MiniCalendar(tk_root)
    cal.set_tasks([], due_days={3, 15})
    dots = sum(1 for *_a, dot in cal._cells if dot.find_all())
    assert dots == 2, f"应有 2 个任务日圆点，实际 {dots}"
    cal.set_selected(dt.date(cal._year, cal._month, 15))
    assert cal._selected is not None


def test_weekday_chips_set_days(tk_root):
    chips = WeekdayChips(tk_root, active_days=[1])
    chips.set_days([6])
    on = [i for i, c in chips._chips if c.cget("bg") == chips._pal["primary"]]
    assert on == [6], f"set_days 后应仅周日高亮，实际 {on}"


# ---------- 主窗口级：KPI / 月历打点 / 按日筛选 ----------

def _weekly(tid, name, days):
    return {"id": tid, "name": name, "action": "启动", "path": r"C:\t\a.exe", "args": "",
            "repeat": "weekly", "days": days, "time": "09:30", "enabled": True}


def test_kpi_and_calendar_dots(gui_app):
    app = gui_app
    app.tasks = [_weekly(11, "周一三五", [0, 2, 4]), _weekly(12, "周末", [5, 6])]
    app._refresh_list()
    app.root.update_idletasks()
    assert app._kpi["total"]["val"].cget("text") == "2"
    assert app._kpi["enabled"]["val"].cget("text") == "2"
    assert app.big_clock.time_lbl.cget("text"), "大时钟应已被刷新"
    assert app._compute_due_days(2026, 9), "2026-09 应有命中日（月历打点非空）"
    assert app.mini_cal._due_days, "refresh 后月历应拿到打点数据"


def test_calendar_day_filter(gui_app):
    app = gui_app
    app.tasks = [_weekly(11, "周一三五", [0, 2, 4]), _weekly(12, "周末", [5, 6])]
    app._refresh_list()
    app.root.update_idletasks()
    # 2026-09-16 是周三 → 仅「周一三五」命中
    app._set_calendar_selected(dt.date(2026, 9, 16))
    assert app.calendar_selected == dt.date(2026, 9, 16)
    names = [t["name"] for t in app._get_filtered_tasks()]
    assert names == ["周一三五"], f"周三应仅命中周一三五，实际 {names}"
    assert "9月16日" in app.cal_reset_btn.cget("text")
    app._clear_calendar_selected()
    assert app.calendar_selected is None
    assert len(app._get_filtered_tasks()) == 2, "清除日期筛选后应恢复全部任务"
    assert app.cal_reset_btn.cget("text") == ""


def test_countdown_and_kpi_tick(gui_app):
    app = gui_app
    app.tasks = [_weekly(11, "周一三五", [0, 2, 4])]
    app._refresh_list()
    txt = app._next_task_countdown(dt.datetime.now())
    assert "暂无" not in txt, f"有启用任务时倒计时不应为『暂无』，实际 {txt}"
    app._tick_next_column()  # 30s 定时回调（含 KPI 刷新）
    app.root.update_idletasks()
    assert app._kpi["total"]["val"].cget("text") == "1"


def test_theme_toggle_recolors_new_widgets(gui_app):
    app = gui_app
    app.tasks = [_weekly(11, "周一三五", [0, 2, 4])]
    app._refresh_list()
    app._toggle_theme()
    app.root.update_idletasks()
    assert app.theme_mode == "dark"
    assert app.mini_cal._pal["surface"] == UI_DARK["surface"], "月历应换成暗色调色板"
    app._toggle_theme()
    app.root.update_idletasks()
    assert app.theme_mode == "light"
