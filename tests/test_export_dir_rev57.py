# -*- coding: utf-8 -*-
"""V1.0.52 构建修订 57：导出默认目录改为程序目录下的英文 ``export``。

用户诉求：导出配置时默认保存到"当前运行程序目录的 export 目录"。
口径（已确认）：
  - 子目录名由中文「导出」改为英文 ``export``（便于脚本按路径抓取，无中文编码问题）
  - **保留**"记住上次导出目录"逻辑：仅当记忆目录失效时才回落默认
  - 老的「导出」文件夹不删、历史文件不动
"""
import inspect
import os

import task_scheduler as ts


def test_export_subdir_is_english_export():
    """字面值必须是小写英文 export——这是本次需求的核心，不能被改回中文。"""
    assert ts.EXPORT_SUBDIR == "export"


def test_default_dir_uses_export_name(monkeypatch, tmp_path):
    """默认目录 = <程序目录>/export，且自动创建。"""
    monkeypatch.setattr(ts, "BASE_DIR", str(tmp_path))
    got = ts._export_default_dir()
    assert got == os.path.join(str(tmp_path), "export")
    assert os.path.isdir(got), "export 目录应被自动创建"


def test_dir_fallback_keeps_memory_priority(gui_app, monkeypatch, tmp_path):
    """保留记忆逻辑：有效的上次目录优先于默认 export 目录。"""
    remembered = tmp_path / "my_exports"
    remembered.mkdir()
    gui_app.settings = {"last_export_dir": str(remembered)}
    monkeypatch.setattr(ts, "BASE_DIR", str(tmp_path / "prog"))
    got = gui_app._dir_with_fallback("last_export_dir")
    assert got == str(remembered), "记忆目录有效时不应回落到 export"


def test_dir_fallback_to_export_when_memory_gone(gui_app, monkeypatch, tmp_path):
    """记忆目录被删/失效时静默回落到 export。"""
    prog = tmp_path / "prog"
    prog.mkdir()
    gui_app.settings = {"last_export_dir": str(tmp_path / "deleted_folder")}
    monkeypatch.setattr(ts, "BASE_DIR", str(prog))
    got = gui_app._dir_with_fallback("last_export_dir")
    assert got == os.path.join(str(prog), "export")


def test_dialog_hint_shows_export(tk_root):
    """对话框「保存位置」提示文案应显示英文 export，不再是中文引号包着的旧名。"""
    dlg = ts.ExportConfigDialog(tk_root, {"host_id": "H"}, 3,
                                initial_dir="", palette=dict(ts.UI))
    try:
        dlg.update_idletasks()
        # 扫所有 Label 的文本，找含 export 的提示
        texts = []

        def walk(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "Label":
                    try:
                        texts.append(child.cget("text"))
                    except Exception:
                        pass
                walk(child)

        walk(dlg)
        assert any("export" in t for t in texts), f"对话框未显示 export 提示: {texts}"
        assert not any("「导出」文件夹" in t for t in texts), "仍显示旧的中文目录名"
    finally:
        dlg.destroy()


def test_no_hardcoded_chinese_export_dir_in_source():
    """源码不应再写死 os.path.join(BASE_DIR, "导出") 这类中文路径。"""
    src = inspect.getsource(ts)
    assert 'os.path.join(BASE_DIR, "导出")' not in src
    assert "_export_default_dir" in src
