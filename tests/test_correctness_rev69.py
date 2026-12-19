# -*- coding: utf-8 -*-
"""修订 69（V1.0.63）回归：正确性三补丁。

补丁1 日报过点触发 + 去重落配置；补丁2 _save_history 持锁快照；
补丁3 threading.excepthook 后台异常写日志。

纯假对象 + 真实 datetime 子类测试，不建 Tk、不发真邮件、不启动 EXE、不写盘。
"""
import ast
import inspect
import threading

import task_scheduler as ts


# ---------- 补丁 1：日报过点触发 + 去重落配置 ----------

class _FakeApp:
    def __init__(self, cfg=None):
        self.sent = []
        self.saved = 0
        self.settings = {"daily_report": cfg or dict(ts._default_daily_report(), enabled=True)}

    def _save_config(self):
        self.saved += 1

    def _send_daily_report(self, day, cfg):
        self.sent.append(day)


def _fixed_datetime_cls(real_dt):
    class FixedDT(real_dt):
        _fixed = None

        @classmethod
        def now(cls, tz=None):
            return cls._fixed
    return FixedDT


def _run_check_at(app, real_dt, year, month, day, hour, minute):
    FixedDT = _fixed_datetime_cls(real_dt)
    FixedDT._fixed = real_dt(year, month, day, hour, minute, 0)
    orig = ts.datetime
    ts.datetime = FixedDT
    try:
        ts.SchedulerApp._check_daily_report(app)
    finally:
        ts.datetime = orig


def test_report_triggers_after_due_not_exact_minute():
    """关键修复：17:00 那分钟错过后，17:01/20:00 仍应补发（过点即发）。"""
    app = _FakeApp()
    real = ts.datetime
    _run_check_at(app, real, 2026, 12, 16, 17, 1)  # 过了 17:00 一分钟
    assert app.sent == ["2026-12-16"], "过点后应触发，不再卡死在 17:00 那一分钟"


def test_report_before_due_does_not_send():
    app = _FakeApp()
    real = ts.datetime
    _run_check_at(app, real, 2026, 12, 16, 16, 59)
    assert app.sent == [], "未到点不发"


def test_report_dedup_persisted_in_settings():
    """关键修复：去重日期写进 settings["daily_report"]["last_sent_date"]。"""
    app = _FakeApp()
    real = ts.datetime
    _run_check_at(app, real, 2026, 12, 16, 18, 0)
    assert app.settings["daily_report"].get("last_sent_date") == "2026-12-16"
    assert app.saved >= 1, "去重日期应触发配置落盘"


def test_report_no_resend_after_restart_from_settings():
    """关键修复：重启后内存清空，但 settings 里有去重日期 → 不重发。"""
    cfg = dict(ts._default_daily_report(), enabled=True, last_sent_date="2026-12-16")
    app = _FakeApp(cfg)  # 模拟重启：内存 _daily_report_sent_date 不存在
    real = ts.datetime
    _run_check_at(app, real, 2026, 12, 16, 20, 0)
    assert app.sent == [], "settings 已记当天，重启不得重发"


def test_report_weekend_skipped():
    """周末默认不发送（weekdays=[0..4]）。"""
    app = _FakeApp()
    real = ts.datetime
    _run_check_at(app, real, 2026, 12, 19, 18, 0)  # 2026-12-19 是周六
    assert app.sent == []


def test_report_dialog_apply_keeps_last_sent_date():
    """对话框保存不得抹掉 last_sent_date（否则改设置当天会重发）。"""
    src = inspect.getsource(ts.DailyReportDialog._apply)
    assert "last_sent_date" in src, "日报对话框 _apply 必须保留去重日期"


# ---------- 补丁 2：_save_history 持锁快照 ----------

def test_save_history_uses_locked_snapshot():
    src = inspect.getsource(ts.SchedulerApp._save_history)
    assert "with self._log_lock" in src, "写历史必须持锁"
    assert "list(self._history)" in src, "必须浅拷贝快照后再写盘"


# ---------- 补丁 3：threading.excepthook ----------

def test_thread_excepthook_installed_at_startup():
    init_src = inspect.getsource(ts.SchedulerApp.__init__)
    assert "_install_thread_excepthook()" in init_src


def test_thread_excepthook_writes_error_log(tmp_path, monkeypatch):
    """钩子真能捕获未处理线程异常并写 errors.log（不真起线程，直接调钩子）。"""
    import builtins

    # 把 LOG_DIR 指到临时目录，避免写用户磁盘
    monkeypatch.setattr(ts, "LOG_DIR", str(tmp_path))
    monkeypatch.setattr(builtins, "print", lambda *a, **k: None)  # 吞 stderr 输出

    ts._install_thread_excepthook()
    hook = threading.excepthook
    assert callable(hook), "threading.excepthook 应已安装"

    class Args:
        exc_type = ValueError
        exc_value = ValueError("boom-test")
        exc_traceback = None
        thread = threading.current_thread()

    try:
        hook(Args())
    except Exception:
        pass
    log = tmp_path / "errors.log"
    assert log.exists(), "钩子应写 errors.log"
    assert "boom-test" in log.read_text(encoding="utf-8")


def test_source_parses_clean():
    with open(inspect.getfile(ts), encoding="utf-8") as fh:
        ast.parse(fh.read())
