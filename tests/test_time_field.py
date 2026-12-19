# -*- coding: utf-8 -*-
"""时间字段改为可手动输入（构建修订 17）。

背景：时间原为「小时下拉(24 项) + 分钟下拉(60 项)」两个自绘 Dropdown。其浮层只给
位置、不给尺寸（`widgets.py` `Dropdown._open` 里的 `geometry(f"+{x}+{y}")`）→ 24 项
高 890px、60 项高 2222px，而宽度仅 38px（比控件 54px 还窄）；溢出屏幕、且弹层底色
与表单同为白色，界面上只看到「一列孤零零的数字」向下延伸盖住其它控件——用户描述为
「时间显示不完整」。改为可键入后，本字段不再依赖浮层，问题从源头消失。

本文件锁死 `TimeField` 的四类行为：
  1) 几何：96x32（排除时间段变体 86x32），内容不裁切；
  2) 兼容：`hour_dd` / `minute_dd` 别名 + `get()` 返回 "HH"（`_time_from_ui` 零改动）；
  3) 交互：补零 / 越界夹取 / 空值回落 / `set_value` 归一化 / ↑↓ 不环绕 / Esc 还原；
  4) 取值方向：**载入读变量**（构造时不得用默认值覆盖已设好的变量）、
     **保存读控件**（界面改动必须回写变量）。
另覆盖 `_default_time_str()`：默认时间 = 严格晚于当前的下一个整点（HH:00），跨日夹 23:59。
"""
import datetime
import tkinter as tk

from task_scheduler import UI, TaskEditDialog, _default_time_str
from widgets import Dropdown, TimeField


def _field(root, h="08", m="00", width=None):
    """造一个 TimeField 并返回 (控件, 小时变量, 分钟变量)。"""
    hv, mv = tk.StringVar(value=h), tk.StringVar(value=m)
    kw = {"width": width} if width else {}
    return TimeField(root, hv, mv, palette=dict(UI), **kw), hv, mv


# ---------------------------------------------------------------------------
# 1) 几何
# ---------------------------------------------------------------------------

def test_geometry_96x32_and_no_clip(tk_root):
    tf, _, _ = _field(tk_root)
    tf.pack()
    tk_root.update_idletasks()
    assert tf.winfo_reqwidth() == 96, f"reqwidth={tf.winfo_reqwidth()}"
    assert tf.winfo_reqheight() == 32, f"reqheight={tf.winfo_reqheight()}"
    # highlightthickness=1 画在 width/height 之内，故可用宽度 = 96 - 2*1
    inner = 96 - 2
    need = (12 + tf.hour_seg.winfo_reqwidth() + 1 + tf._colon.winfo_reqwidth()
            + 1 + tf.minute_seg.winfo_reqwidth())
    assert need <= inner, f"内容 {need}px 超出可用 {inner}px（会被裁切）"
    # 高度不塌缩
    assert tf.winfo_reqheight() >= 32


def test_width_variant_86_for_exclude_row(tk_root):
    tf, _, _ = _field(tk_root, "22", "00", width=86)
    tk_root.update_idletasks()
    assert tf.winfo_reqwidth() == 86
    assert tf.get() == "22:00"


# ---------------------------------------------------------------------------
# 2) 兼容垫片（让 _time_from_ui / _sync_dropdowns 等既有调用点不必改）
# ---------------------------------------------------------------------------

def test_compat_shim_returns_hh_mm(tk_root):
    tf, _, _ = _field(tk_root, "09", "05")
    assert tf.hour_dd is tf.hour_seg and tf.minute_dd is tf.minute_seg
    assert tf.hour_dd.get() == "09"
    assert tf.minute_dd.get() == "05"
    assert tf.get() == "09:05"


def test_dropdown_set_value_updates_display(tk_root):
    """`_sync_dropdowns` 已改为统一调用 set_value，Dropdown 需有同名同语义方法。"""
    dd = Dropdown(tk_root, options=["仅一次", "每 N 单位", "按星期重复"],
                  value="仅一次", palette=dict(UI))
    dd.set_value("按星期重复")
    assert dd.get() == "按星期重复"
    assert dd._label.cget("text") == "按星期重复"


def test_sync_dropdowns_feeds_both_control_kinds(tk_root):
    """回归：同一套 `_sync_dropdowns` 必须同时喂饱 Dropdown 与 TimeField 的段。"""
    dlg = TaskEditDialog(
        tk_root,
        {"id": 9, "name": "同步", "action": "启动", "path": r"C:\Windows\notepad.exe",
         "time": "13:40", "repeat": "weekly", "days": [0], "once_date": ""},
        palette=dict(UI))
    try:
        dlg.update_idletasks()
        assert dlg.hour_dd.get() == "13" and dlg.minute_dd.get() == "40"
        assert dlg.repeat_dd.get() == "按星期重复"
    finally:
        dlg.destroy()


