"""P2-4 测试：『停止/终止进程』按 PID 精确终止，不再 taskkill /IM 通杀同名进程。

用 monkeypatch 模拟 subprocess.Popen / subprocess.run，避免真实拉起/杀死进程，
既快又跨平台；重点验证：启动记录 PID、停止按 /PID 而非 /IM、非本程序进程绝不发起通杀。
"""
import os
import subprocess

from task_scheduler import TaskExecutor


class _FakeProc:
    """模拟 subprocess.Popen 返回对象，仅记录 pid。"""
    def __init__(self, pid):
        self.pid = pid


def _make_exeutor():
    return TaskExecutor(get_tasks_callback=lambda: [])


def test_start_records_pid(monkeypatch):
    """启动后应把本执行器拉起的子进程 PID 记入 _launched（按 exe 基名）。"""
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: _FakeProc(777))
    ex = _make_exeutor()
    ex._start_program(r"C:\apps\notepad.exe", "--wait", False)
    assert ex._launched.get("notepad.exe") == [777]


def test_stop_kills_by_pid_not_by_name(monkeypatch):
    """停止时只能按记录的 PID 精确终止，且带 /T 杀进程树；绝不能出现 /IM 通杀。"""
    calls = []

    def fake_popen(cmd, **kw):
        return _FakeProc(424242)

    def fake_run(args, **kw):
        class _R:
            returncode = 0
        calls.append(list(args))
        return _R()

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    monkeypatch.setattr(subprocess, "run", fake_run)
    ex = _make_exeutor()
    # 让记录的 PID 被视为存活，从而进入终止分支
    monkeypatch.setattr(ex, "_pid_alive", staticmethod(lambda pid: True))

    ex._start_program(r"C:\apps\notepad.exe", "", False)
    assert ex._launched == {"notepad.exe": [424242]}

    ok, detail = ex._stop_program(r"C:\apps\notepad.exe")
    assert ok is True
    assert len(calls) == 1, f"应恰好发起一次 taskkill，实际 {calls}"
    cargs = calls[0]
    assert "/PID" in cargs and "424242" in cargs, f"应按 PID 终止，实际 {cargs}"
    assert "/IM" not in cargs, f"绝不能再按进程名通杀同名进程！实际 {cargs}"
    assert "/T" in cargs, f"应按进程树终止（含子进程），实际 {cargs}"
    assert ex._launched == {}, "终止成功后应清理注册表"


def test_stop_unlaunched_exe_no_kill(monkeypatch):
    """本程序从未启动过的 exe，停止时绝不能回退到 /IM 通杀（安全优先）。"""
    calls = []

    def fake_run(args, **kw):
        calls.append(list(args))
        class _R:
            returncode = 0
        return _R()

    monkeypatch.setattr(subprocess, "run", fake_run)
    ex = _make_exeutor()
    ok, detail = ex._stop_program(r"C:\apps\stranger.exe")
    assert ok is False
    assert "未找到" in detail
    assert calls == [], f"非本程序进程绝不应发起任何 taskkill，实际 {calls}"
    assert ex._launched == {}


def test_stop_prunes_dead_pid(monkeypatch):
    """注册表中 PID 已退出（_pid_alive=False）时，停止不应尝试杀死，并清理注册表。"""
    # 捕获所有 taskkill 调用，预期本用例中不应被调用
    captured = []
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: captured.append(list(args)))
    ex = _make_exeutor()
    # 注入一个已“死亡”的 PID（_pid_alive 返回 False）
    ex._launched["dead.exe"] = [999]
    monkeypatch.setattr(ex, "_pid_alive", staticmethod(lambda pid: False))
    ok, detail = ex._stop_program(r"C:\apps\dead.exe")
    assert ok is False
    assert captured == [], f"死 PID 不应发起 taskkill，实际 {captured}"
    assert ex._launched == {}, "死 PID 应从注册表移除"


def test_pid_alive_real():
    """_pid_alive 对当前进程返回 True，对不存在的 PID 返回 False。"""
    ex = _make_exeutor()
    assert ex._pid_alive(os.getpid()) is True
    assert ex._pid_alive(2147483647) is False  # 远超进程号上限，必不存在


def test_execute_action_routing(monkeypatch):
    """_execute_action 正确路由『停止』到按 PID 终止，并返回可供日志的 detail。"""
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: _FakeProc(555))
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: type("R", (), {"returncode": 0})())
    ex = _make_exeutor()
    monkeypatch.setattr(ex, "_pid_alive", staticmethod(lambda pid: True))
    ex._start_program(r"C:\apps\app.exe", "", False)
    ok, detail, proc = ex._execute_action("终止进程", r"C:\apps\app.exe", "", False)
    assert ok is True and "已终止" in detail
    # 关机/重启/显示提醒 等分支不触碰 _launched
    ok2, _, _ = ex._execute_action("关机", "", "", False)
    assert ok2 is True
    ok3, d3, _ = ex._execute_action("显示提醒", "", "", False)
    assert ok3 is True and d3 == ""
