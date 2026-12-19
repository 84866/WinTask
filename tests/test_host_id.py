# -*- coding: utf-8 -*-
"""主机标识功能回归测试（构建修订 14）。

覆盖：
  - 三级取值链（环境变量 > 配置 host_id > 真实主机名 > 'host' 兜底）
  - IPv4 采集容错（无主机 / 回环地址返回空串）
  - 邮件注入三态（build_message 的 host_info=None / in_subject / in_body）
  - build_host_info 组装与来源判定
  - 配置键持久化（_load_config 缺省补齐）
  - 导出携带 host_id / host_note（换机迁移）
  - 导入默认不覆盖本机标识、勾选后覆盖
  - HostIdSettingsDialog 字段与落盘
"""
import json
import os

import pytest
import tkinter as tk

import task_scheduler as ts
from notifier import (
    EmailNotifier,
    build_host_info,
    local_ip_for,
    resolve_host_label,
)


# ---------------------------------------------------------------- 取值链

def test_resolve_label_prefers_env(monkeypatch):
    monkeypatch.setenv("WINTASK_HOST_ID", "ENV-HOST")
    assert resolve_host_label({"host_id": "CFG-HOST"}) == "ENV-HOST"


def test_resolve_label_prefers_config_over_hostname(monkeypatch):
    monkeypatch.delenv("WINTASK_HOST_ID", raising=False)
    assert resolve_host_label({"host_id": "CFG-HOST"}) == "CFG-HOST"


def test_resolve_label_falls_back_to_hostname(monkeypatch):
    monkeypatch.delenv("WINTASK_HOST_ID", raising=False)
    monkeypatch.setattr(ts.socket, "gethostname", lambda: "REALPC")
    assert resolve_host_label({}) == "REALPC"


def test_resolve_label_falls_back_to_host_when_empty(monkeypatch):
    monkeypatch.delenv("WINTASK_HOST_ID", raising=False)
    monkeypatch.setattr(ts.socket, "gethostname", lambda: "")
    assert resolve_host_label({}) == "host"


def test_resolve_host_id_mirrors_chain(monkeypatch):
    """task_scheduler._resolve_host_id 与 notifier.resolve_host_label 取值一致。"""
    monkeypatch.setenv("WINTASK_HOST_ID", "ENV-HOST")
    assert ts._resolve_host_id({"host_id": "CFG-HOST"}) == "ENV-HOST"
    monkeypatch.delenv("WINTASK_HOST_ID", raising=False)
    monkeypatch.setattr(ts.socket, "gethostname", lambda: "REALPC")
    assert ts._resolve_host_id({"host_id": ""}) == "REALPC"


# ---------------------------------------------------------------- IPv4 采集

def test_local_ip_for_none_host_returns_empty(monkeypatch):
    assert local_ip_for(None) == ""
    assert local_ip_for("") == ""


def test_local_ip_for_loopback_returns_empty(monkeypatch):
    """取得回环地址（127.*）时返回空串，绝不显示 127.0.0.1 误导排查。"""
    class _Sock:
        def __init__(self, *a, **k):
            pass
        def settimeout(self, *a, **k):
            pass
        def connect(self, *a, **k):
            pass
        def getsockname(self):
            return ("127.0.0.1", 1234)
        def close(self):
            pass
    monkeypatch.setattr(ts.socket, "socket", _Sock)
    assert local_ip_for("smtp.example.com", 25) == ""


def test_local_ip_for_real_address_returned(monkeypatch):
    class _Sock:
        def __init__(self, *a, **k):
            pass
        def settimeout(self, *a, **k):
            pass
        def connect(self, *a, **k):
            pass
        def getsockname(self):
            return ("10.20.30.40", 55555)
        def close(self):
            pass
    monkeypatch.setattr(ts.socket, "socket", _Sock)
    assert local_ip_for("smtp.example.com", 25) == "10.20.30.40"


# ---------------------------------------------------------------- 邮件注入三态

def _sample_task():
    return {"name": "备份", "action": "备份数据库", "notify_email": True}


def test_build_message_no_host_info_old_format():
    """host_info=None 必须保持旧格式（向后兼容既有测试）。"""
    subj, body = EmailNotifier.build_message(_sample_task(), "start", True, "")
    assert subj == "[WinTask] 任务「备份」开始执行"
    assert "计算机：" in body
    # 旧格式不应出现【标识】前缀
    assert "【" not in subj


