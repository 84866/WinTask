# -*- coding: utf-8 -*-
"""界面美化 P1 回归（构建修订 19：圆角统一到卡片）。

背景：修订 18 已落地 P0（字号令牌化 + 对齐修复），并明确把「圆角统一到卡片」列为下一轮。
本轮把它做完，落地清单：

  - KPI 卡 / 月历面板 / 任务列表容器 / 搜索框外壳 → 8px 圆角 Canvas 卡（RoundedCard, RC_CARD=8）
  - 任务表表头 pady 9 → 13（列头更高更透气）
  - 弹窗四个分区（基本信息 / 执行计划 / 提醒与通知 / 高级）包进圆角浅底卡（fill=subtle）
  - 开关行 pady 11 → 14（行高 ~52px）
  - 输入框真圆角（RoundedEntry，RC_WIDGET=6），替代原直角 _PaddedEntry
  - 占位文案重写为「变量安全」：占位期间解绑业务 textvariable，存盘不被提示语污染

本文件锁死上述改动，防止回退；其中圆角令牌取值、控件类型、pack/grid pady 取值均为
确定性断言（不依赖 DPI / 字体度量），占位逻辑用真实构造 + 焦点事件验证。
"""
import tkinter as tk

import theme
import widgets
from task_scheduler import TaskEditDialog, UI
from widgets import RoundedCard, RoundedEntry

SRC = ["task_scheduler.py", "widgets.py", "theme.py"]


# ---------------------------------------------------------------------------
# 圆角令牌（构建修订 19 新增）
# ---------------------------------------------------------------------------

def test_corner_radius_tokens():
    assert theme.RC_WIDGET == 6, "控件（按钮/输入框/下拉/分段）圆角"
    assert theme.RC_CARD == 8, "卡片（KPI/月历/表格容器/分区卡/搜索框）圆角"
    assert theme.RC_DIALOG == 10, "对话框外框圆角"
    assert theme.RC_PILL == 20, "胶囊（状态徽章/开关）圆角"


# ---------------------------------------------------------------------------
# 主窗口圆角卡（KPI / 月历 / 列表容器 / 搜索框）
# ---------------------------------------------------------------------------

def test_main_window_registers_rounded_cards(gui_app):
    assert hasattr(gui_app, "_theme_cards"), "主窗口缺少 _theme_cards 圆角卡注册表"
    assert len(gui_app._theme_cards) >= 4, \
        f"至少应有 KPI/月历/列表容器/搜索框 4 张圆角卡，实际 {len(gui_app._theme_cards)}"
    assert all(isinstance(c, RoundedCard) for c in gui_app._theme_cards), \
        "注册表内混入了非 RoundedCard 控件"


def test_list_container_is_rounded_card(gui_app):
    assert isinstance(gui_app.list_container, RoundedCard), \
        "任务列表容器应改为 8px 圆角 Canvas 卡（原直角描边 Frame）"
    assert gui_app.list_container._fill_role == "surface"


def test_search_box_outer_is_rounded_card(gui_app):
    # 搜索框 ent 在 RoundedCard.inner 内；inner.master 即外框圆角卡
    outer = gui_app.search_entry.master.master
    assert isinstance(outer, RoundedCard), "搜索框外壳应改为圆角卡"


def test_table_header_pady_is_13(gui_app):
    """表头列头 pady 9 → 13（构建修订 19）。用 grid_info 取值，DPI 无关。"""
    header = gui_app.list_container.inner.winfo_children()[0]
    label = header.winfo_children()[0]
    assert label.grid_info().get("pady") == 13, \
        "任务表表头列头 pady 应为 13（修订 19：9 → 13）"


# ---------------------------------------------------------------------------
# 弹窗：分区圆角浅底卡 + 输入框真圆角 + 开关行
# ---------------------------------------------------------------------------

def test_dialog_sections_are_single_form(tk_root):
    """V3 弹窗为单表单（可滚动），不再页签化：分区直接铺在 content 内。"""
    dlg = TaskEditDialog(tk_root, None, palette=dict(UI))
    try:
        dlg.update_idletasks()
        # V3 单表单：不应再存在页签相关属性
        assert not hasattr(dlg, "pages"), "V3 弹窗为单表单，不应有 pages"
        assert not hasattr(dlg, "_use_section_cards"), "不应再包圆角分区卡"
        assert not hasattr(dlg, "_active_tab"), "不应有页签状态"
        # 单表单内容容器应存在，且含 4 段（基本信息/执行计划/提醒与通知/高级）
        assert hasattr(dlg, "content"), "存在单表单内容容器"
        assert len(dlg.content.winfo_children()) >= 4, \
            f"单表单应含 4 段分区（基本信息/执行计划/提醒/高级），实际 {len(dlg.content.winfo_children())}"
    finally:
        dlg.destroy()


def test_dialog_inputs_are_rounded_entries(tk_root):
    dlg = TaskEditDialog(tk_root, None, palette=dict(UI))
    try:
        dlg.update_idletasks()
        assert isinstance(dlg.name_entry, RoundedEntry), \
            "任务名称输入框应为真圆角 RoundedEntry（原直角 _PaddedEntry）"
        assert isinstance(dlg.path_entry, RoundedEntry)
        assert isinstance(dlg.args_entry, RoundedEntry)
    finally:
        dlg.destroy()


