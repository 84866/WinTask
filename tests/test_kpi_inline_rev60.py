# -*- coding: utf-8 -*-
"""V1.0.55 构建修订 60：KPI 卡标签与数值同排。

用户拍板：方案 A（卡内单行）、数值 18pt、标签在左数字在右。
注意：这些测试用 gui_app 夹具在进程内建 Tk 窗口，不启动任何外部 EXE。
"""
import inspect

import theme
import task_scheduler as ts


# ---------------------------------------------------------------- 常量与源码守卫

def test_kpi_inline_font_token():
    assert theme.FS_KPI_INLINE == 18
    assert theme.FS_METRIC == 24, "原 KPI 令牌不能改——别的对话框与测试依赖它"


def test_build_uses_inline_font_and_same_row():
    src = inspect.getsource(ts.SchedulerApp._build_kpi_row)
    assert "FS_KPI_INLINE" in src
    assert 'row.pack(fill="x"' in src
    assert 'tl.pack(side="left")' in src
    assert 'val.pack(side="right")' in src
    assert 'self._theme_main_widgets.append((row, "surface"))' in src


# ---------------------------------------------------------------- 真实 Tk 行为

def test_title_and_value_share_parent(gui_app):
    """标签与数值必须是同一父容器（同排）的关键证据。"""
    for key in ("total", "enabled", "today", "fail7"):
        info = gui_app._kpi[key]
        assert info["title"].winfo_parent() == info["val"].winfo_parent(), key


def test_value_font_is_18pt(gui_app):
    for key in ("total", "enabled", "today", "fail7"):
        font = gui_app._kpi[key]["val"].cget("font")
        assert "18" in str(font), f"{key}: {font}"


def test_label_left_of_value(gui_app):
    """标签应在数值左侧（断言 X 坐标）。"""
    gui_app.root.update_idletasks()
    for key in ("total", "enabled", "today", "fail7"):
        info = gui_app._kpi[key]
        lx = info["title"].winfo_x()
        vx = info["val"].winfo_x()
        assert lx < vx, f"{key}: 标签 lx={lx} 应在数值 vx={vx} 左侧"


def test_kpi_values_still_update(gui_app):
    """同排后 _update_kpi 的数字刷新路径不能坏。"""
    gui_app.tasks = [
        {"id": 1, "name": "A", "action": "启动", "time": "10:00",
         "repeat": "once", "enabled": True, "skip_dates": []},
        {"id": 2, "name": "B", "action": "启动", "time": "11:00",
         "repeat": "once", "enabled": False, "skip_dates": []},
    ]
    gui_app._history = []
    gui_app._update_kpi()
    assert gui_app._kpi["total"]["val"].cget("text") == "2"
    assert gui_app._kpi["enabled"]["val"].cget("text") == "1"


def test_theme_switch_no_residue(gui_app):
    """明暗切换后中间 Frame 与标签、数值都不得出现残色。"""
    gui_app._apply_theme("dark")
    gui_app.root.update_idletasks()
    bg_dark = gui_app._kpi["total"]["val"].cget("bg")
    gui_app._apply_theme("light")
    gui_app.root.update_idletasks()
    bg_light = gui_app._kpi["total"]["val"].cget("bg")
    assert bg_dark != bg_light
