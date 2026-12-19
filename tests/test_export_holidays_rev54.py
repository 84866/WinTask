# -*- coding: utf-8 -*-
"""修订 54 回归：节假日日历等应用设置必须随「导出 / 导入配置」走。

报障：节假日设置对话框里编辑的日历，导出的配置文件里没有；从别处导入配置后
节假日也不恢复。

根因（两侧同一个病）：导出端 ``_build_export_payload`` 硬编码 4 项白名单
（log_retention_days / theme / host_id / host_note），导入端 ``_import_config``
硬编码 2 项白名单——节假日日历 ``settings["holidays"]``、调休工作日、回溯补跑
天数、分组全被漏在外面，属**静默丢弃**（导入日志照写「含设置=True」）。

修复：导出与导入共用一套「排除法」口径 ``settings_for_export``——除本机属性
（MACHINE_LOCAL_SETTING_KEYS）、邮件配置（按 scope / 密码策略单独处理）、
"_" 前缀内部键外，所有设置一律随配置走。
"""
import datetime as _dt
import inspect

import pytest

import scheduler_core as core
import task_scheduler as ts


HOLIDAYS = ["20260101,20260103", "20261001,20261007"]


# ---------------------------------------------------------------- 口径

def test_settings_for_export_keeps_user_settings():
    """排除法口径：用户设置全部保留，本机属性 / 邮件 / 内部键剔除。"""
    src = {
        "log_retention_days": 30,
        "catchup_backlog_days": 7,
        "theme": "dark",
        "host_id": "SRV-01",
        "host_note": "机房A",
        "holidays": HOLIDAYS,
        "workdays_makeup": ["20260104"],
        "groups": ["行情", "结算"],
        "group_mode": "grouped",
        "email": {"smtp_host": "h"},
        "autostart": True,
        "last_export_dir": r"D:\x",
        "last_import_dir": r"D:\y",
        "_runtime_flag": 1,
    }
    got = ts.settings_for_export(src)
    for key in ("log_retention_days", "catchup_backlog_days", "theme",
                "host_id", "host_note", "holidays", "workdays_makeup",
                "groups", "group_mode"):
        assert key in got, f"{key} 被漏掉了"
    assert got["holidays"] == HOLIDAYS
    for key in ("autostart", "last_export_dir", "last_import_dir",
                "email", "_runtime_flag"):
        assert key not in got, f"{key} 不该随配置外带"


def test_settings_for_export_tolerates_bad_input():
    assert ts.settings_for_export(None) == {}
    assert ts.settings_for_export("oops") == {}
    assert ts.settings_for_export({}) == {}


def test_no_hardcoded_whitelist_left_in_source():
    """守卫：导出 / 导入都不该再出现硬编码设置白名单（防止回归）。"""
    src = inspect.getsource(ts)
    assert 'for key in ("log_retention_days", "theme", "host_id", "host_note")' not in src, \
        "导出端又回到了 4 项白名单"
    assert 'for key in ("log_retention_days", "theme")' not in src, \
        "导入端又回到了 2 项白名单"
    assert "settings_for_export(self.settings)" in src, "导出端应改用统一口径"
    assert "settings_for_export(new_settings)" in src, "导入端应改用统一口径"


# ---------------------------------------------------------------- 导出

def test_export_payload_carries_holidays(gui_app):
    """报障主场景：导出文件必须带节假日日历（两个带设置的 scope 都要）。"""
    gui_app.settings = {"log_retention_days": 30, "holidays": HOLIDAYS,
                        "workdays_makeup": ["20260104"], "autostart": True}
    gui_app.tasks = [{"id": 1, "name": "T"}]
    for scope in (ts.EXPORT_SCOPE_SETTINGS, ts.EXPORT_SCOPE_ALL):
        settings = gui_app._build_export_payload(scope, False)["settings"]
        assert settings.get("holidays") == HOLIDAYS, f"scope={scope} 导出文件缺节假日日历"
        assert settings.get("workdays_makeup") == ["20260104"]
        assert "autostart" not in settings, "本机属性仍不该外带"


