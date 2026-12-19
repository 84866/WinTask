"""导出/导入配置的命名规则与覆盖策略（V1.0.27 构建修订 10 / 11）。

覆盖用户验收清单里的硬性要求：
  - 默认文件名带日期时间（精确到秒）、带主机标识
  - 非法字符 / 保留设备名 / 超长 / 空值 的清洗
  - 机器属性（开机自启、目录记忆）永不写入导出文件；主机标识自构建修订 14 起
    随导出携带、但导入时默认不覆盖（勾选「同时导入主机标识」才覆盖）
  - SMTP 密码默认导出范围=「全部」且开关默认开启（修订 55）；未勾选时
    ``password`` 键【不存在】而不是空串
  - 旧版文件（无 ``_meta``）仍可导入；结构版本过新时中止
  - 默认导出目录 = 程序运行目录下的「导出」文件夹（修订 11）
"""
import json
import os
import re

import pytest

import task_scheduler as ts
from theme import UI

# ---------------------------------------------------------------- 测试替身

class _FixedClock:
    """把 ts.datetime 换成一个固定时刻的假时钟，用于确定性地验证时间戳。"""

    def __init__(self, stamp):
        self._stamp = stamp

    def now(self):
        return self

    def strftime(self, _fmt):
        return self._stamp


class _StubImportDialog:
    """替身：绕过真实的导入对话框，直接给出勾选结果。"""

    result = {"import_tasks": True, "import_settings": True, "import_email": False}

    def __init__(self, *args, **kwargs):
        pass


class _StubExportDialog:
    """替身：绕过真实的导出对话框，直接给出导出范围与文件名。"""

    def __init__(self, *args, **kwargs):
        self.filename = ts._default_export_filename({"host_id": "STUB-01"})
        self.result = {"scope": ts.EXPORT_SCOPE_SETTINGS, "include_password": False,
                       "filename": self.filename, "directory": ""}


def _import_from(monkeypatch, app, path):
    """把 _import_config 的文件选择与对话框都换成替身，然后执行导入。"""
    monkeypatch.setattr(ts.filedialog, "askopenfilename", lambda **kw: str(path))
    monkeypatch.setattr(ts, "ImportConfigDialog", _StubImportDialog)
    monkeypatch.setattr(app.root, "wait_window", lambda *a, **k: None, raising=False)
    app._import_config()


# ---------------------------------------------------------------- 文件名格式

def test_default_filename_has_second_precision_datetime():
    """默认文件名必须带日期与「时分秒」，且能被人一眼读懂。"""
    name = ts._default_export_filename({"host_id": "SRV-QUOTE-01"})
    assert re.fullmatch(
        r"WinTask_配置_SRV-QUOTE-01_\d{4}-\d{2}-\d{2}_\d{6}\.json", name
    ), f"文件名格式不符: {name}"


def test_default_filename_contains_today(monkeypatch):
    monkeypatch.setattr(ts, "datetime", _FixedClock("2026-09-17_140233"))
    name = ts._default_export_filename({"host_id": ""})
    assert "2026-09-17_140233" in name, f"未使用当前日期时间: {name}"


def test_stamp_changes_within_same_minute(monkeypatch):
    """同一分钟内两次导出必须得到不同文件名（到秒，避开系统加 (1) 的后缀）。"""
    monkeypatch.setattr(ts, "datetime", _FixedClock("2026-09-17_140233"))
    first = ts._default_export_filename({"host_id": "H"})
    monkeypatch.setattr(ts, "datetime", _FixedClock("2026-09-17_140258"))
    second = ts._default_export_filename({"host_id": "H"})
    assert first != second, "同一分钟内的两次导出撞名了"


def test_filename_length_is_bounded():
    name = ts._default_export_filename({"host_id": "X" * 500})
    assert len(name) < 120, f"文件名过长: {len(name)}"


# ---------------------------------------------------------------- 清洗规则

