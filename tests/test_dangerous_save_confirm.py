"""V1.0.27 构建修订 23：默认时刻落点（下一个整点）+ 危险动作处理。

覆盖用户决策：
1. `_default_time_str` 改为「下一个整点」：13:24 → 14:00，23:xx → 23:59（跨日夹取）。
2. 危险动作（关机/重启）已从「动作类型」下拉隐藏（不可经 UI 新建）；既有任务与底层
   执行仍兼容。TaskEditDialog._ok 保留对危险动作的保存前二次确认作为纵深防御。
3. 非危险动作（启动等）保存前不弹确认。
"""
import datetime
import tkinter as tk

import task_scheduler as ts
from task_scheduler import TaskEditDialog

# ---------------------------------------------------------------------------
# 默认时刻：下一个整点
# ---------------------------------------------------------------------------

def test_default_time_next_hour():
    assert ts._default_time_str(datetime.datetime(2026, 9, 22, 13, 24)) == "14:00"
    # 恰好整点也取下一个整点（仍在未来）
    assert ts._default_time_str(datetime.datetime(2026, 9, 22, 13, 0)) == "14:00"
    # 跨日边界：23:xx 的下一个整点已到次日，夹到当天最后一刻
    assert ts._default_time_str(datetime.datetime(2026, 9, 22, 23, 40)) == "23:59"
    # 跨午夜零点后：00:10 的下一个整点为 01:00
    assert ts._default_time_str(datetime.datetime(2026, 9, 22, 0, 10)) == "01:00"


# ---------------------------------------------------------------------------
# 危险动作：保存前二次确认
# ---------------------------------------------------------------------------

def _build_add_dialog():
    root = tk.Tk()
    root.withdraw()
    dlg = TaskEditDialog(root, None)
    dlg.update_idletasks()
    return root, dlg


def test_dangerous_save_requires_confirm(monkeypatch):
    """关机任务：用户取消二次确认 → 不落盘（result 仍为 None）。"""
    root, dlg = _build_add_dialog()
    try:
        dlg.name_var.set("测试关机任务")
        dlg.action_var.set("关机")  # 触发联动，禁用路径等
        monkeypatch.setattr(ts.messagebox, "askyesno", lambda *a, **k: False)
        dlg._ok()
        assert dlg.result is None, "取消二次确认后不应保存"
    finally:
        try:
            dlg.destroy()
        except Exception:
            pass
        root.destroy()


def test_dangerous_save_proceeds_on_confirm(monkeypatch):
    """关机任务：用户确认二次确认 → 正常落盘，动作记为关机。"""
    root, dlg = _build_add_dialog()
    try:
        dlg.name_var.set("测试关机任务")
        dlg.action_var.set("关机")
        monkeypatch.setattr(ts.messagebox, "askyesno", lambda *a, **k: True)
        dlg._ok()
        assert dlg.result is not None, "确认后应保存"
        assert dlg.result["action"] == "关机"
    finally:
        try:
            dlg.destroy()
        except Exception:
            pass
        root.destroy()


def test_non_dangerous_no_confirm(monkeypatch):
    """非危险动作（启动）：保存前不得弹二次确认。"""
    root, dlg = _build_add_dialog()
    try:
        dlg.name_var.set("普通启动任务")
        dlg.path_var.set(r"C:\Windows\notepad.exe")
        # 若误触发确认弹窗则直接失败（证明非危险动作不走确认分支）
        monkeypatch.setattr(
            ts.messagebox, "askyesno",
            lambda *a, **k: (_ for _ in ()).throw(AssertionError("非危险动作不应弹确认")),
        )
        dlg._ok()
        assert dlg.result is not None, "非危险动作应正常保存"
        assert dlg.result["action"] == "启动"
    finally:
        try:
            dlg.destroy()
        except Exception:
            pass
        root.destroy()


def test_dangerous_actions_hidden_from_dropdown():
    """关机/重启 已从动作类型下拉隐藏，用户无法经 UI 新建此类危险任务。"""
    assert "关机" not in TaskEditDialog.ACTIONS
    assert "重启" not in TaskEditDialog.ACTIONS
    # 可选项均为非危险动作
    assert set(TaskEditDialog.ACTIONS) == {"启动", "停止", "终止进程", "显示提醒"}
