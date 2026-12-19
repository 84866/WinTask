# -*- coding: utf-8 -*-
"""修订 67（V1.0.61）回归：每日报告 P0。

纯函数 + 假对象测试，不建 Tk、不发真邮件、不启动 EXE、不等待时钟。
"""
import inspect

import notifier as nt
import task_scheduler as ts

TASKS = [
    {"id": "t1", "name": "行情采集", "group": "行情"},
    {"id": "t2", "name": "数据同步", "group": "同步"},
    {"id": "t3", "name": "备份", "group": "同步"},
]
HIST = [
    {"tid": "t1", "ts": "2026-12-16 08:00:00", "result": "success", "detail": "", "source": "schedule"},
    {"tid": "t2", "ts": "2026-12-16 09:00:00", "result": "failed", "detail": "退出码 255", "source": "schedule"},
    {"tid": "t3", "ts": "2026-12-16 10:00:00", "result": "success", "detail": "", "source": "manual"},
    {"tid": "t1", "ts": "2026-12-15 08:00:00", "result": "failed", "detail": "旧数据", "source": "schedule"},
]
SECTIONS = {"tasks": True, "failures": True, "restarts": True,
            "memory": False, "process": False}


def test_version_bumped():
    assert ts.APP_VERSION.startswith("V1.0.")
    assert ts.APP_VERSION_DISPLAY == ts.APP_VERSION.replace("V", "v")


def test_default_config():
    d = ts._default_daily_report()
    assert d["enabled"] is False
    assert d["send_time"] == "17:00"
    assert d["weekdays"] == [0, 1, 2, 3, 4]
    assert d["only_on_error"] is False
    assert d["include_csv"] is True
    assert d["sections"]["memory"] is False and d["sections"]["process"] is False


def test_report_subject_and_stats():
    subj, body, csv, err = nt.build_daily_report(TASKS, HIST, "HOST", "2026-12-16", 2, SECTIONS)
    assert "HOST" in subj and "2026-12-16" in subj and "失败 1" in subj
    assert err is True


def test_report_groups():
    _, body, _, _ = nt.build_daily_report(TASKS, HIST, "H", "2026-12-16", 2, SECTIONS)
    assert "行情: 成功 1 / 失败 0" in body
    assert "同步: 成功 1 / 失败 1" in body
    assert "当日 WinTask 重启 2 次" in body


def test_report_failure_detail():
    _, body, _, _ = nt.build_daily_report(TASKS, HIST, "H", "2026-12-16", 1, SECTIONS)
    assert "数据同步" in body and "退出码 255" in body


def test_report_excludes_other_day():
    _, _, csv, _ = nt.build_daily_report(TASKS, HIST, "H", "2026-12-16", 1, SECTIONS)
    assert "旧数据" not in csv, "CSV 不应含其它日期记录"
    assert csv.count("\n") == 3, "表头 + 当日 3 条"


def test_no_error_flag():
    clean = [r for r in HIST if r["result"] == "success"]
    _, _, _, err = nt.build_daily_report(TASKS, clean, "H", "2026-12-16", 0, SECTIONS)
    assert err is False


def test_sections_toggle():
    sec = dict(SECTIONS); sec["restarts"] = False
    _, body, _, _ = nt.build_daily_report(TASKS, HIST, "H", "2026-12-16", 5, sec)
    assert "程序重启" not in body


def test_send_supports_attachment():
    src = inspect.getsource(nt.EmailNotifier._send)
    assert "attachment" in src and "MIMEMultipart" in src
    assert "utf-8-sig" in src, "CSV 附件需 BOM，Excel 中文不乱码"
    assert "send_report" in inspect.getsource(nt.EmailNotifier)


def test_check_report_guards():
    """调度判定：开关/时间/星期/当天只发一次。

    修订 69：用真实 datetime 对象指定时刻（不再自建只实现 strftime 的假类——
    那样会掩盖 now.replace()/比较运算符缺失，正是托盘 bug 的同类教训）。
    """
    from unittest.mock import patch

    class FakeApp:
        def __init__(self):
            self.sent = []
            self.settings = {"daily_report": dict(ts._default_daily_report(),
                                                   enabled=True)}
            self._daily_report_sent_date = None

        def _save_config(self):
            pass

        def _send_daily_report(self, day, cfg):
            self.sent.append(day)

    app = FakeApp()
    # 关掉则不发
    app.settings["daily_report"]["enabled"] = False
    ts.SchedulerApp._check_daily_report(app)
    assert app.sent == []
    app.settings["daily_report"]["enabled"] = True

    RealDT = ts.datetime  # 真实的 datetime 类

    class FixedDT(RealDT):
        """真实 datetime 子类，只覆盖 now()，保留 replace/比较/weekday 全部真方法。"""
        _fixed = None

        @classmethod
        def now(cls, tz=None):
            return cls._fixed

    def at(year, month, day, hour, minute):
        FixedDT._fixed = RealDT(year, month, day, hour, minute, 0)

    orig = ts.datetime
    try:
        at(2026, 12, 16, 8, 0)  # 周三 08:00，未到 17:00
        ts.datetime = FixedDT
        ts.SchedulerApp._check_daily_report(app)
        assert app.sent == [], "未到发送时刻不应发"

        at(2026, 12, 16, 17, 0)  # 到点
        ts.SchedulerApp._check_daily_report(app)
        assert app.sent == ["2026-12-16"], "到点应发"

        # 同一天再调不重复
        ts.SchedulerApp._check_daily_report(app)
        assert app.sent == ["2026-12-16"]
    finally:
        ts.datetime = orig