@pytest.mark.parametrize("bad", ["\\", "/", ":", "*", "?", '"', "<", ">", "|"])
def test_illegal_windows_chars_replaced(bad):
    """9 个 Windows 非法文件名字符都必须被替换掉，否则「另存为」会直接报错。"""
    got = ts._sanitize_filename_part(f"SRV{bad}01")
    assert bad not in got, f"{bad!r} 未被清洗: {got!r}"


def test_control_chars_replaced():
    assert "\t" not in ts._sanitize_filename_part("a\tb")


@pytest.mark.parametrize("reserved", ["CON", "PRN", "AUX", "NUL", "COM1", "COM9", "LPT1"])
def test_reserved_device_names_suffixed(reserved):
    """恰好等于保留设备名时无法创建文件，必须加后缀。"""
    got = ts._sanitize_filename_part(reserved)
    assert got.upper() != reserved, f"{reserved} 未加后缀: {got!r}"


def test_reserved_name_is_case_insensitive():
    assert ts._sanitize_filename_part("con").upper() != "CON"


def test_strips_leading_trailing_dots_and_underscores():
    assert ts._sanitize_filename_part("..name..") == "name"
    assert ts._sanitize_filename_part("__name__") == "name"
    assert ts._sanitize_filename_part("-name-") == "name"


def test_collapses_repeated_dashes():
    assert ts._sanitize_filename_part("a---b") == "a-b"


def test_truncates_overlong_host_id():
    got = ts._sanitize_filename_part("Y" * 300)
    assert len(got) <= ts.HOST_ID_MAX_LEN, f"未截断: {len(got)}"


@pytest.mark.parametrize("blank", ["", "   ", "\t", "__", " .- "])
def test_blank_host_id_falls_back(blank):
    """清洗后为空必须兜底，否则会出现 `_配置__2026-...` 这种空段文件名。"""
    assert ts._sanitize_filename_part(blank) == ts.HOST_ID_FALLBACK


def test_host_id_fallback_chain_is_never_empty(monkeypatch):
    """三级取值的末级兜底：配置为空且主机名取不到时，仍不能是空串。"""
    monkeypatch.delenv(ts.HOST_ID_ENV, raising=False)
    monkeypatch.setattr(ts.socket, "gethostname", lambda: "")
    assert ts._resolve_host_id({}) == ts.HOST_ID_FALLBACK


def test_host_id_prefers_env_then_config(monkeypatch):
    monkeypatch.setenv(ts.HOST_ID_ENV, "ENV-01")
    assert ts._resolve_host_id({"host_id": "CFG-01"}) == "ENV-01"
    monkeypatch.delenv(ts.HOST_ID_ENV, raising=False)
    assert ts._resolve_host_id({"host_id": "CFG-01"}) == "CFG-01"


def test_filename_never_contains_empty_segment(monkeypatch):
    monkeypatch.setattr(ts.socket, "gethostname", lambda: "")
    monkeypatch.delenv(ts.HOST_ID_ENV, raising=False)
    name = ts._default_export_filename({})
    assert "__" not in name, f"文件名出现空段: {name}"


def test_preview_parts_match_filename():
    """预览分段与实际文件名必须来自同一份取值（否则会出现「看到的名字 ≠ 存下的名字」）。"""
    name, parts = ts._export_filename_parts({"host_id": "SRV-01"})
    assert "".join(text for text, _ in parts) == name


# ---------------------------------------------------------------- 导出内容

def test_export_payload_task_scope_has_no_settings(gui_app):
    gui_app.settings = {"host_id": "SRV-01", "log_retention_days": 30}
    gui_app.tasks = [{"id": 1, "name": "T", "time": "08:00"}]
    payload = gui_app._build_export_payload(ts.EXPORT_SCOPE_TASKS, False)
    assert "settings" not in payload
    assert payload["tasks"] == gui_app.tasks