def test_build_message_subject_prefix_when_enabled():
    hi = {"label": "SRV-01", "host": "PC", "ip": "", "note": "",
          "in_subject": True, "in_body": False}
    subj, body = EmailNotifier.build_message(_sample_task(), "complete", True, "ok", hi)
    assert subj == "【SRV-01】任务「备份」执行成功"
    # 关闭正文来源块时退化为旧的「计算机：」行
    assert "计算机：" in body
    assert "主机标识：" not in body


def test_build_message_subject_no_prefix_when_disabled():
    hi = {"label": "SRV-01", "host": "PC", "ip": "", "note": "",
          "in_subject": False, "in_body": False}
    subj, _ = EmailNotifier.build_message(_sample_task(), "complete", True, "ok", hi)
    assert subj == "[WinTask] 任务「备份」执行成功"


def test_build_message_subject_no_prefix_when_empty_label():
    hi = {"label": "", "host": "PC", "ip": "", "note": "",
          "in_subject": True, "in_body": False}
    subj, _ = EmailNotifier.build_message(_sample_task(), "complete", True, "ok", hi)
    assert subj == "[WinTask] 任务「备份」执行成功"


def test_build_message_body_source_block_when_enabled():
    hi = {"label": "SRV-01", "host": "PC", "ip": "10.0.0.5", "note": "机房A",
          "in_subject": False, "in_body": True}
    _, body = EmailNotifier.build_message(_sample_task(), "complete", True, "ok", hi)
    assert "主机标识：SRV-01" in body
    assert "计算机：PC" in body
    assert "IP 地址：10.0.0.5" in body
    assert "位置：机房A" in body


def test_build_message_body_source_block_omits_empty_fields():
    hi = {"label": "SRV-01", "host": "PC", "ip": "", "note": "",
          "in_subject": False, "in_body": True}
    _, body = EmailNotifier.build_message(_sample_task(), "complete", True, "ok", hi)
    assert "主机标识：SRV-01" in body
    assert "IP 地址：" not in body
    assert "位置：" not in body


# ---------------------------------------------------------------- build_host_info

def test_build_host_info_source_env(monkeypatch):
    monkeypatch.setenv("WINTASK_HOST_ID", "ENV-HOST")
    hi = build_host_info({"host_id": "CFG", "email": {}}, smtp_host="smtp.x", smtp_port=25)
    assert hi["label"] == "ENV-HOST"
    assert hi["source"] == "环境变量"
    # 开关默认开
    assert hi["in_subject"] is True and hi["in_body"] is True


def test_build_host_info_source_config(monkeypatch):
    monkeypatch.delenv("WINTASK_HOST_ID", raising=False)
    hi = build_host_info({"host_id": "CFG", "email": {}}, smtp_host="smtp.x", smtp_port=25)
    assert hi["source"] == "配置文件"
    assert hi["label"] == "CFG"


def test_build_host_info_respects_toggles(monkeypatch):
    monkeypatch.delenv("WINTASK_HOST_ID", raising=False)
    hi = build_host_info(
        {"host_id": "CFG", "email": {"host_in_subject": False, "host_in_body": False}},
        smtp_host="smtp.x")
    assert hi["in_subject"] is False and hi["in_body"] is False


# ---------------------------------------------------------------- 配置键持久化

def test_load_config_defaults_host_id_keys(gui_app):
    """_load_config 必须为老配置（缺 host_id 等键）补齐缺省，避免 KeyError。"""
    # 写一个缺新键的老配置，模拟升级前的文件
    cfg_path = ts.CONFIG_FILE
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump({"tasks": [], "settings": {"log_retention_days": 30}}, f)
    gui_app._load_config()
    assert gui_app.settings.get("host_id") == ""
    assert gui_app.settings.get("host_note") == ""
    assert gui_app.settings["email"]["host_in_subject"] is True
    assert gui_app.settings["email"]["host_in_body"] is True


def test_export_carries_host_id_and_note(gui_app):
    gui_app.settings = {"host_id": "SRV-01", "host_note": "机房A",
                        "log_retention_days": 30, "autostart": True}
    payload = gui_app._build_export_payload(ts.EXPORT_SCOPE_ALL, False)
    settings = payload.get("settings", {})
    assert settings.get("host_id") == "SRV-01"
    assert settings.get("host_note") == "机房A"
    # 自启等纯本机属性仍不导出
    assert "autostart" not in settings


# ---------------------------------------------------------------- 导入覆盖策略

class _HostIdStubDialog:
    """可调结果的导入对话框替身，专门验证 host_id 覆盖分支。"""

    result = {"import_tasks": False, "import_settings": False,
              "import_email": False, "import_host_id": False}

    def __init__(self, *args, **kwargs):
        pass


