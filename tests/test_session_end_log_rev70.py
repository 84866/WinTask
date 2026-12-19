# -*- coding: utf-8 -*-
"""修订 70（V1.0.64）回归：会话结束兜底日志。

验证：
  1) AppLogger.shutdown(reason=) 输出退出方式字段；
  2) _log_session_end 在 _quit 已写退出日志时去重、未写时补一条；
  3) main() 各退出路径（正常/SystemExit/键盘中断/异常）都调用兜底；
  4) _quit 置 _exit_logged 标志并带 reason。

纯假对象 + 临时目录测试，不建 Tk、不启 EXE、不写用户磁盘。
"""
import ast
import inspect
import os

import task_scheduler as ts


def _read_lines(log_dir):
    # 真正日志在 YYMMDD.log，errors.log 只在写失败时有内容
    import glob
    files = glob.glob(os.path.join(log_dir, "*.log"))
    lines = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            lines.extend(fh.read().splitlines())
    return lines


def test_shutdown_reason_field(tmp_path):
    """shutdown 带 reason 时输出"退出方式=..."，既有字段不丢。"""
    log_dir = str(tmp_path / "logs")
    logger = ts.AppLogger(log_dir)
    logger.shutdown(runtime="1h", reason="托盘菜单退出", tasks=2, enabled=1)
    lines = _read_lines(log_dir)
    assert len(lines) == 1
    assert "WinTask 退出" in lines[0]
    assert "运行时长=1h" in lines[0]
    assert "退出方式=托盘菜单退出" in lines[0]
    assert "tasks=2" in lines[0] and "enabled=1" in lines[0]


def test_session_end_writes_when_not_logged(tmp_path, monkeypatch):
    """_quit 未写过 → 兜底补一条带原因的退出日志。"""
    monkeypatch.setattr(ts, "LOG_DIR", str(tmp_path))
    app = type("A", (), {"_exit_logged": False})()
    ts._log_session_end(app, "主循环正常结束")
    lines = _read_lines(str(tmp_path))
    assert len(lines) == 1, lines
    assert "WinTask 退出" in lines[0]
    assert "退出方式=主循环正常结束" in lines[0]


def test_session_end_skips_when_already_logged(tmp_path, monkeypatch):
    """关键去重：_quit 已写 shutdown → 兜底不再写，避免两条退出日志。"""
    monkeypatch.setattr(ts, "LOG_DIR", str(tmp_path))
    app = type("A", (), {"_exit_logged": True})()
    ts._log_session_end(app, "sys.exit(code=0)")
    assert _read_lines(str(tmp_path)) == [], "已写退出日志时兜底必须跳过"


def test_session_end_with_none_app(tmp_path, monkeypatch):
    """构造函数就抛异常、app 尚未赋值时（app=None）也能写兜底日志。"""
    monkeypatch.setattr(ts, "LOG_DIR", str(tmp_path))
    ts._log_session_end(None, "构造失败")
    lines = _read_lines(str(tmp_path))
    assert len(lines) == 1 and "退出方式=构造失败" in lines[0]


def test_session_end_never_raises(tmp_path, monkeypatch):
    """日志路径不可写时兜底函数也不能抛异常（不影响退出流程）。"""
    monkeypatch.setattr(ts, "LOG_DIR", os.path.join(str(tmp_path), "no", "such", "dir"))
    # LOG_DIR 不存在时 AppLogger 会自己 makedirs，所以改成指向一个文件
    bad = tmp_path / "afile"
    bad.write_text("x", encoding="utf-8")
    monkeypatch.setattr(ts, "LOG_DIR", str(bad))
    ts._log_session_end(None, "测试")  # 不得抛异常


def test_quit_marks_exit_logged():
    src = inspect.getsource(ts.SchedulerApp._quit)
    assert "reason=" in src, "_quit 应传退出方式"
    assert "_exit_logged = True" in src, "_quit 应置 _exit_logged=True"


def test_main_finally_calls_session_end():
    """main() 的 finally 必须调用兜底，且覆盖 SystemExit / 中断 / 异常。"""
    src = inspect.getsource(ts.main)
    assert "_log_session_end(app, exit_reason)" in src
    assert "except SystemExit" in src
    assert "except KeyboardInterrupt" in src
    assert "except Exception" in src
    assert "exit_reason =" in src


def test_init_initializes_exit_logged():
    src = inspect.getsource(ts.SchedulerApp.__init__)
    assert "self._exit_logged = False" in src


def test_source_parses_clean():
    with open(inspect.getfile(ts), encoding="utf-8") as fh:
        ast.parse(fh.read())