def test_export_payload_meta_records_source(gui_app):
    gui_app.settings = {"host_id": "SRV-QUOTE-01"}
    gui_app.tasks = [{"id": 1}, {"id": 2}]
    meta = gui_app._build_export_payload(ts.EXPORT_SCOPE_TASKS, False)["_meta"]
    assert meta["host_id"] == "SRV-QUOTE-01"
    assert meta["task_count"] == 2
    assert meta["app_version"] == ts.APP_VERSION
    assert meta["schema"] == ts.EXPORT_SCHEMA_VERSION
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", meta["exported_at"])


@pytest.mark.parametrize("key", ["autostart", "last_export_dir", "last_import_dir"])
def test_machine_local_settings_never_exported(gui_app, key):
    """真正「仅本机」的属性（自启 / 目录记忆）不能写进要分发的文件里。

    注意：host_id / host_note 自构建修订 14 起改为「随导出携带、导入默认不覆盖」，
    因此不再属于这里的永不导出清单——见 test_host_id_and_note_exported_with_settings。
    """
    gui_app.settings = {"host_id": "SRV-01", "host_note": "机房A",
                        "autostart": True,
                        "last_export_dir": r"D:\x", "last_import_dir": r"D:\y",
                        "log_retention_days": 30}
    for scope in (ts.EXPORT_SCOPE_SETTINGS, ts.EXPORT_SCOPE_ALL):
        payload = gui_app._build_export_payload(scope, True)
        assert key not in payload.get("settings", {}), f"{key} 被写进了导出文件"


def test_host_id_and_note_exported_with_settings(gui_app):
    """构建修订 14：host_id / host_note 随配置导出（换机搬迁时标识跟着走）。"""
    gui_app.settings = {"host_id": "SRV-01", "host_note": "机房A",
                        "log_retention_days": 30, "autostart": True}
    for scope in (ts.EXPORT_SCOPE_SETTINGS, ts.EXPORT_SCOPE_ALL):
        payload = gui_app._build_export_payload(scope, True)
        settings = payload.get("settings", {})
        assert settings.get("host_id") == "SRV-01"
        assert settings.get("host_note") == "机房A"
        # 自启等纯本机属性仍不导出
        assert "autostart" not in settings


def test_password_key_absent_when_not_opted_in(gui_app):
    """未勾选时整个 password 键都不存在——写成空串会在导入端清空目标机密码。"""
    gui_app.settings = {"email": {"smtp_host": "h", "password": "secret"}}
    payload = gui_app._build_export_payload(ts.EXPORT_SCOPE_ALL, False)
    assert "password" not in payload["settings"]["email"]
    assert payload["_meta"]["has_password"] is False


def test_password_included_only_when_opted_in(gui_app):
    gui_app.settings = {"email": {"smtp_host": "h", "password": "secret"}}
    payload = gui_app._build_export_payload(ts.EXPORT_SCOPE_ALL, True)
    assert payload["settings"]["email"]["password"] == "secret"
    assert payload["_meta"]["has_password"] is True


def test_settings_scope_excludes_email(gui_app):
    gui_app.settings = {"log_retention_days": 7, "email": {"smtp_host": "h"}}
    payload = gui_app._build_export_payload(ts.EXPORT_SCOPE_SETTINGS, False)
    assert payload["settings"]["log_retention_days"] == 7
    assert "email" not in payload["settings"]


def test_export_all_tasks_even_when_filtered(gui_app):
    """按筛选导出会让交接文件缺任务，因此导出始终是全量。"""
    gui_app.settings = {}
    gui_app.tasks = [{"id": i, "name": f"T{i}", "repeat": "once", "enabled": i % 2 == 0}
                     for i in range(1, 6)]
    gui_app.filter_mode = "enabled"
    payload = gui_app._build_export_payload(ts.EXPORT_SCOPE_TASKS, False)
    assert len(payload["tasks"]) == 5


# ---------------------------------------------------------------- 目录记忆

