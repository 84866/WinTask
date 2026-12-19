"""V1.0.27 构建修订 13：被启动程序的工作目录（cwd）修复。

真实缺陷（用户报）：定时任务调用 `E:\\Services\\BKSQL\\BK80.CMD`，脚本里用
`SET "OUTPUT_DIR=.\\BK80wood"` 这种**相对路径**，运行后产物却出现在
**WinTask 自己所在目录**，而不是脚本所在目录。

根因：`executor.TaskExecutor._start_program` 调 `subprocess.Popen` 时**没传 cwd**，
子进程于是继承本程序自己的工作目录（双击启动时即 EXE 所在目录）。

修复：默认把工作目录设为**被启动程序自身所在目录**（等价于用户手动双击该脚本），
并支持每个任务用 `workdir` 字段显式覆盖。

本文件覆盖：解析规则、Popen 参数、动作/日志透传、编辑对话框字段，
以及一条**真机端到端**用例（真跑一个 .cmd，断言相对路径产物落在脚本目录）。
"""
import os
import subprocess
import sys
import time
import tkinter as tk

import pytest

import task_scheduler as ts
from task_scheduler import TaskEditDialog, TaskExecutor


class _FakeProc:
    def __init__(self, pid):
        self.pid = pid


def _make_executor():
    return TaskExecutor(get_tasks_callback=lambda: [])


# --------------------------------------------------------------------------
# 1) _resolve_workdir 解析规则
# --------------------------------------------------------------------------

def test_resolve_workdir_empty_uses_program_dir(tmp_path):
    """留空 -> 用被启动程序自身所在目录（这就是修复的核心）。"""
    d = tmp_path / "BKSQL"
    d.mkdir()
    script = d / "BK80.CMD"
    script.write_bytes(b"@echo off\r\n")
    assert TaskExecutor._resolve_workdir(str(script), "") == str(d)


def test_resolve_workdir_explicit_wins(tmp_path):
    """显式配置且目录存在 -> 用户意图优先。"""
    prog = tmp_path / "bin"
    prog.mkdir()
    script = prog / "tool.exe"
    script.write_bytes(b"")
    data = tmp_path / "data"
    data.mkdir()
    assert TaskExecutor._resolve_workdir(str(script), str(data)) == str(data)


def test_resolve_workdir_invalid_explicit_falls_back(tmp_path):
    """显式配置但目录不存在 -> 回退到程序所在目录（绝不落到本程序目录）。"""
    d = tmp_path / "bin"
    d.mkdir()
    script = d / "tool.exe"
    script.write_bytes(b"")
    missing = tmp_path / "nope" / "nope2"
    assert TaskExecutor._resolve_workdir(str(script), str(missing)) == str(d)


def test_resolve_workdir_bare_command_returns_none():
    """裸命令名（没有目录部分）-> None，即继承当前工作目录，维持旧行为。"""
    assert TaskExecutor._resolve_workdir("notepad.exe", "") is None
    assert TaskExecutor._resolve_workdir("", "") is None


def test_resolve_workdir_strips_quotes(tmp_path):
    """用户从资源管理器复制路径常带双引号，要能容忍。"""
    d = tmp_path / "q q"
    d.mkdir()
    script = d / "a b.cmd"
    script.write_bytes(b"")
    assert TaskExecutor._resolve_workdir(f'"{script}"', "") == str(d)
    assert TaskExecutor._resolve_workdir(str(script), f'"{d}"') == str(d)


# --------------------------------------------------------------------------
# 2) Popen 实际收到的参数
# --------------------------------------------------------------------------

def test_start_program_passes_cwd(monkeypatch, tmp_path):
    """_start_program 必须把 cwd 传给 Popen —— 这是缺陷的直接修复点。"""
    d = tmp_path / "app"
    d.mkdir()
    exe = d / "tool.exe"
    exe.write_bytes(b"")
    captured = {}

    def fake_popen(cmd, **kw):
        captured.update(kw)
        captured["cmd"] = cmd
        return _FakeProc(1)

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    ex = _make_executor()
    # 构建修订 33：_start_program 返回 Popen 对象（而非 PID），使完成监听线程能 wait()
    proc = ex._start_program(str(exe), "", False)
    assert proc.pid == 1
    assert captured.get("cwd") == str(d), f"应显式指定工作目录，实际 {captured}"
    assert ex._launched.get("tool.exe") == [1], "PID 注册表行为不应受本次改动影响"