# ---------------------------------------------------------------------------
# 3) 取值方向
# ---------------------------------------------------------------------------

def test_load_direction_keeps_vars(tk_root):
    """载入路径读变量：构造时不得用默认值（08:00）覆盖已设好的变量。"""
    tf, hv, mv = _field(tk_root, "22", "30")
    assert hv.get() == "22" and mv.get() == "30"
    assert tf.hour_seg.get() == "22"
    assert tf.get() == "22:30"


def test_dialog_exclude_row_uses_two_time_fields(tk_root):
    """排除时间段行：4 个下拉 → 2 个 TimeField，原 *_dd 别名仍可用。"""
    dlg = TaskEditDialog(tk_root, None, palette=dict(UI))
    try:
        dlg.update_idletasks()
        assert isinstance(dlg.time_field, TimeField)
        assert isinstance(dlg.exclude_start_tf, TimeField)
        assert isinstance(dlg.exclude_end_tf, TimeField)
        assert dlg.exclude_start_tf.get() == "22:00"
        assert dlg.exclude_end_tf.get() == "06:00"
        for seg, var in ((dlg.exclude_start_h_dd, dlg.exclude_start_h),
                         (dlg.exclude_start_m_dd, dlg.exclude_start_m),
                         (dlg.exclude_end_h_dd, dlg.exclude_end_h),
                         (dlg.exclude_end_m_dd, dlg.exclude_end_m)):
            assert seg.get() == var.get(), \
                f"别名段显示需与变量一致 (got {seg.get()!r} / {var.get()!r})"
    finally:
        dlg.destroy()


# ---------------------------------------------------------------------------
# 4) 交互
# ---------------------------------------------------------------------------

def test_typing_writes_back_and_pads(tk_root):
    tf, hv, mv = _field(tk_root)
    tf.hour_seg._var.set("1")               # 模拟键入一位
    assert tf.hour_seg.get() == "01", "单位数应补零"
    assert hv.get() == "01", "键入必须回写 hour_var"
    assert tf.get() == "01:00"
    tf.hour_seg._var.set("2")               # 全选后覆盖
    assert hv.get() == "02"


def test_clamp_on_write_and_normalize(tk_root):
    tf, hv, mv = _field(tk_root)
    tf.hour_seg._var.set("25")
    assert tf.hour_seg.get() == "23", "越界需夹取到 23"
    assert hv.get() == "23", "变量拿到的是夹取后的值"
    assert tf.hour_seg.out_of_range() is True
    assert tf.hour_seg.normalize() is True   # 归一化时报告越界（供红描边）
    assert tf.hour_seg._var.get() == "23", "归一化后显示也应为夹取后的值"

    tf.minute_seg._var.set("75")
    assert tf.minute_seg.get() == "59"
    assert tf.minute_seg.normalize() is True


def test_empty_falls_back_to_default(tk_root):
    tf, hv, mv = _field(tk_root)
    tf.hour_seg._var.set("")
    tf.minute_seg._var.set("")
    assert tf.hour_seg.get() == "08", "空小时回落到 08"
    assert tf.minute_seg.get() == "00", "空分钟回落到 00"
    tf.hour_seg.normalize()
    tf.minute_seg.normalize()
    assert tf.get() == "08:00"
    assert hv.get() == "08" and mv.get() == "00"


def test_set_value_normalizes_variants(tk_root):
    tf, hv, mv = _field(tk_root)
    cases = [("0830", "08:30"), ("8:5", "08:05"), ("", "08:00"),
             ("7", "07:00"), ("99:99", "23:59")]
    for raw, want in cases:
        tf.set_value(raw)
        assert tf.get() == want, f"set_value({raw!r}) -> {tf.get()!r}，期望 {want!r}"


def test_arrow_step_clamped_and_no_wrap(tk_root):
    tf, hv, mv = _field(tk_root, "23", "59")
    tf.hour_seg._step(1)
    assert tf.get() == "23:59", "到上边界应夹取，不环绕到 00"
    tf.hour_seg._step(-1)
    assert tf.get() == "22:59"
    assert hv.get() == "22", "步进也要回写变量"
    tf.minute_seg._step(1)
    assert tf.get() == "22:59", "分钟到 59 后不再上溢"