def test_dir_falls_back_when_remembered_dir_missing(gui_app, tmp_path):
    gui_app.settings = {"last_export_dir": str(tmp_path / "已于事无补")}
    got = gui_app._dir_with_fallback("last_export_dir")
    assert got and got != gui_app.settings["last_export_dir"], "失效目录未回落"


def test_dir_uses_remembered_dir_when_present(gui_app, tmp_path):
    gui_app.settings = {"last_export_dir": str(tmp_path)}
    assert gui_app._dir_with_fallback("last_export_dir") == str(tmp_path)


def test_remember_dir_records_parent(gui_app, tmp_path):
    gui_app.settings = {}
    gui_app._remember_dir("last_export_dir", str(tmp_path / "a.json"))
    assert gui_app.settings["last_export_dir"] == str(tmp_path)


def test_default_dir_is_program_export_folder(gui_app, monkeypatch, tmp_path):
    """构建修订 11：默认导出目录 = 程序运行目录下的「导出」文件夹（不存在则创建）。"""
    monkeypatch.setattr(ts, "BASE_DIR", str(tmp_path))
    gui_app.settings = {}
    got = gui_app._dir_with_fallback("last_export_dir")
    assert got == os.path.join(str(tmp_path), ts.EXPORT_SUBDIR), f"默认目录不符: {got}"
    assert os.path.isdir(got), "默认导出目录应被自动创建（否则「另存为」起始目录会失效）"


def test_default_dir_falls_back_when_program_dir_readonly(gui_app, monkeypatch, tmp_path):
    """程序目录建不出「导出」子目录时（如只读安装目录）必须回落，不能让导出失败。"""
    prog = tmp_path / "prog"
    prog.mkdir()
    real_makedirs = os.makedirs

    def _boom(path, *a, **k):
        if os.path.basename(str(path)) == ts.EXPORT_SUBDIR:
            raise OSError("拒绝访问")
        return real_makedirs(path, *a, **k)

    monkeypatch.setattr(ts, "BASE_DIR", str(prog))
    monkeypatch.setattr(ts.os, "makedirs", _boom)
    gui_app.settings = {}
    got = gui_app._dir_with_fallback("last_export_dir")
    assert got == str(prog), f"未回落到程序目录: {got}"


def test_dir_is_remembered_reflects_validity(gui_app, tmp_path):
    gui_app.settings = {"last_export_dir": str(tmp_path)}
    assert gui_app._dir_is_remembered("last_export_dir") is True
    gui_app.settings = {"last_export_dir": str(tmp_path / "没有这个目录")}
    assert gui_app._dir_is_remembered("last_export_dir") is False
    gui_app.settings = {}
    assert gui_app._dir_is_remembered("last_export_dir") is False


# ---------------------------------------------------------------- 导入策略

def _write(tmp_path, payload, name="cfg.json"):
    p = tmp_path / name
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return p


def test_import_legacy_file_without_meta(monkeypatch, gui_app, tmp_path):
    """旧版文件没有 _meta / settings，必须照常导入（向后兼容）。"""
    legacy = {"tasks": [{"id": 9, "name": "老任务", "time": "07:30"}]}
    _import_from(monkeypatch, gui_app, _write(tmp_path, legacy))
    assert [t["id"] for t in gui_app.tasks] == [9]


def test_import_machine_attributes_not_overwritten(monkeypatch, gui_app, tmp_path):
    """导入带机器属性的文件后，本机的主机标识与自启状态必须原样保留。"""
    gui_app.settings = {"host_id": "LOCAL-HOST", "autostart": False,
                        "last_export_dir": r"D:\local"}
    payload = {
        "tasks": [{"id": 1, "name": "T"}],
        "settings": {"host_id": "FOREIGN-HOST", "autostart": True,
                     "last_export_dir": r"D:\foreign", "log_retention_days": 15},
    }
    _import_from(monkeypatch, gui_app, _write(tmp_path, payload))
    assert gui_app.settings["host_id"] == "LOCAL-HOST"
    assert gui_app.settings["autostart"] is False
    assert gui_app.settings["last_export_dir"] == r"D:\local"
    assert gui_app.settings["log_retention_days"] == 15, "普通设置应被导入"