def test_start_program_cwd_honours_explicit_workdir(monkeypatch, tmp_path):
    d = tmp_path / "app"
    d.mkdir()
    exe = d / "tool.exe"
    exe.write_bytes(b"")
    data = tmp_path / "data"
    data.mkdir()
    captured = {}
    monkeypatch.setattr(subprocess, "Popen",
                        lambda cmd, **kw: captured.update(kw) or _FakeProc(2))
    _make_executor()._start_program(str(exe), "", False, str(data))
    assert captured.get("cwd") == str(data)


def test_start_program_omits_cwd_when_unresolvable(monkeypatch):
    """无法解析出目录时不要传 cwd（传 None 会干扰打桩/兼容性）。"""
    captured = {}
    monkeypatch.setattr(subprocess, "Popen",
                        lambda cmd, **kw: captured.update(kw) or _FakeProc(3))
    _make_executor()._start_program("bare-command-xyz", "", False)
    assert "cwd" not in captured, f"不应传 cwd，实际 {captured}"


# --------------------------------------------------------------------------
# 3) 动作 / 日志透传（否则界面字段等于摆设）
# --------------------------------------------------------------------------

def test_execute_action_detail_mentions_workdir(monkeypatch, tmp_path):
    d = tmp_path / "app"
    d.mkdir()
    exe = d / "tool.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: _FakeProc(9))
    ok, detail, proc = _make_executor()._execute_action("启动", str(exe), "", False)
    assert ok is True
    assert "PID=9" in detail
    assert proc is not None and proc.pid == 9
    assert str(d) in detail, f"运行日志应写明工作目录，实际 {detail!r}"


def test_execute_action_reports_fallback(monkeypatch, tmp_path):
    d = tmp_path / "app"
    d.mkdir()
    exe = d / "tool.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: _FakeProc(10))
    ok, detail, proc = _make_executor()._execute_action(
        "启动", str(exe), "", False, str(tmp_path / "missing"))
    assert ok is True
    assert "回退" in detail, f"应说明已回退，实际 {detail!r}"


def test_fire_forwards_task_workdir(monkeypatch):
    """_fire 必须把任务里的 workdir 传给执行动作。"""
    seen = {}
    ex = _make_executor()

    def fake_exec(action, path, args, hidden, workdir="", capture=False):
        seen.update(action=action, path=path, args=args, hidden=hidden, workdir=workdir)
        return True, "ok", None

    monkeypatch.setattr(ex, "_execute_action", fake_exec)
    ex._fire({"name": "T", "action": "启动", "workdir": r"D:\data"},
             "启动", r"E:\a\b.cmd", "interval")
    assert seen["workdir"] == r"D:\data"


def test_fire_defaults_workdir_to_empty(monkeypatch):
    """老任务（配置里没有 workdir 字段）必须被安全地当作空值处理。"""
    seen = {}
    ex = _make_executor()

    def fake_exec(action, path, args, hidden, workdir="", capture=False):
        seen["workdir"] = workdir
        return True, "ok", None

    monkeypatch.setattr(ex, "_execute_action", fake_exec)
    ex._fire({"name": "T", "action": "启动"}, "启动", r"E:\a\b.cmd", "interval")
    assert seen["workdir"] == ""


# --------------------------------------------------------------------------
# 4) 编辑任务对话框的「工作目录」字段
# --------------------------------------------------------------------------

def test_task_edit_dialog_workdir_field_loads(tmp_path):
    d = tmp_path / "wd"
    d.mkdir()
    root = tk.Tk()
    root.withdraw()
    dlg = TaskEditDialog(root, {
        "id": 1, "name": "备份", "action": "启动",
        "path": "C:\\tools\\backup.exe", "workdir": str(d), "time": "08:00",
    })
    try:
        assert dlg.workdir_var.get() == str(d)
        assert "工作目录" in dlg.workdir_label.cget("text")
        # 目录存在时提示为中性色
        assert dlg.workdir_hint.cget("text") == "该目录存在"
    finally:
        dlg.destroy()
        root.destroy()


