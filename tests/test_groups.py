# -*- coding: utf-8 -*-
"""任务分组功能测试（P0：配置模型 / 编辑字段 / 视图切换 / 可折叠组头；
P1：管理分组 + KPI 分组数）。

覆盖要点：
  1) 旧配置升级零破坏：缺 group / groups / group_mode 时补默认，非法引用归「未分组」
  2) 编辑对话框「分组」字段：默认值、选项、保存回填
  3) 工具栏视图切换：flat/grouped 写入 settings 并驱动列表渲染
  4) 分组渲染：组头出现、组内行归属、折叠后隐藏行
  5) 管理分组：新建 / 重命名（同步任务）/ 排序 / 删除（任务移回未分组）
"""
import json

import task_scheduler as ts


def _task(**over):
    t = {
        "id": 1,
        "enabled": True,
        "name": "每日备份",
        "action": "启动",
        "path": "C:/x/backup.exe",
        "args": "",
        "hidden": False,
        "warning": True,
        "warn_lead": 60,
        "time": "09:30",
        "repeat": "once",
        "days": [],
        "every_n": 1,
        "every_unit": "days",
        "exclude_weekends": False,
        "align": False,
        "once_date": "2026-09-12",
        "until": "",
        "exclude_start": "",
        "exclude_end": "",
        "start_date": "2026-09-12",
    }
    t.update(over)
    return t


def _find_header_texts(app):
    """收集 list_inner 内所有 Label 的文本（用于断言组头存在）。"""
    out = []
    for c in app.list_inner.winfo_children():
        for w in c.winfo_children():
            if w.winfo_class() == "Label":
                out.append(w.cget("text"))
    return out


# ----------------------------------------------------------------------
# 1) 配置升级零破坏
# ----------------------------------------------------------------------

