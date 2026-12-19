"""导出配置对话框的默认口径（V1.0.50 构建修订 55）。

用户现场诉求：整机搬迁时每次都手动把「导出内容」改成「全部（含邮件配置）」、
再打开「同时导出 SMTP 密码」，太啰嗦。修订 55 把这两项调成默认：

  - 导出范围默认 ``EXPORT_SCOPE_ALL``（全部，含邮件配置）
  - SMTP 密码开关默认**开启**，且打开即显示明文警示条
  - 两项都不写回配置（每次打开仍是这个默认，用户的临时改动不外溢）
  - 「密码开关只在『全部』档可用、离开自动关闭」这条联动规则保持不变

本文件用源码静态断言 + 真实 Tk 对话框两条腿走路：前者保证「默认值没被改回去」
（不依赖 Tcl 也能跑），后者验证联动与警示条真的按预期渲染。
"""
import inspect

import pytest

import task_scheduler as ts
from theme import UI


# ---------------------------------------------------------------- 源码静态断言

def test_dialog_signature_defaults_to_all_scope():
    """签名默认必须是「全部」，不是「任务 + 应用设置」。"""
    sig = inspect.signature(ts.ExportConfigDialog.__init__)
    assert sig.parameters["default_scope"].default == ts.EXPORT_SCOPE_ALL


def test_password_toggle_defaults_on_in_source():
    """密码开关的 BooleanVar 初值必须跟随范围（默认「全部」→ 开）。"""
    src = inspect.getsource(ts.ExportConfigDialog.__init__)
    assert "password_var = tk.BooleanVar(value=(default_scope == EXPORT_SCOPE_ALL))" in src


def test_password_copy_says_default_on():
    """开关说明文案要写「默认开启」，不能再写「每次导出都默认关闭」。"""
    src = inspect.getsource(ts.ExportConfigDialog)
    assert "每次导出都默认开启" in src
    assert "每次导出都默认关闭" not in src


def test_scope_all_keeps_mail_wording():
    """「全部」这一档仍要说明含 SMTP 服务器等信息，避免默认档看不清含什么。"""
    src = inspect.getsource(ts.ExportConfigDialog)
    assert "全部（含邮件配置）" in src
    assert "SMTP 服务器、端口、账号、收件人" in src


# ---------------------------------------------------------------- 真实 Tk 行为

def test_dialog_opens_with_all_scope_and_password_on(tk_root):
    dlg = ts.ExportConfigDialog(tk_root, {"host_id": "H"}, 3, palette=dict(UI))
    try:
        dlg.update_idletasks()
        assert dlg.scope_var.get() == ts.EXPORT_SCOPE_ALL
        assert dlg.password_var.get() is True
        assert dlg.password_sw.get_state() == "normal", "「全部」档下开关应可用"
        assert dlg.warn_banner.winfo_manager(), "默认开启时应直接显示明文警示条"
    finally:
        dlg.destroy()


def test_dialog_default_ok_payload_carries_password(tk_root):
    """直接点「导出」时，include_password 必须为 True。"""
    dlg = ts.ExportConfigDialog(tk_root, {"host_id": "H"}, 3, palette=dict(UI))
    try:
        dlg.update_idletasks()
        dlg._ok()
        assert dlg.result["scope"] == ts.EXPORT_SCOPE_ALL
        assert dlg.result["include_password"] is True
    finally:
        dlg.destroy()


def test_leaving_all_scope_still_auto_disables_password(tk_root):
    """默认开启不能破坏既有联动：切到「仅任务」自动关掉开关并隐藏警示条。"""
    dlg = ts.ExportConfigDialog(tk_root, {"host_id": "H"}, 3, palette=dict(UI))
    try:
        dlg.update_idletasks()
        dlg.scope_var.set(ts.EXPORT_SCOPE_TASKS)
        dlg.update_idletasks()
        assert dlg.password_var.get() is False
        assert dlg.password_sw.get_state() == "disabled"
        assert not dlg.warn_banner.winfo_manager()
    finally:
        dlg.destroy()


def test_default_scope_can_still_be_overridden(tk_root):
    """调用方显式传 default_scope 时仍应生效（保留可配置性）。"""
    dlg = ts.ExportConfigDialog(tk_root, {"host_id": "H"}, 3, palette=dict(UI),
                                default_scope=ts.EXPORT_SCOPE_TASKS)
    try:
        dlg.update_idletasks()
        assert dlg.scope_var.get() == ts.EXPORT_SCOPE_TASKS
        # 非「全部」档下开关应被联动关掉
        assert dlg.password_var.get() is False
        assert dlg.password_sw.get_state() == "disabled"
    finally:
        dlg.destroy()


def test_defaults_do_not_leak_into_settings(tk_root):
    """默认值只是界面初值，不得写回 settings（下次打开仍是同一默认）。"""
    settings = {"host_id": "H", "log_retention_days": 90}
    dlg = ts.ExportConfigDialog(tk_root, settings, 3, palette=dict(UI))
    try:
        dlg.update_idletasks()
        dlg._ok()
    finally:
        dlg.destroy()
    assert "include_password" not in settings
    assert "export_scope" not in settings
    assert settings == {"host_id": "H", "log_retention_days": 90}


@pytest.mark.parametrize("scope", [ts.EXPORT_SCOPE_TASKS, ts.EXPORT_SCOPE_SETTINGS])
def test_non_all_scopes_never_carry_password(tk_root, scope):
    dlg = ts.ExportConfigDialog(tk_root, {"host_id": "H"}, 3, palette=dict(UI),
                                default_scope=scope)
    try:
        dlg.update_idletasks()
        dlg._ok()
        assert dlg.result["include_password"] is False
    finally:
        dlg.destroy()