def test_task_edit_dialog_ok_persists_workdir(tmp_path):
    d = tmp_path / "wd"
    d.mkdir()
    root = tk.Tk()
    root.withdraw()
    dlg = TaskEditDialog(root, {"id": 2, "name": "备份", "action": "启动",
                                "path": "C:\\tools\\backup.exe", "time": "08:00"})
    dlg.workdir_var.set(str(d))
    dlg._ok()
    assert dlg.result is not None, "应正常返回结果"
    assert dlg.result["workdir"] == str(d)
    root.destroy()


def test_task_edit_dialog_workdir_cleared_for_non_launch(tmp_path, monkeypatch):
    """非「启动」动作不需要工作目录，保存时应清空，避免脏值误导。"""
    d = tmp_path / "wd"
    d.mkdir()
    root = tk.Tk()
    root.withdraw()
    # 关机为危险动作，保存前会弹二次确认；此处确认通过以走完保存路径
    monkeypatch.setattr(ts.messagebox, "askyesno", lambda *a, **k: True)
    dlg = TaskEditDialog(root, {"id": 3, "name": "关机任务", "action": "启动",
                                "path": "", "time": "08:00"})
    dlg.workdir_var.set(str(d))
    dlg.action_var.set("关机")
    dlg._ok()
    assert dlg.result is not None
    assert dlg.result["workdir"] == ""
    root.destroy()


def test_task_edit_dialog_workdir_hint_warns_on_missing(tmp_path):
    """填了不存在的目录 -> 提示改警示色（但不阻塞保存）。"""
    root = tk.Tk()
    root.withdraw()
    dlg = TaskEditDialog(root, {"id": 4, "name": "备份", "action": "启动",
                                "path": "C:\\tools\\backup.exe", "time": "08:00"})
    try:
        dlg.workdir_var.set(str(tmp_path / "definitely-not-exists"))
        assert "不存在" in dlg.workdir_hint.cget("text")
        assert dlg.workdir_hint.cget("fg") == ts.UI["warn"]
        dlg.workdir_var.set("")
        assert "留空" in dlg.workdir_hint.cget("text")
    finally:
        dlg.destroy()
        root.destroy()


# --------------------------------------------------------------------------
# 5) 真机端到端：相对路径产物必须落在**脚本所在目录**
# --------------------------------------------------------------------------

@pytest.mark.skipif(sys.platform != "win32", reason="需要 Windows 批处理")
def test_relative_output_lands_in_script_dir_not_scheduler_dir(tmp_path):
    """复现用户报的缺陷场景，并证明已修复。

    造一个 BK80.CMD 的等价脚本（相对路径写文件），把**父进程工作目录**切到
    另一个「模拟的 WinTask 目录」，然后按调度方式启动脚本：
      - 产物应出现在脚本自身目录（= 手动双击的行为）；
      - 绝不能出现在模拟的 WinTask 目录（= 缺陷表现）。
    """
    script_dir = tmp_path / "BKSQL"
    script_dir.mkdir()
    probe = "ws_cwd_probe.txt"
    cmd = script_dir / "BK80probe.CMD"
    # > "file" echo %CD% ：把子进程真实工作目录写出来，便于直接断言
    cmd.write_bytes(
        f'@echo off\r\n> ".\\{probe}" echo %CD%\r\n'.encode("ascii"))

    scheduler_dir = tmp_path / "WinTask"
    scheduler_dir.mkdir()

    ex = _make_executor()
    old_cwd = os.getcwd()
    os.chdir(scheduler_dir)
    try:
        ex._start_program(str(cmd), "", True)
        out = script_dir / probe
        for _ in range(150):  # 最多等 15s
            if out.exists() and out.stat().st_size > 0:
                break
            time.sleep(0.1)
        assert out.exists() and out.stat().st_size > 0, (
            "脚本未在工作目录生成相对路径产物（cwd 未生效）")
        got = out.read_bytes().decode("gbk", errors="replace").strip()
        assert str(script_dir).lower() in got.lower(), (
            f"子进程工作目录应为脚本目录 {script_dir}，实际 {got!r}")
        assert not (scheduler_dir / probe).exists(), (
            "相对路径产物落到了本程序目录 —— 这正是用户报的缺陷！")
    finally:
        os.chdir(old_cwd)
        try:
            if cmd.exists():
                cmd.unlink()
        except OSError:
            pass
