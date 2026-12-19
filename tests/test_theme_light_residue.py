# -*- coding: utf-8 -*-
"""V1.0.27 修订 3：主题一致性守护测试。

背景：用户反馈深色主题下显示异常——标题区出现白块、文字与底色同色导致不可见、
任务列表整片发白、月历面板白底配深色日期格成为"花格"、卡片描边保持浅灰。
根因是 `_apply_theme` 的重着色清单漏登记了若干控件（以及 MiniCalendar 只换了
调色板字典、没有回写自身容器底色）。

本文件按三类残留做全量审计，任一类非空即失败：
  1. 背景残留：深色下背景仍是浅色调色板颜色（白块 / 发白区域）
  2. 描边残留：highlightthickness>0 且 highlightbackground 仍是浅色描边（白边）
  3. 前景残留：深色下前景仍是浅色主题的深灰字（深底深字，几乎不可读）
并单独守护「月历筛选胶囊在未选中日期时不占位」。
"""
import datetime as dt

from theme import UI

# 1) 浅色主题专属背景色
LIGHT_ONLY_BG = {
    UI["bg"].upper(),           # #F4F5F7 浅色窗口底
    UI["surface"].upper(),      # #FFFFFF 浅色卡片底
    UI["border"].upper(),       # #E5E7EB 浅色描边
    UI["muted_bg"].upper(),     # #E5E7EB 浅色灰底
    UI["row_hover"].upper(),    # #F0F7FF
    UI["row_selected"].upper(), # #E3F0FF
    UI["soft"].upper(),         # #EFF6FF
    UI["ok_bg"].upper(),        # #DCFCE7
    UI["danger_bg"].upper(),    # #FEE2E2
}

# 2) 浅色描边（用于 highlightbackground）
LIGHT_ONLY_BORDER = {UI["border"].upper(), UI["surface"].upper(), UI["bg"].upper()}

# 3) 浅色主题的文字色（深灰字，暗色底下不可读）
LIGHT_ONLY_FG = {UI["text"].upper(), UI["text_sub"].upper(), UI["muted"].upper()}


def _walk(widget):
    """深度优先遍历控件树。"""
    yield widget
    for child in widget.winfo_children():
        yield from _walk(child)


def _opt(widget, key):
    try:
        return str(widget.cget(key)).upper()
    except Exception:
        return None


def _label_of(widget):
    for key in ("text", "textvariable"):
        v = _opt(widget, key)
        if v:
            return str(v)[:22]
    return ""


def _seed_tasks(app):
    """播种任务，让任务行 / 月历打点 / 统计徽章都真实存在。"""
    app.tasks = [
        {"id": 11, "name": "周一三五", "action": "启动", "path": r"C:\t\a.exe",
         "args": "", "repeat": "weekly", "days": [0, 2, 4], "time": "09:30",
         "enabled": True},
        {"id": 12, "name": "每日提醒", "action": "显示提醒", "args": "休息一下",
         "repeat": "daily", "time": "12:00", "enabled": True},
        {"id": 13, "name": "已停用任务", "action": "关机", "repeat": "daily",
         "time": "23:00", "enabled": False},
    ]
    app._refresh_list()
    app.root.update_idletasks()


def _darken(app, seed=True):
    app.root.withdraw()
    if seed:
        _seed_tasks(app)
    app._apply_theme("dark")
    app.root.update_idletasks()


# ---------- 1. 背景残留 ----------

def test_dark_theme_has_no_light_background_residue(gui_app):
    app = gui_app
    _darken(app)
    bad = []
    for w in _walk(app.root):
        bg = _opt(w, "bg")
        if bg in LIGHT_ONLY_BG:
            bad.append(f"  {w.winfo_class():10s} bg={bg} text={_label_of(w)!r} path={w}")
    assert not bad, f"深色主题下 {len(bad)} 个控件背景残留浅色：\n" + "\n".join(bad)


# ---------- 2. 描边残留 ----------

def test_dark_theme_has_no_light_border_residue(gui_app):
    app = gui_app
    _darken(app)
    bad = []
    for w in _walk(app.root):
        try:
            if int(str(w.cget("highlightthickness"))) <= 0:
                continue
        except Exception:
            continue
        hb = _opt(w, "highlightbackground")
        if hb in LIGHT_ONLY_BORDER:
            bad.append(f"  {w.winfo_class():10s} highlightbackground={hb} text={_label_of(w)!r} path={w}")
    assert not bad, f"深色主题下 {len(bad)} 个控件描边残留浅色：\n" + "\n".join(bad)


# ---------- 3. 前景残留 ----------

def test_dark_theme_has_no_light_foreground_residue(gui_app):
    app = gui_app
    _darken(app)
    bad = []
    for w in _walk(app.root):
        fg = _opt(w, "fg")
        if fg in LIGHT_ONLY_FG:
            bad.append(f"  {w.winfo_class():10s} fg={fg} text={_label_of(w)!r} path={w}")
    assert not bad, f"深色主题下 {len(bad)} 个控件文字仍是浅色主题深灰：\n" + "\n".join(bad)


# ---------- 4. 月历筛选胶囊不占位 ----------

def test_calendar_filter_chip_takes_no_space_when_unset(gui_app):
    """未选中日期时该胶囊必须 pack_forget，否则会显示成一个空灰色小方块。"""
    app = gui_app
    app.root.withdraw()
    app.calendar_selected = None
    app._update_cal_reset_btn()
    app.root.update_idletasks()
    assert app.cal_reset_btn.cget("text") == ""
    assert app.cal_reset_btn.winfo_manager() == "", \
        "未选中日期时筛选胶囊不应占位（应为未布局状态）"
    assert app.cal_reset_btn.winfo_ismapped() == 0, "未选中日期时筛选胶囊不应可见"

    app._set_calendar_selected(dt.date(2026, 9, 17))
    app.root.update_idletasks()
    assert "9月17日" in app.cal_reset_btn.cget("text")
    assert app.cal_reset_btn.winfo_manager() == "pack", "选中日期后胶囊应重新布局"

    app._clear_calendar_selected()
    app.root.update_idletasks()
    assert app.cal_reset_btn.winfo_manager() == ""
