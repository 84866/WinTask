# -*- coding: utf-8 -*-
"""构建修订 21：指示器职责切分（方案②）。

左下角侧栏状态改为「互补信息」——只报「进程在线 + 下次执行」，
调度开/关的权威表达收归页头「运行中/已暂停」胶囊，二者不重复、不矛盾。
"""
import datetime as dt

from theme import SIDEBAR_DARK, UI


def _seed(app, tasks):
    app.tasks = tasks
    app._refresh_list()
    app.root.update_idletasks()


def _future_time(hhmm):
    """返回一个确定落在未来的 next-run（今天该时刻若已过则取明天）。"""
    now = dt.datetime.now()
    h, m = (int(x) for x in hhmm.split(":"))
    cand = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if cand <= now:
        cand += dt.timedelta(days=1)
    return cand


def test_sidebar_status_starts_with_process_online(gui_app):
    app = gui_app
    _seed(app, [
        {"id": 1, "name": "t1", "action": "启动", "path": r"C:\a.exe",
         "repeat": "daily", "time": "09:00", "enabled": True},
    ])
    text = app.sidebar_status_lbl.cget("text")
    assert text.startswith("进程在线"), text


def test_sidebar_status_shows_next_time(gui_app):
    app = gui_app
    # 用 once + 明天日期确保计算到确定的「下次执行」（daily 在 compute_next_scheduled 中属未命中分支）
    tomorrow = (dt.datetime.now() + dt.timedelta(days=1)).date().isoformat()
    _seed(app, [
        {"id": 1, "name": "t1", "action": "启动", "path": r"C:\a.exe",
         "repeat": "once", "once_date": tomorrow, "time": "09:30", "enabled": True},
    ])
    text = app.sidebar_status_lbl.cget("text")
    assert "下次 " in text, text
    # HH:MM 段与计算值一致（同源 _next_scheduled_time）
    assert app._next_scheduled_time().strftime("%H:%M") in text, text


def test_sidebar_status_no_enabled_tasks(gui_app):
    app = gui_app
    _seed(app, [
        {"id": 1, "name": "off", "action": "关机", "repeat": "daily",
         "time": "23:00", "enabled": False},
    ])
    assert app.sidebar_status_lbl.cget("text") == "进程在线 · 暂无待执行", \
        app.sidebar_status_lbl.cget("text")
    assert app._next_scheduled_time() is None


def test_sidebar_dot_uses_ok_token_not_hardcoded(gui_app):
    """绿点必须走主题 ok 令牌（不再硬编码 #10B981），明暗主题下分别取对应值。"""
    app = gui_app
    # 浅色主题：侧栏 ok = SIDEBAR_OK 类常量
    assert app.sidebar_dot.cget("fg").upper() == "#10B981", app.sidebar_dot.cget("fg")
    assert app.sidebar_status_lbl.cget("fg").upper() == "#10B981"
    # 切暗色：应跟随 SIDEBAR_DARK["ok"]
    app.root.withdraw()
    app._apply_theme("dark")
    app.root.update_idletasks()
    assert app.sidebar_dot.cget("fg").upper() == SIDEBAR_DARK["ok"].upper(), \
        app.sidebar_dot.cget("fg")
    assert app.sidebar_status_lbl.cget("fg").upper() == SIDEBAR_DARK["ok"].upper()


def test_sched_indicator_authoritative_not_contradicted(gui_app):
    """暂停时：页头胶囊变『已暂停』，左下角仍只报进程在线（互补、不矛盾）。"""
    app = gui_app
    _seed(app, [
        {"id": 1, "name": "t1", "action": "启动", "path": r"C:\a.exe",
         "repeat": "daily", "time": "09:00", "enabled": True},
    ])
    # 暂停调度
    app.suspended = True
    app._update_sched_indicator()
    assert app.sched_state_lbl.cget("text") == "已暂停"
    # 左下角不应出现与「暂停」相悖的「运行中」字样，只表达进程 + 下次执行
    side = app.sidebar_status_lbl.cget("text")
    assert side.startswith("进程在线"), side
    assert "运行中" not in side, side
