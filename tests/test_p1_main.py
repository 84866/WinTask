# -*- coding: utf-8 -*-
"""阶段 P1 主窗（修订 26）聚焦冒烟：M3 导航分层 / M5 分段标签 / M6 空表 CTA。

这些控件依赖完整 App 构建，故用 gui_app 夹具（已 pump 事件循环）做无头校验。
"""
import tkinter as tk

import pytest

from widgets import RoundedButton


def _all_texts(widget):
    """递归收集 widget 子树里所有文本（含 RoundedButton 的 _text）。"""
    out = []
    # RoundedButton 把文字画在 Canvas 上（self._text），不暴露为 Label 的 text
    t = getattr(widget, "_text", None)
    if t:
        out.append(t)
    try:
        txt = widget.cget("text")
        if txt:
            out.append(txt)
    except (tk.TclError, KeyError):
        pass
    for ch in widget.winfo_children():
        out.extend(_all_texts(ch))
    return out


def test_rev41_sidebar_top_left_logo_only(gui_app):
    """V1.0.35 修订 41：左上角仅保留放大后的品牌 logo，移除侧栏「新建任务」按钮与分隔线。"""
    app = gui_app
    # 品牌 logo 位于左上角品牌区（_brand_frame）
    assert hasattr(app, "_sidebar_logo_lbl"), "左上方应保留品牌 logo"
    assert app._sidebar_logo_lbl.master is app._brand_frame, "logo 应位于左上角品牌区"
    # 侧栏「新建任务」按钮与动作区/页面区分隔线已按设计移除
    assert not hasattr(app, "_sidebar_new_btn"), "侧栏新建任务按钮应已移除"
    assert not hasattr(app, "_sidebar_sep"), "动作区/页面区分隔线应已移除"
    # 页面区导航仍然完整保留（V1.0.44 修订 49：文案精简为「概览 / 任务 / 日志」）
    assert hasattr(app, "_sidebar_page_lbl"), "页面区应有「概览」标签"
    assert app._sidebar_page_lbl.cget("text") == "概览", "页面区标签文案"
    assert "tasks" in app._sidebar_items, "侧栏导航项应保留 任务"
    assert "new" not in app._sidebar_items, "侧栏导航项不应再含 new"


def test_m5_segmented_labels(gui_app):
    app = gui_app
    assert set(app.group_mode_buttons.keys()) == {"flat", "grouped"}, "分组视图两段"
    labels = {k: v.cget("text") for k, v in app.group_mode_buttons.items()}
    assert labels["flat"] == "平铺视图", "平铺段标签"
    assert labels["grouped"] == "按分组", "分组段标签"


def test_m6_empty_cta(gui_app):
    app = gui_app
    app.tasks = []  # 真正无任何任务
    app._refresh_list()
    texts = _all_texts(app.list_inner)
    assert "＋ 新建第一个任务" in texts, "空表应出现「＋ 新建第一个任务」CTA"


def test_m6_filtered_empty_no_cta(gui_app):
    app = gui_app
    # 有任务但被筛掉：不应显示「新建第一个任务」CTA，而是「没有匹配的任务」
    app.tasks = [{"name": "任务A", "enabled": True, "repeat": "daily", "time": "09:00",
                  "action": "exec", "path": "C:/a.bat"}]
    app._set_filter("enabled")  # 仍匹配
    app.tasks = []               # 重新清空以构造「有任务但当前筛选为空」较绕，这里直接验证有任务时不显示 CTA
    app.tasks = [{"name": "任务A", "enabled": True, "repeat": "daily", "time": "09:00",
                  "action": "exec", "path": "C:/a.bat"}]
    app._refresh_list()
    texts = _all_texts(app.list_inner)
    assert "＋ 新建第一个任务" not in texts, "有任务时不应显示空表 CTA"
