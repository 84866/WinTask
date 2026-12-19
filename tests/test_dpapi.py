# -*- coding: utf-8 -*-
"""P2-7：DPAPI 解密失败可见提示。

覆盖：
- unprotect_email_password_safe 的返回语义（明文透传 / 跨机损坏返回 ok=False）。
- 真实 DPAPI 加解密往返（仅 Windows）。
- _load_config 检测到「本应可解密却失败」时置位 self._email_password_invalid。
- 非 Windows（预期无法解密）不误报失效。
- _surface_validation / _show_validation_popup 把邮件失效告知用户（pytest 下不弹窗）。
"""
import json

import pytest

import notifier as n
import task_scheduler as ts


# ---------- 纯函数 ----------

def test_safe_passthrough_non_dpapi():
    # 明文 / 空值应原样透传且 ok=True（不视为失效）
    assert n.unprotect_email_password_safe("") == ("", True)
    assert n.unprotect_email_password_safe(None) == (None, True)
    assert n.unprotect_email_password_safe("plainpass") == ("plainpass", True)


def test_safe_decrypt_failure_returns_ok_false(monkeypatch):
    # 形如 dpapi: 的密文但无法还原（跨机/主密钥变更）→ (", False)
    monkeypatch.setattr(n, "_DPAPI_AVAILABLE", True)
    monkeypatch.setattr(
        n, "_dpapi_decrypt",
        lambda b64: (_ for _ in ()).throw(RuntimeError("CryptUnprotectData failed")),
    )
    plain, ok = n.unprotect_email_password_safe("dpapi:DEADBEEF")
    assert plain == ""
    assert ok is False


def test_safe_roundtrip_on_windows(monkeypatch):
    if not ts._platform_has_win32():
        pytest.skip("非 Windows 跳过真实 DPAPI 往返")
    # 真实加密再安全解密应还原明文且 ok=True
    stored = n.protect_email_password("s3cr3t!")
    assert stored.startswith("dpapi:")
    plain, ok = n.unprotect_email_password_safe(stored)
    assert ok is True
    assert plain == "s3cr3t!"


# ---------- GUI 集成：加载时检测失效 ----------

def _write_config_with_email_blob(app, blob):
    cfg = {"tasks": [], "settings": {"email": {"password": blob}}}
    with open(ts.CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f)


def test_load_config_flags_invalid_dpapi(gui_app, monkeypatch):
    # 本应可解密（Windows）却失败 → 置位失效标志
    monkeypatch.setattr(n, "_dpapi_decrypt",
                        lambda b64: (_ for _ in ()).throw(RuntimeError("fail")))
    _write_config_with_email_blob(gui_app, "dpapi:BADBLOB")
    gui_app._load_config()
    assert gui_app._email_password_invalid is True


def test_load_config_no_false_alarm_on_non_windows(gui_app, monkeypatch):
    # 非 Windows 下 DPAPI 本就不可用，不应误报失效
    monkeypatch.setattr(ts, "_platform_has_win32", lambda: False)
    monkeypatch.setattr(n, "_dpapi_decrypt",
                        lambda b64: (_ for _ in ()).throw(RuntimeError("fail")))
    _write_config_with_email_blob(gui_app, "dpapi:BADBLOB")
    gui_app._load_config()
    assert gui_app._email_password_invalid is False


def test_surface_validation_status_includes_email(gui_app, monkeypatch):
    gui_app._email_password_invalid = True
    gui_app._task_errors = {}
    gui_app._surface_validation(popup=False)  # pytest 下不弹窗
    assert "SMTP 密码" in gui_app.status_var.get()


def test_show_validation_popup_mentions_email(gui_app, monkeypatch):
    captured = {}

    def fake_warn(title, message, **kw):
        captured["title"] = title
        captured["message"] = message

    monkeypatch.setattr(ts.messagebox, "showwarning", fake_warn)
    gui_app._email_password_invalid = True
    gui_app._task_errors = {}
    gui_app._show_validation_popup()
    assert "SMTP 密码解密失败" in captured.get("message", "")


def test_show_validation_popup_skips_when_clean(gui_app, monkeypatch):
    called = {"n": 0}

    def fake_warn(title, message, **kw):
        called["n"] += 1

    monkeypatch.setattr(ts.messagebox, "showwarning", fake_warn)
    gui_app._email_password_invalid = False
    gui_app._task_errors = {}
    gui_app._show_validation_popup()
    assert called["n"] == 0