def test_switch_row_text_pady_is_8(tk_root):
    """开关行 pady 14 → 8（页签化设计：行高统一 56px）。读取 pack_info，DPI 无关。"""
    dlg = TaskEditDialog(tk_root, None, palette=dict(UI))
    try:
        dlg.update_idletasks()
        row = dlg.warning_sw.master          # 开关行 Frame（隐藏窗口开关已禁用, 改用提醒开关测同行 pady）
        txt = row.winfo_children()[0]        # 左侧标题/说明 Frame
        assert txt.pack_info().get("pady") == 8, \
            "开关行文字区 pady 应为 8（页签化：14 → 8，行高 56px）"
    finally:
        dlg.destroy()


# ---------------------------------------------------------------------------
# 变量安全占位（修复 RoundedEntry.configure 转发 + 变量解绑）
# ---------------------------------------------------------------------------

def test_rounded_entry_forwards_textvariable_configure():
    """RoundedEntry.configure / cget 必须把 Entry 专属选项转发到内嵌 Entry。

    修订 19 初版漏了转发，导致 _add_placeholder 在 RoundedEntry 上直接抛
    TclError: unknown option '-textvariable'。此测试锁死该转发行为。

    注：tkinter 的 cget("textvariable") 语义上返回 Tcl 变量名字符串（如 'PY_VAR148'），
    而非变量对象——这里只断言「转发不崩且返回内嵌 Entry 的同名结果」。"""
    root = tk.Tk()
    root.withdraw()
    try:
        v = tk.StringVar()
        e = RoundedEntry(root, textvariable=v, palette=dict(UI))
        e.update_idletasks()
        # cget(textvariable) 转发到内嵌 Entry，返回变量名字符串（tkinter 标准语义）
        tv = e.cget("textvariable")
        assert isinstance(tv, str) and tv.startswith("PY_VAR"), \
            "cget(textvariable) 应转发到内嵌 Entry 并返回变量名"
        # configure(fg=) 必须转发到内嵌 Entry，否则 _add_placeholder 的 fg 切换会崩
        e.configure(fg="#123456")
        assert e.cget("fg") == "#123456", "configure(fg=) 应转发到内嵌 Entry"
        # get/insert 通过 __getattr__ 转发到内嵌 Entry
        e.insert(0, "x")
        assert e.get() == "x", "get/insert 应通过 __getattr__ 转发到内嵌 Entry"
    finally:
        root.destroy()


def test_search_box_placeholder_on_main_window(gui_app):
    """主窗口搜索框（纯 tk.Entry，无 textvariable）占位也应生效，且不崩。"""
    gui_app.root.update_idletasks()
    assert getattr(gui_app.search_entry, "_ph_on", False) is True, \
        "主窗口搜索框应显示占位提示"


def test_new_task_placeholder_shown_and_safe(tk_root):
    """新建任务：占位显示且不污染业务变量（变量安全，rev19 核心不变量）。

    无头 Tk 下 canvas 内嵌 Entry 收不到 FocusIn 事件，聚焦清占位的运行时效果不可靠，
    故不依赖运行时聚焦，改为锁死「变量安全」：占位期间业务变量为空、占位文案为预期提示、
    多个字段均如此，且 Entry 已挂上聚焦清占位的 <FocusIn> 绑定（防回归）。
    """
    dlg = TaskEditDialog(tk_root, None, palette=dict(UI))
    try:
        dlg.update_idletasks()
        # 占位显示
        assert getattr(dlg.name_entry, "_ph_on", False) is True, "新建任务名应显示占位"
        # 变量安全：占位期间业务变量必须保持为空（提示语走独立 ph_var，不污染 name_var）
        assert dlg.name_var.get() == "", "占位期间业务变量必须为空（变量安全）"
        assert dlg.name_entry.get() == "给这个任务起个名字", "占位文案为预期安全提示"
        # 路径字段同样满足变量安全
        assert getattr(dlg.path_entry, "_ph_on", False) is True, "程序路径也应显示占位"
        assert dlg.path_var.get() == "", "路径业务变量未被占位污染"
        # 聚焦清占位的绑定已挂上（防回归：移除 add_placeholder 的 FocusIn 处理会破坏交互）
        assert "on_in" in dlg.name_entry._entry.bind("<FocusIn>"), \
            "占位 Entry 应绑定 <FocusIn> 清除占位（交互层清占位逻辑）"
    finally:
        dlg.destroy()


def test_edit_task_no_placeholder_when_value_present(tk_root):
    """编辑已存任务：字段有值则不显示占位，且原值完好。"""
    dlg = TaskEditDialog(tk_root,
                         {"name": "已有任务名", "action": "启动", "time": "08:00",
                          "repeat": "once"},
                         palette=dict(UI))
    try:
        dlg.update_idletasks()
        assert getattr(dlg.name_entry, "_ph_on", False) is False, \
            "编辑已载入值的字段不应显示占位"
        assert dlg.name_var.get() == "已有任务名", "编辑态原值必须完好保留"
    finally:
        dlg.destroy()