def test_import_keeps_local_password_when_file_omits_it(monkeypatch, gui_app, tmp_path):
    """文件不带密码（未勾选导出）时，绝不能用空值覆盖本机已有密码。"""
    gui_app.settings = {"email": {"smtp_host": "old", "password": "KEEP-ME"}}
    payload = {"tasks": [{"id": 1}],
               "settings": {"email": {"smtp_host": "new", "port": 465}}}
    dlg_result = {"import_tasks": True, "import_settings": True, "import_email": True}
    monkeypatch.setattr(_StubImportDialog, "result", dlg_result)
    _import_from(monkeypatch, gui_app, _write(tmp_path, payload))
    assert gui_app.settings["email"]["smtp_host"] == "new", "邮件配置应被覆盖"
    assert gui_app.settings["email"]["password"] == "KEEP-ME", "本机密码被清空了"


def test_import_groups_respected(monkeypatch, gui_app, tmp_path):
    """未勾选的分组不得落地。"""
    gui_app.settings = {"log_retention_days": 90}
    payload = {"tasks": [{"id": 7}], "settings": {"log_retention_days": 5}}
    monkeypatch.setattr(_StubImportDialog, "result",
                        {"import_tasks": False, "import_settings": False,
                         "import_email": False})
    _import_from(monkeypatch, gui_app, _write(tmp_path, payload))
    assert gui_app.tasks != [{"id": 7}], "未勾选任务却导入了"
    assert gui_app.settings["log_retention_days"] == 90, "未勾选设置却导入了"


def test_import_rejects_newer_schema(monkeypatch, gui_app, tmp_path):
    """文件结构版本高于本程序时中止，不做半解析。"""
    errors = []
    monkeypatch.setattr(ts.messagebox, "showerror",
                        lambda title, msg, **k: errors.append(msg))
    gui_app.tasks = [{"id": 1, "name": "原任务"}]
    payload = {"_meta": {"schema": ts.EXPORT_SCHEMA_VERSION + 5},
               "tasks": [{"id": 2, "name": "新任务"}]}
    _import_from(monkeypatch, gui_app, _write(tmp_path, payload))
    assert errors, "未提示结构版本过新"
    assert [t["id"] for t in gui_app.tasks] == [1], "中止后不应改动现有任务"


def test_import_rejects_malformed_payload(monkeypatch, gui_app, tmp_path):
    errors = []
    monkeypatch.setattr(ts.messagebox, "showerror",
                        lambda title, msg, **k: errors.append(msg))
    _import_from(monkeypatch, gui_app, _write(tmp_path, {"nope": 1}))
    assert errors, "缺少 tasks 字段时未报错"


# ---------------------------------------------------------------- 对话框

def test_export_dialog_prefills_filename_and_scope(tk_root):
    dlg = ts.ExportConfigDialog(tk_root, {"host_id": "SRV-Q-01"}, 12,
                                initial_dir="", palette=dict(UI))
    try:
        dlg.update_idletasks()
        assert "SRV-Q-01" in dlg.filename
        assert dlg.result is None
        assert len(dlg._scope_rows) == 3
        # 修订 55：默认整机搬迁口径——范围=全部（含邮件配置）、SMTP 密码=开启
        assert dlg.scope_var.get() == ts.EXPORT_SCOPE_ALL
        assert dlg.password_var.get() is True, "密码开关默认必须是开启的（修订 55）"
    finally:
        dlg.destroy()