def test_escape_restores_previous_value(tk_root):
    tf, hv, mv = _field(tk_root, "10", "20")
    tf.hour_seg._backup = tf.hour_seg._var.get()   # FocusIn 时记录
    tf.hour_seg._var.set("7")
    assert tf.hour_seg.get() == "07"
    tf.hour_seg._on_escape()
    assert tf.get() == "10:20"
    assert hv.get() == "10"


def test_save_uses_typed_value_not_default(tk_root):
    """保存读控件：键入的值必须落盘，默认值不得盖回来。"""
    dlg = TaskEditDialog(tk_root, None, palette=dict(UI))
    try:
        dlg.update_idletasks()
        dlg.hour_dd._var.set("19")
        dlg.minute_dd._var.set("07")
        dlg.hour_dd.normalize()
        dlg.minute_dd.normalize()
        dlg.name_var.set("键入保存")
        dlg.path_var.set(r"C:\Windows\notepad.exe")
        dlg._ok()
        assert dlg.result, "应保存成功（时间越界/空值不阻塞保存）"
        assert dlg.result["time"] == "19:07"
    finally:
        dlg.destroy()


def test_typed_out_of_range_is_clamped_before_save(tk_root):
    """越界输入保存时应落盘夹取后的值，而不是原始越界值。"""
    dlg = TaskEditDialog(tk_root, None, palette=dict(UI))
    try:
        dlg.update_idletasks()
        dlg.hour_dd._var.set("28")
        dlg.minute_dd._var.set("61")
        dlg.name_var.set("越界保存")
        dlg.path_var.set(r"C:\Windows\notepad.exe")
        dlg._ok()
        assert dlg.result, "校验提示不应阻塞保存"
        assert dlg.result["time"] == "23:59", f"got {dlg.result['time']!r}"
    finally:
        dlg.destroy()


# ---------------------------------------------------------------------------
# 5) 默认时间：严格晚于当前的下一个整点（HH:00，跨日夹 23:59）
# ---------------------------------------------------------------------------

def test_default_time_str_rules():
    cases = [
        (datetime.datetime(2026, 9, 18, 16, 58, 30), "17:00"),
        (datetime.datetime(2026, 9, 18, 16, 52, 0), "17:00"),  # 下一个整点
        (datetime.datetime(2026, 9, 18, 17, 0, 0), "18:00"),   # 恰好整点 → 取下一个整点
        (datetime.datetime(2026, 9, 18, 12, 0, 0), "13:00"),
        (datetime.datetime(2026, 9, 18, 0, 1, 0), "01:00"),
        (datetime.datetime(2026, 9, 18, 23, 58, 0), "23:59"),  # 跨日 → 夹到当天最后一刻
    ]
    for now, want in cases:
        assert _default_time_str(now) == want, f"{now} -> 期望 {want}"


def test_dialog_default_time_is_slightly_ahead(tk_root):
    """新建任务：默认时间取「下一个整点」（晚于当前），不再是写死的 08:00。"""
    before = datetime.datetime.now()
    dlg = TaskEditDialog(tk_root, None, palette=dict(UI))
    try:
        dlg.update_idletasks()
        txt = dlg._default_time
        hh, mm = (int(x) for x in txt.split(":"))
        assert dlg.hour_var.get() == f"{hh:02d}"
        assert dlg.minute_var.get() == f"{mm:02d}"
        assert dlg.time_field.get() == f"{hh:02d}:{mm:02d}"
        if txt != "23:59":                     # 非跨日分支：分钟恒为 00（整点）
            assert mm % 5 == 0, f"默认分钟应落在整点 (got {txt})"
        target = before.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if target.date() == before.date() and txt != "23:59":
            assert target > before, \
                f"默认时刻 {txt} 应严格晚于当前 {before.strftime('%H:%M:%S')}"
    finally:
        dlg.destroy()


def test_existing_task_time_not_replaced_by_default(tk_root):
    """已有任务的时间不得被新默认值改动（兼容性）。"""
    dlg = TaskEditDialog(
        tk_root,
        {"id": 3, "name": "旧任务", "action": "启动", "path": r"C:\Windows\notepad.exe",
         "time": "08:00", "repeat": "once", "once_date": ""},
        palette=dict(UI))
    try:
        dlg.update_idletasks()
        assert dlg.time_field.get() == "08:00"
        dlg.name_var.set("旧任务")
        dlg._ok()
        assert dlg.result and dlg.result["time"] == "08:00"
    finally:
        dlg.destroy()
