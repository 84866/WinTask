# -*- coding: utf-8 -*-
"""V1.0.16 TaskEditDialog 重设计冒烟测试（P1-1 迁移至 pytest）。

V1.0.27 构建修订 9 追加：时间字段的下拉回写（曾致「建完即执行」）与
「新建任务时刻已过」的拦截。

V1.0.27 构建修订 17：时间字段由「两个只读下拉（24/60 项）」改为可键入的
`TimeField`（原下拉浮层只给位置不给尺寸，24 项高 890px、60 项达 2222px，宽度仅
38px，溢出屏幕后表现为「一列孤零零的数字」——用户描述「时间显示不完整」）。
本文件的时间相关用例相应改为「键入」驱动，但保留「界面 = 唯一真值来源」这条约定。
"""
import datetime
import tkinter as tk

import task_scheduler as ts
from task_scheduler import TaskEditDialog, UI, is_due_now


def test_dialog_builds_with_task():
    root = tk.Tk()
    root.withdraw()
    task = {
        "id": 1,
        "name": "每日备份",
        "enabled": True,
        "action": "启动",
        "path": "C:\\tools\\backup.exe",
        "args": "",
        "hidden": False,
        "warning": True,
        "warn_lead": 60,
        "time": "08:00",
        "repeat": "weekly",
        "days": [0, 1, 2, 3, 4],
        "every_n": 1,
        "every_unit": "days",
        "exclude_weekends": False,
        "once_date": "",
        "until": "",
        "exclude_start": "",
        "exclude_end": "",
        "start_date": "2026-07-26",
        "notify_email": False,
        "notify_on_start": True,
        "notify_on_complete": True,
        "email_recipients": "",
    }
    dlg = TaskEditDialog(root, task)
    dlg.update_idletasks()

    assert dlg.title() == "编辑定时任务", dlg.title()
    assert dlg.name_var.get() == "每日备份"
    assert dlg.enabled_var.get() is True
    assert dlg.action_var.get() == "启动"
    assert dlg.path_var.get() == "C:\\tools\\backup.exe"
    assert dlg.repeat_var.get() == "按星期重复"
    assert [v.get() for v in dlg.day_vars] == [True, True, True, True, True, False, False]
    assert "08:00" in dlg.next_var.get() or "下次执行" in dlg.next_var.get()

    dlg.destroy()
    root.destroy()


def test_dialog_builds_add_mode():
    root = tk.Tk()
    root.withdraw()
    dlg = TaskEditDialog(root, None)
    dlg.update_idletasks()

    assert dlg.title() == "新建定时任务", dlg.title()
    assert dlg.repeat_var.get() == "仅一次"
    assert dlg.enabled_var.get() is True

    dlg.destroy()
    root.destroy()


def test_repeat_switch():
    root = tk.Tk()
    root.withdraw()
    dlg = TaskEditDialog(root, None)
    dlg.update_idletasks()

    # 默认仅一次
    assert dlg.repeat_var.get() == "仅一次"
    assert str(dlg.once_frame.winfo_manager()) != ""

    # 切换到每 N 单位
    dlg.repeat_var.set("每 N 单位")
    dlg.update_idletasks()
    assert str(dlg.interval_frame.winfo_manager()) != ""

    # 切换到按星期重复
    dlg.repeat_var.set("按星期重复")
    dlg.update_idletasks()
    assert str(dlg.weekly_frame.winfo_manager()) != ""

    dlg.destroy()
    root.destroy()


# ---------------------------------------------------------------------------
# V1.0.27 构建修订 9：时间字段必须「所见即所存」
# ---------------------------------------------------------------------------

def _future_hm():
    """取一个「今天之内且尚未到」的 HH, MM；若已接近零点则返回 None。"""
    now = datetime.datetime.now()
    cand = now + datetime.timedelta(hours=2)
    if cand.date() != now.date():
        return None
    return f"{cand.hour:02d}", "30"


def _type_hm(dlg, hh, mm):
    """模拟用户在时间控件里键入 `hh:mm`（写段内文本 → 触发 trace 回写变量）。

    构建修订 17：时间由「两个只读下拉」换成可键入的 `TimeField`，故「界面选择」
    改为「键入」。但本用例要守的约定不变：**界面改动必须回写变量并被保存**。
    """
    dlg.hour_dd._var.set(hh)
    dlg.minute_dd._var.set(mm)
    dlg.hour_dd.normalize()
    dlg.minute_dd.normalize()


