# -*- coding: utf-8 -*-
"""阶段 P2（修订 27）聚焦冒烟：D6 自定义步进器 RoundedStepper / M4 KPI 5→4。

D6：原生 ttk.Spinbox → widgets.RoundedStepper（圆角 [−] 值 [＋]，接口兼容 get/set/
configure(state)）；覆盖「提前 N 秒」「每 N 单位」「日志保留天数」三处。
M4：KPI 由 5 卡精简为 4 卡，「分组数」迁到工具栏「分组 N」。
"""
import tkinter as tk
from tkinter import ttk

import task_scheduler as ts
import widgets


def _find_widgets(widget, cls):
    out = []
    if isinstance(widget, cls):
        out.append(widget)
    for ch in widget.winfo_children():
        out.extend(_find_widgets(ch, cls))
    return out


def test_rounded_stepper_basic_nudge_and_clamp(tk_root):
    root = tk_root
    var = tk.IntVar(value=5)
    st = widgets.RoundedStepper(root, variable=var, min_=0, max_=10, step=2)
    assert st.get() == 5
    st._nudge(1)          # +2 → 7
    assert var.get() == 7
    st._nudge(-1)         # -2 → 5
    assert var.get() == 5
    st.set(999)           # 夹到 max
    assert var.get() == 10
    st.set(-5)            # 夹到 min
    assert var.get() == 0


def test_rounded_stepper_disable_state(tk_root):
    root = tk_root
    var = tk.IntVar(value=1)
    st = widgets.RoundedStepper(root, variable=var, min_=0, max_=100, step=1)
    st.configure(state="disabled")
    st._nudge(1)          # 禁用态不生效
    assert var.get() == 1
    st.configure(state="normal")
    st._nudge(1)
    assert var.get() == 2


def test_edit_dialog_uses_rounded_stepper(gui_app):
    dlg = ts.TaskEditDialog(gui_app.root, palette=gui_app._ui_palette(), groups=[])
    try:
        assert isinstance(dlg.warn_lead_spin, widgets.RoundedStepper), \
            "「提前 N 秒」应为 RoundedStepper"
        # 全部原生 Spinbox 已替换
        assert not _find_widgets(dlg, ttk.Spinbox), "弹窗内不应再有原生 ttk.Spinbox"
        # 开关禁用态转发到步进器
        dlg.warning_var.set(False)
        dlg._toggle_warn_lead()
        assert dlg.warn_lead_spin._disabled is True, "关闭提醒后步进器应禁用"
        dlg.warning_var.set(True)
        dlg._toggle_warn_lead()
        assert dlg.warn_lead_spin._disabled is False, "开启提醒后步进器应可用"
    finally:
        try:
            dlg.destroy()
        except Exception:
            pass


def test_m4_kpi_four_cards_and_toolbar_group_count(gui_app):
    app = gui_app
    app.settings["groups"] = ["备份", "维护"]
    app._update_kpi()
    assert "groups" not in app._kpi, "KPI 不再含分组数"
    assert len(app._kpi) == 4, "KPI 应为 4 卡（total/enabled/today/fail7）"
    assert app.group_count_lbl.cget("text") == "分组 2", "分组数应在工具栏显示"