def test_export_payload_includes_groups_and_backlog(gui_app):
    """同类漏项一并回归：分组与回溯补跑天数也不能再漏。"""
    gui_app.settings = {"groups": ["行情"], "group_mode": "grouped",
                        "catchup_backlog_days": 15}
    settings = gui_app._build_export_payload(ts.EXPORT_SCOPE_SETTINGS, False)["settings"]
    assert settings.get("groups") == ["行情"]
    assert settings.get("group_mode") == "grouped"
    assert settings.get("catchup_backlog_days") == 15


# ---------------------------------------------------------------- 导入

def test_apply_imported_settings_writes_holidays_and_refreshes_kernel(gui_app):
    """导入端：节假日写进设置，并且即时注入调度内核（无需重启）。"""
    core.set_holiday_calendar([], [])
    gui_app.settings = {}
    applied = gui_app._apply_imported_settings({"holidays": HOLIDAYS})
    try:
        assert gui_app.settings["holidays"] == HOLIDAYS
        assert "holidays" in applied
        assert core._is_holiday(_dt.date(2026, 1, 1)) is True, "导入后内核未生效"
        assert core._is_holiday(_dt.date(2026, 1, 8)) is False
    finally:
        core.set_holiday_calendar([], [])   # 还原全局状态，避免串扰其他用例


def test_apply_imported_settings_rejects_machine_local_and_email(gui_app):
    """手工构造的文件不能借导入塞本机属性 / 邮件配置。"""
    gui_app.settings = {"host_id": "SRV-01"}
    applied = gui_app._apply_imported_settings(
        {"autostart": True, "last_export_dir": r"D:\x", "last_import_dir": r"D:\y",
         "email": {"smtp_host": "evil"}, "_x": 1})
    assert applied == {}, f"本机属性 / 邮件不该被导入：{applied}"
    assert "autostart" not in gui_app.settings
    assert "email" not in gui_app.settings


def test_apply_imported_settings_leaves_host_id_to_optin(gui_app):
    """主机标识有独立勾选项（默认不覆盖本机），不能混进「应用设置」的通吃合并。

    否则 A 机配置分发到 B 机会把 B 机的名字改掉——这是构建修订 14 明确的设计。
    """
    gui_app.settings = {"host_id": "LOCAL-HOST", "host_note": "本机"}
    applied = gui_app._apply_imported_settings(
        {"host_id": "FOREIGN-HOST", "host_note": "外机", "holidays": HOLIDAYS})
    try:
        assert "host_id" not in applied and "host_note" not in applied
        assert gui_app.settings["host_id"] == "LOCAL-HOST"
        assert gui_app.settings["host_note"] == "本机"
        assert gui_app.settings["holidays"] == HOLIDAYS, "同一批里其它设置仍要正常导入"
    finally:
        core.set_holiday_calendar([], [])


def test_apply_imported_settings_syncs_backlog_days(gui_app):
    """回溯补跑天数导入后要同步给调度线程，否则要重启才生效。"""
    class _Exec:
        _backlog_days = 7

    gui_app.settings = {}
    gui_app.executor = _Exec()
    gui_app._apply_imported_settings({"catchup_backlog_days": 15})
    assert gui_app.settings["catchup_backlog_days"] == 15
    assert gui_app.executor._backlog_days == 15


def test_apply_imported_settings_syncs_group_mode(gui_app):
    gui_app.settings = {}
    gui_app._apply_imported_settings({"group_mode": "grouped"})
    assert gui_app.settings["group_mode"] == "grouped"
    assert gui_app.group_mode == "grouped"


def test_apply_imported_settings_noop_on_empty(gui_app):
    gui_app.settings = {"log_retention_days": 90}
    assert gui_app._apply_imported_settings({}) == {}
    assert gui_app.settings == {"log_retention_days": 90}


# ---------------------------------------------------------------- 对话框文案

def test_import_dialog_copy_mentions_holiday_calendar():
    """「应用设置」这一行要说清含节假日日历，否则用户以为它不在范围内。"""
    src = inspect.getsource(ts.ImportConfigDialog)
    assert "节假日日历" in src


def test_export_dialog_copy_mentions_holiday_calendar():
    src = inspect.getsource(ts.ExportConfigDialog)
    assert "节假日日历" in src