def test_export_dialog_password_needs_all_scope(tk_root):
    """密码开关只在「全部」档可用，离开时自动关闭——避免「开着却无效」。"""
    dlg = ts.ExportConfigDialog(tk_root, {"host_id": "H"}, 3, palette=dict(UI))
    try:
        dlg.update_idletasks()
        dlg.scope_var.set(ts.EXPORT_SCOPE_TASKS)
        dlg.update_idletasks()
        assert dlg.password_sw.get_state() == "disabled"
        dlg.scope_var.set(ts.EXPORT_SCOPE_ALL)
        dlg.update_idletasks()
        assert dlg.password_sw.get_state() == "normal"
        dlg.password_var.set(True)
        dlg.update_idletasks()
        assert dlg.warn_banner.winfo_manager(), "勾选后应出现明文警示条"
        dlg.scope_var.set(ts.EXPORT_SCOPE_TASKS)
        dlg.update_idletasks()
        assert dlg.password_var.get() is False, "离开「全部」档未自动关闭"
        assert not dlg.warn_banner.winfo_manager(), "警示条未随之隐藏"
    finally:
        dlg.destroy()


def test_export_dialog_result_matches_preview(tk_root):
    dlg = ts.ExportConfigDialog(tk_root, {"host_id": "H"}, 3, palette=dict(UI))
    try:
        dlg.update_idletasks()
        dlg._ok()
        assert dlg.result["filename"] == dlg.filename, "result 的文件名与预览不一致"
        # 修订 55：默认口径下 include_password 为 True
        assert dlg.result["include_password"] is True
    finally:
        dlg.destroy()


def test_import_dialog_defaults(tk_root):
    dlg = ts.ImportConfigDialog(tk_root, "cfg.json", {"host_id": "SRV-Q-01"},
                                has_settings=True, has_email=True,
                                task_count=12, current_count=8,
                                local_host_id="LOCAL", palette=dict(UI),
                                has_host_id=True)
    try:
        dlg.update_idletasks()
        assert dlg.tasks_var.get() is True
        assert dlg.settings_var.get() is True
        assert dlg.email_var.get() is False, "邮件配置默认不勾（本机 SMTP 可能已配好）"
        # 构建修订 14：新增「同时导入主机标识」行，默认不勾（保留本机标识）
        assert len(dlg._check_rows) == 4
        assert dlg.host_id_var.get() is False
        dlg._ok()
        assert dlg.result["import_host_id"] is False
    finally:
        dlg.destroy()


def test_import_dialog_host_id_checked_writes_when_present(tk_root):
    dlg = ts.ImportConfigDialog(tk_root, "cfg.json", {"host_id": "SRV-Q-01"},
                                has_settings=True, has_email=True,
                                task_count=12, current_count=8,
                                local_host_id="LOCAL", palette=dict(UI),
                                has_host_id=True)
    try:
        dlg.update_idletasks()
        dlg.host_id_var.set(True)
        dlg._ok()
        assert dlg.result["import_host_id"] is True
    finally:
        dlg.destroy()


def test_import_dialog_host_id_forced_off_when_absent(tk_root):
    """文件不含主机标识时，即便勾选也不应导入（行被置灰）。"""
    dlg = ts.ImportConfigDialog(tk_root, "cfg.json", {},
                                has_settings=True, has_email=False,
                                task_count=3, current_count=0,
                                local_host_id="LOCAL", palette=dict(UI),
                                has_host_id=False)
    try:
        dlg.update_idletasks()
        dlg.host_id_var.set(True)  # 模拟异常设置
        dlg._ok()
        assert dlg.result["import_host_id"] is False
    finally:
        dlg.destroy()


def test_import_dialog_disables_groups_absent_from_file(tk_root):
    dlg = ts.ImportConfigDialog(tk_root, "old.json", {}, has_settings=False,
                                has_email=False, task_count=3, current_count=0,
                                palette=dict(UI))
    try:
        dlg.update_idletasks()
        dlg.settings_var.set(True)
        dlg._ok()
        assert dlg.result["import_settings"] is False
        assert dlg.result["import_email"] is False
    finally:
        dlg.destroy()