def test_load_config_backfills_group_defaults(gui_app, isolated_config):
    # 写入一份「无分组字段」的旧配置，重新加载应补齐默认且不报错
    cfg = {"tasks": [_task(id=1), _task(id=2)],
           "settings": {"log_retention_days": 90}}
    (isolated_config / "scheduler_config.json").write_text(
        json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    gui_app._load_config()
    assert gui_app.settings["groups"] == []
    assert gui_app.settings["group_mode"] == "flat"
    assert gui_app.group_mode == "flat"
    assert all(t["group"] == "未分组" for t in gui_app.tasks)


def test_load_config_normalizes_bad_group_ref(gui_app, isolated_config):
    # 任务引用了不存在的分组 → 归回「未分组」
    cfg = {"tasks": [_task(id=1, group="不存在组")],
           "settings": {"groups": ["备份"], "group_mode": "grouped"}}
    (isolated_config / "scheduler_config.json").write_text(
        json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    gui_app._load_config()
    assert gui_app.tasks[0]["group"] == "未分组"
    assert gui_app.group_mode == "grouped"


def test_load_config_keeps_valid_group(gui_app, isolated_config):
    cfg = {"tasks": [_task(id=1, group="备份")],
           "settings": {"groups": ["备份"], "group_mode": "grouped"}}
    (isolated_config / "scheduler_config.json").write_text(
        json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    gui_app._load_config()
    assert gui_app.tasks[0]["group"] == "备份"


# ----------------------------------------------------------------------
# 2) 分组名与会话级辅助
# ----------------------------------------------------------------------

def test_group_names_excludes_builtin(gui_app):
    gui_app.settings["groups"] = ["备份", "未分组", "", "维护"]
    assert gui_app._group_names() == ["备份", "维护"]


def test_create_group_dedup(gui_app):
    gui_app.settings["groups"] = []
    assert gui_app._create_group("备份") == "备份"
    assert gui_app._create_group("备份") == "备份"
    assert gui_app._group_names() == ["备份"]
    # 非法名不写入
    assert gui_app._create_group("未分组") == ""
    assert gui_app._create_group("") == ""
    assert gui_app._group_names() == ["备份"]


# ----------------------------------------------------------------------
# 3) 视图切换
# ----------------------------------------------------------------------

def test_set_group_mode_persists(gui_app):
    gui_app._set_group_mode("grouped")
    assert gui_app.group_mode == "grouped"
    assert gui_app.settings["group_mode"] == "grouped"
    gui_app._set_group_mode("bogus")   # 非法值被忽略
    assert gui_app.group_mode == "grouped"


# ----------------------------------------------------------------------
# 4) 分组渲染 / 折叠
# ----------------------------------------------------------------------

def test_render_grouped_headers_and_rows(gui_app):
    gui_app.settings["groups"] = ["备份", "维护"]
    gui_app.group_mode = "grouped"
    gui_app.tasks = [
        _task(id=1, name="a", group="备份"),
        _task(id=2, name="b", group="维护"),
        _task(id=3, name="c", group="未分组"),
    ]
    gui_app._refresh_list()
    texts = _find_header_texts(gui_app)
    # 三个组头都在（未分组 / 备份 / 维护）
    assert "未分组" in texts and "备份" in texts and "维护" in texts
    # 三行任务都在
    assert set(gui_app._row_frames.keys()) == {1, 2, 3}


def test_collapse_hides_group_rows(gui_app):
    gui_app.settings["groups"] = ["备份"]
    gui_app.group_mode = "grouped"
    gui_app.tasks = [
        _task(id=1, name="a", group="备份"),
        _task(id=2, name="b", group="未分组"),
    ]
    gui_app._refresh_list()
    assert 1 in gui_app._row_frames
    # 折叠「备份」组 → 组内任务行消失，未分组行仍在
    gui_app._toggle_group_collapse("备份")
    assert 1 not in gui_app._row_frames
    assert 2 in gui_app._row_frames
    # 再点一次展开
    gui_app._toggle_group_collapse("备份")
    assert 1 in gui_app._row_frames


def test_flat_mode_has_no_group_headers(gui_app):
    gui_app.settings["groups"] = ["备份"]
    gui_app.group_mode = "flat"
    gui_app.tasks = [_task(id=1, name="a", group="备份")]
    gui_app._refresh_list()
    assert "备份" not in _find_header_texts(gui_app)
    assert 1 in gui_app._row_frames


# ----------------------------------------------------------------------
# 5) 编辑对话框「分组」字段
# ----------------------------------------------------------------------

def test_edit_dialog_group_default_and_options(gui_app):
    dlg = ts.TaskEditDialog(gui_app.root, palette=gui_app._ui_palette(),
                            groups=["备份", "维护"])
    try:
        # 构建修订 25：分组由 ttk.Combobox 改为自定义 Dropdown，选项存于 _opts
        vals = list(dlg.group_dropdown._opts)
        assert vals == ["未分组", "备份", "维护", "＋新建分组…"]
        assert dlg.group_var.get() == "未分组"
    finally:
        try:
            dlg.destroy()
        except Exception:
            pass


def test_edit_dialog_group_saved_into_result(gui_app):
    dlg = ts.TaskEditDialog(gui_app.root, palette=gui_app._ui_palette(),
                            groups=["备份"])
    try:
        dlg.name_var.set("测试任务")
        dlg.path_var.set("notepad.exe")
        dlg.group_var.set("备份")
        dlg._ok()
        assert dlg.result is not None
        assert dlg.result["group"] == "备份"
    finally:
        try:
            dlg.destroy()
        except Exception:
            pass


def test_edit_dialog_loads_existing_group(gui_app):
    dlg = ts.TaskEditDialog(gui_app.root, _task(id=9, group="维护"),
                            palette=gui_app._ui_palette(), groups=["维护"])
    try:
        assert dlg.group_var.get() == "维护"
    finally:
        try:
            dlg.destroy()
        except Exception:
            pass


# ----------------------------------------------------------------------
# 6) KPI 分组数
# ----------------------------------------------------------------------

def test_kpi_groups_count(gui_app):
    # 构建修订 27 / M4：分组数由 KPI 卡迁到工具栏「分组 N」
    gui_app.settings["groups"] = ["备份", "维护"]
    gui_app._update_kpi()
    assert "groups" not in gui_app._kpi, "KPI 不再包含分组数（5→4 卡）"
    assert len(gui_app._kpi) == 4, "KPI 应为 4 卡"
    assert gui_app.group_count_lbl.cget("text") == "分组 2"
