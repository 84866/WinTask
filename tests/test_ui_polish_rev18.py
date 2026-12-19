# -*- coding: utf-8 -*-
"""界面美化 P0 回归（构建修订 18）。

背景：用户反馈「界面有点糙」。量化诊断（详见 `WinTask_UI美化_设计稿.html`）发现
两个可测的根因：

1. **字号层级断裂**：全项目 `UI_FONT, N` 分布为
   `7×1、8×36、9×43、10×27、11×2、14×1、15×6、16×1、20×2`
   ——79 处压在 8–9px，而 12/13px 完全缺失，层级只剩「极小」与「极大」两端。
2. **圆角/描边两套语言并存**（直角描边 15 处 vs 圆角控件 42 处）—— 该项列为 P1。

本文件锁死 P0 的六类改动，防止回退：
  ① 字号全部走 `theme.py` 的 FS_* 令牌，且**不再出现 <10px 或数字字面量**；
  ② 下拉文字左对齐（`tk.Label` 默认 anchor="center" 会把全宽下拉的文字居中）；
  ③ 侧栏 logo 84、品牌副标题文案、菜单项行高；
  ④ 同行控件等高（搜索框 vs 分段筛选）；
  ⑤ 时间行「仅一次」定宽、不再满宽；
  ⑥ 底栏 56px + 「导入 / 导出」为唯一主按钮，且**主题切换后仍保持主色**。
"""
import re
from pathlib import Path

import theme
from task_scheduler import TaskEditDialog, UI
from widgets import Dropdown

SRC_FILES = ["task_scheduler.py", "widgets.py"]
ROOT = Path(__file__).resolve().parents[1]