def test_time_field_writes_back_and_saves(tk_root):
    """界面所输入的时间必须回写到变量并被保存。

    缺陷背景（构建修订 9）：`hour_dd`/`minute_dd` 是 6 个自定义下拉里唯一漏传
    `on_select` 的两个。用户在界面选 15:30，下拉显示 15:30，但 `hour_var` 仍是
    默认 08:00，保存后任务成了 `time="08:00"` + `once_date=今天`——而 08:00 早已过去，
    执行器判定 `now >= target` 成立 → **任务建完立刻被执行**（用户实测现象）。

    构建修订 17：控件换成 `TimeField`（可键入），本用例继续守同一条约定
    （**界面 = 唯一真值来源**），并保留原缺陷的全部断言链。
    """
    now = datetime.datetime.now()
    hm = _future_hm()
    if hm is None:                      # 凌晨 22 点后跑测试则只验证绑定与保存
        hm = (f"{(now + datetime.timedelta(hours=1)).hour:02d}", "30")
    pick_h, pick_m = hm

    dlg = TaskEditDialog(tk_root, None, palette=dict(UI))
    try:
        dlg.update_idletasks()
        _type_hm(dlg, pick_h, pick_m)
        assert dlg.hour_var.get() == pick_h, "小时段需回写 hour_var"
        assert dlg.minute_var.get() == pick_m, "分钟段需回写 minute_var"
        assert dlg.hour_dd.get() == pick_h and dlg.minute_dd.get() == pick_m, \
            "控件显示值需与变量一致（所见即所存）"
        assert f"{pick_h}:{pick_m}" in dlg.next_var.get() or dlg.next_var.get().endswith("-"), \
            f"『下次执行』预览需跟随所选时间 (got {dlg.next_var.get()!r})"

        dlg.name_var.set("时间绑定测试")
        dlg.path_var.set(r"C:\Windows\notepad.exe")
        dlg._ok()
        assert dlg.result, "保存成功"
        assert dlg.result["time"] == f"{pick_h}:{pick_m}", \
            f"保存的 time 应为界面所选 (got {dlg.result['time']!r})"

        # 关键：目标时刻就等于界面所选，且未到点 → 不会在保存瞬间被触发
        probe = {**dlg.result, "enabled": True, "skip_dates": []}
        due, target = is_due_now(probe, now)
        assert due is True, "今天命中该任务"
        assert target.strftime("%H:%M") == f"{pick_h}:{pick_m}", "目标时刻 = 界面所选"
        if target.date() == now.date() and target > now:
            assert (now >= target) is False, "未到点 → 执行器不触发"
    finally:
        dlg.destroy()


def test_edit_time_change_is_saved(tk_root):
    """编辑已有任务时改时间同样要生效（此前会静默保留原值）。"""
    dlg = TaskEditDialog(
        tk_root,
        {"id": 5, "name": "改时间", "action": "启动", "path": r"C:\Windows\notepad.exe",
         "time": "20:00", "repeat": "once",
         "once_date": datetime.datetime.now().strftime("%Y-%m-%d")},
        palette=dict(UI))
    try:
        dlg.update_idletasks()
        assert dlg.hour_dd.get() == "20", f"载入后控件应显示原时间 (got {dlg.hour_dd.get()})"
        assert dlg.hour_var.get() == "20", "载入路径应把变量同步到控件显示"
        _type_hm(dlg, "21", "45")
        assert dlg.hour_var.get() == "21" and dlg.minute_var.get() == "45"
        dlg._ok()
        assert dlg.result and dlg.result["time"] == "21:45", \
            f"改后的时间应被保存 (got {(dlg.result or {}).get('time')!r})"
    finally:
        dlg.destroy()


def test_guard_past_time_on_create(gui_app, monkeypatch):
    """新建任务若目标时刻已过，应让用户选择「顺延」而不是默默立即执行一次。

    背景：执行器对「今天命中 + 已到点 + 当天无触发记录」的任务立即执行一次，
    而列表的「下次执行」却显示 `-`（`compute_next_scheduled` 对当天已过的时刻
    会从明天起算，一次性任务于是无解）。新建任务天然没有触发记录，最容易踩到。
    """
    app = gui_app
    now = datetime.datetime.now()
    past = now - datetime.timedelta(hours=1)
    if past.date() != now.date():
        return                              # 跨零点边界，跳过（无法构造"今天已过"的时刻）
    base = {"name": "顺延测试", "action": "启动", "path": r"C:\Windows\notepad.exe",
            "time": past.strftime("%H:%M"), "enabled": True, "skip_dates": []}

    # ① 仅一次：选择顺延 → once_date 推到明天，今天不命中
    monkeypatch.setattr(ts.messagebox, "askyesno", lambda *a, **k: True)
    once = {**base, "repeat": "once", "once_date": now.strftime("%Y-%m-%d")}
    out = app._guard_past_time_on_create(dict(once))
    assert out["once_date"] == (now.date() + datetime.timedelta(days=1)).isoformat(), \
        f"顺延后 once_date 应为明天 (got {out['once_date']})"
    assert is_due_now({**out, "enabled": True}, now)[0] is False, "顺延后今天不再命中"

    # ② 按星期重复：选择顺延 → 今天进 skip_dates，今天不命中、明天照常
    weekly = {**base, "repeat": "weekly", "days": [now.weekday()]}
    out2 = app._guard_past_time_on_create(dict(weekly))
    assert now.date().isoformat() in out2["skip_dates"], "顺延后今天应进 skip_dates"
    assert is_due_now({**out2, "enabled": True}, now)[0] is False, "顺延后今天不再命中"

    # ③ 选择「立即执行一次」→ 配置原样保留
    monkeypatch.setattr(ts.messagebox, "askyesno", lambda *a, **k: False)
    out3 = app._guard_past_time_on_create(dict(once))
    assert out3["once_date"] == once["once_date"], "不选顺延时不改动日期"
    assert is_due_now({**out3, "enabled": True}, now)[0] is True, "保持今天命中（到点即执行）"

    # ④ 未来时刻不弹窗、不改动（正常新建路径不受影响）
    future = now + datetime.timedelta(hours=2)
    if future.date() == now.date():
        monkeypatch.setattr(ts.messagebox, "askyesno",
                            lambda *a, **k: (_ for _ in ()).throw(AssertionError("不应弹窗")))
        ok = {**base, "repeat": "once", "time": future.strftime("%H:%M"),
              "once_date": now.strftime("%Y-%m-%d")}
        out4 = app._guard_past_time_on_create(dict(ok))
        assert out4["once_date"] == ok["once_date"] and out4["time"] == ok["time"]