def _import_from(monkeypatch, app, path):
    monkeypatch.setattr(ts.filedialog, "askopenfilename", lambda **kw: str(path))
    monkeypatch.setattr(ts, "ImportConfigDialog", _HostIdStubDialog)
    monkeypatch.setattr(app.root, "wait_window", lambda *a, **k: None, raising=False)
    app._import_config()


def test_import_does_not_overwrite_host_id_by_default(gui_app, tmp_path, monkeypatch):
    """默认（未勾选）导入不应改动本机主机标识。"""
    gui_app.settings = {"host_id": "LOCAL", "host_note": "本机"}
    file_data = {
        "_meta": {"schema": ts.EXPORT_SCHEMA_VERSION, "host_id": "FROM-FILE"},
        "tasks": [],
        "settings": {"host_id": "FROM-FILE", "host_note": "远端",
                     "log_retention_days": 30},
    }
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps(file_data), encoding="utf-8")
    _HostIdStubDialog.result = {"import_tasks": False, "import_settings": False,
                                "import_email": False, "import_host_id": False}
    _import_from(monkeypatch, gui_app, p)
    assert gui_app.settings["host_id"] == "LOCAL"
    assert gui_app.settings["host_note"] == "本机"


def test_import_overwrites_host_id_when_checked(gui_app, tmp_path, monkeypatch):
    """显式勾选「同时导入主机标识」后，来源机器的标识写入本机。"""
    gui_app.settings = {"host_id": "LOCAL", "host_note": "本机"}
    file_data = {
        "_meta": {"schema": ts.EXPORT_SCHEMA_VERSION, "host_id": "FROM-FILE"},
        "tasks": [],
        "settings": {"host_id": "FROM-FILE", "host_note": "远端",
                     "log_retention_days": 30},
    }
    p = tmp_path / "cfg.json"
    p.write_text(json.dumps(file_data), encoding="utf-8")
    _HostIdStubDialog.result = {"import_tasks": False, "import_settings": False,
                                "import_email": False, "import_host_id": True}
    _import_from(monkeypatch, gui_app, p)
    assert gui_app.settings["host_id"] == "FROM-FILE"
    assert gui_app.settings["host_note"] == "远端"


# ---------------------------------------------------------------- 设置对话框

def test_host_id_settings_dialog_fields_exist(tk_root, monkeypatch):
    monkeypatch.delenv("WINTASK_HOST_ID", raising=False)
    settings = {"host_id": "", "host_note": "",
                "email": {"host_in_subject": True, "host_in_body": True}}
    dlg = ts.HostIdSettingsDialog(tk_root, settings, palette=dict(ts.UI))
    try:
        dlg.update_idletasks()
        assert isinstance(dlg.host_id_var, tk.StringVar)
        assert isinstance(dlg.host_note_var, tk.StringVar)
        assert dlg.subject_var.get() is True
        assert dlg.body_var.get() is True
        # 无环境变量时，当前标识回退到真实主机名
        assert dlg._current_label() == ts.socket.gethostname()
    finally:
        dlg.destroy()


def test_host_id_settings_dialog_env_disables_input(tk_root, monkeypatch):
    monkeypatch.setenv("WINTASK_HOST_ID", "ENV-HOST")
    settings = {"host_id": "CFG", "host_note": "",
                "email": {"host_in_subject": True, "host_in_body": True}}
    dlg = ts.HostIdSettingsDialog(tk_root, settings, palette=dict(ts.UI))
    try:
        dlg.update_idletasks()
        # 环境变量生效时当前标识以环境为准
        assert dlg._current_label() == "ENV-HOST"
        # 预览主题应带【ENV-HOST】前缀
        assert "【ENV-HOST】" in dlg.subject_preview.cget("text")
    finally:
        dlg.destroy()


def test_host_id_settings_dialog_ok_writes_settings(tk_root, monkeypatch):
    monkeypatch.delenv("WINTASK_HOST_ID", raising=False)
    settings = {"host_id": "", "host_note": "", "email": {}}
    dlg = ts.HostIdSettingsDialog(tk_root, settings, palette=dict(ts.UI))
    try:
        dlg.update_idletasks()
        dlg.host_id_var.set("SRV-NEW")
        dlg.host_note_var.set("新机房")
        dlg.subject_var.set(False)
        dlg.body_var.set(False)
        dlg._ok()
        assert settings["host_id"] == "SRV-NEW"
        assert settings["host_note"] == "新机房"
        assert settings["email"]["host_in_subject"] is False
        assert settings["email"]["host_in_body"] is False
    finally:
        if dlg.winfo_exists():
            dlg.destroy()