def _src(name):
    return (ROOT / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# ① 字号令牌
# ---------------------------------------------------------------------------

def test_font_tokens_are_the_documented_scale():
    assert (theme.FS_TITLE, theme.FS_SECTION, theme.FS_BODY, theme.FS_HINT) == (17, 13, 11, 10)
    assert theme.FS_METRIC == 24
    assert theme.FS_BRAND == 15


def test_no_numeric_font_literals_left():
    """字号必须全部走令牌——没有 `UI_FONT, 11` 这类字面量，也没有 `font_size=11`。"""
    for f in SRC_FILES:
        src = _src(f)
        assert not re.search(r"UI_FONT,\s*\d", src), f"{f} 仍有 UI_FONT 数字字面量"
        assert not re.search(r"font_size=\d", src), f"{f} 仍有 font_size 数字字面量"


def test_no_font_below_10px():
    """不允许 <10px 的字号档位（125% 缩放下已接近不可读）。

    令牌化之后这条是兜底：单独 grep 源码里出现的数字，确认没有小字号复活。
    """
    nums = []
    for f in SRC_FILES:
        nums += [int(x) for x in re.findall(r"UI_FONT,\s*(\d+)", _src(f))]
    assert [n for n in nums if n < 10] == []


def test_theme_tokens_all_readable_size():
    for name in ("FS_TITLE", "FS_SECTION", "FS_BODY", "FS_HINT", "FS_METRIC", "FS_BRAND"):
        assert getattr(theme, name) >= 10, f"{name} 低于可读下限"


# ---------------------------------------------------------------------------
# ② 下拉文字左对齐
# ---------------------------------------------------------------------------

def test_dropdown_label_is_left_aligned(tk_root):
    dd = Dropdown(tk_root, options=["仅一次", "每 N 单位", "按星期重复"],
                  value="仅一次", palette=dict(UI))
    assert dd._label.cget("anchor") == "w", \
        "tk.Label 默认 anchor=center，全宽下拉会出现「图标在左、文字居中」的错位"


# ---------------------------------------------------------------------------
# ③ 侧栏
# ---------------------------------------------------------------------------

def test_sidebar_brand_and_upcoming_list(gui_app):
    """V1.0.35 修订 41：左上角品牌字样「Scheduler / Windows 定时任务」已移除，仅保留放大 logo。"""
    assert not hasattr(gui_app, "brand_sub_lbl"), \
        "V1.0.35：左上角品牌副标题字样已移除，仅保留放大 logo"
    assert not hasattr(gui_app, "brand_title_lbl"), \
        "V1.0.35：左上角品牌标题字样已移除"
    # 旧 logo 尺寸属性已随页签化/迷你列表移除
    assert not hasattr(gui_app, "_sidebar_logo_size"), \
        "侧栏 logo 已改为「下次执行」迷你列表，_sidebar_logo_size 应移除"
    # 迷你列表容器存在并 pack 在侧栏内
    assert hasattr(gui_app, "sidebar_clock"), "侧栏底部容器存在"
    assert gui_app.sidebar_clock in gui_app.sidebar.pack_slaves(), "容器已 pack 在侧栏"
    assert hasattr(gui_app, "_upcoming_rows_frame"), "「下次执行」行容器存在"


def test_sidebar_item_height(gui_app):
    item = gui_app._sidebar_items["tasks"]["frame"]
    assert int(item.cget("height")) >= 42
    assert int(item.cget("height")) == 42


# ---------------------------------------------------------------------------
# ④ 同行控件等高
# ---------------------------------------------------------------------------

def test_search_and_filter_segment_same_height(gui_app):
    gui_app.root.update_idletasks()
    sw = gui_app.search_entry.master              # 搜索外框
    seg = gui_app.filter_buttons["all"].master    # 分段筛选容器
    assert abs(sw.winfo_reqheight() - seg.winfo_reqheight()) <= 2, \
        f"搜索框 {sw.winfo_reqheight()} vs 分段筛选 {seg.winfo_reqheight()} 不等高"


# ---------------------------------------------------------------------------
# ⑤ 时间行「仅一次」定宽
# ---------------------------------------------------------------------------

def test_repeat_dropdown_is_fixed_width(tk_root):
    dlg = TaskEditDialog(tk_root, None, palette=dict(UI))
    try:
        dlg.update_idletasks()
        cell = dlg.repeat_dd.master
        assert cell.winfo_reqwidth() <= 140, \
            f"「仅一次」容器宽 {cell.winfo_reqwidth()}，仍是满宽空盒"
        assert str(cell.grid_info().get("sticky")) == "w", "定宽下拉应 sticky='w' 不再拉伸"
    finally:
        dlg.destroy()


# ---------------------------------------------------------------------------
# ⑥ 底栏：高度 + 主按钮 + 主题切换后保持
# ---------------------------------------------------------------------------

def test_footer_height_56(gui_app):
    gui_app.root.update_idletasks()
    assert int(gui_app.foot.cget("height")) == 56
    assert gui_app.foot.winfo_reqheight() >= 56


def test_footer_io_button_is_primary(gui_app):
    assert gui_app.io_btn.cget("bg") == gui_app._ui("primary"), "「导入 / 导出」应为实心蓝主按钮"
    for b in (gui_app.save_btn, gui_app.suspend_btn):
        assert b.cget("bg") == gui_app._ui("surface"), "其余底栏按钮应保持描边样式"


def test_footer_primary_survives_theme_toggle(gui_app):
    """主题重着色不能把主按钮改回描边样式（否则切一次主题主次就没了）。"""
    gui_app._toggle_theme()
    try:
        gui_app.root.update()
        assert gui_app.io_btn.cget("bg") == gui_app._ui("primary"), \
            "切主题后主按钮底色丢了"
    finally:
        gui_app._toggle_theme()
        gui_app.root.update()
    assert gui_app.io_btn.cget("bg") == gui_app._ui("primary")


# ---------------------------------------------------------------------------
# 遮罩
# ---------------------------------------------------------------------------

def test_scrim_alpha_deepened():
    assert TaskEditDialog.SCRIM_ALPHA == 0.45
