"""V1.0.11 邮件通知功能单元测试（P1-1 迁移至 pytest 套件）。

覆盖：
  - _split_addresses 解析/去重
  - EmailNotifier.build_message 主题与正文（start / complete）
  - resolve_recipients 任务级覆盖默认、回退默认、均为空
  - enabled_globally / should_notify 判定
  - _send 按加密方式选择 SMTP_SSL / SMTP + STARTTLS / SMTP，且调用 login/sendmail
  - TaskExecutor 在『执行时』与『完成后』正确调用 on_notify（含成功/失败、未开启不调用）

注：原独立脚本直接 `ts.TaskExecutor._is_missed = staticmethod(...)` 会作为类属性泄漏到
同一 pytest 进程的其它模块；此处改用 monkeypatch，测试结束自动还原。
"""
import datetime

import executor as executor_mod  # 直接引用 executor 模块（task_scheduler 用 `from executor import` 故 ts.executor 不存在）
import task_scheduler as ts


def _noop(*a, **k):
    return None


# ---------------------------------------------------------------------------
# 1) _split_addresses
# ---------------------------------------------------------------------------

def test_split_addresses():
    assert ts._split_addresses("") == []
    assert ts._split_addresses("a@x.com") == ["a@x.com"]
    assert ts._split_addresses("a@x.com, b@x.com") == ["a@x.com", "b@x.com"]
    assert ts._split_addresses("a@x.com; b@x.com  c@x.com") == [
        "a@x.com", "b@x.com", "c@x.com"]
    # 去重保序
    assert ts._split_addresses("a@x.com, a@x.com, b@x.com") == [
        "a@x.com", "b@x.com"]


# ---------------------------------------------------------------------------
# 2) build_message
# ---------------------------------------------------------------------------

def test_build_message():
    task = {"name": "备份", "action": "启动"}
    subj_s, body_s = ts.EmailNotifier.build_message(task, "start", True, "")
    assert subj_s == "[WinTask] 任务「备份」开始执行"
    assert "状态：执行中" in body_s
    assert "备份" in body_s and "计算机：" in body_s

    subj_c, body_c = ts.EmailNotifier.build_message(task, "complete", False, "崩了")
    assert subj_c == "[WinTask] 任务「备份」执行失败"
    assert "状态：失败" in body_c
    assert "详情：崩了" in body_c


# ---------------------------------------------------------------------------
# 3) resolve_recipients / enabled / should_notify
# ---------------------------------------------------------------------------

def _cfg(enabled=True, host="smtp.x.com", sender="n@x.com", default="def@x.com"):
    return {"enabled": enabled, "smtp_host": host, "sender": sender,
            "default_recipients": default}


def test_recipients_and_enabled():
    notifier = ts.EmailNotifier(settings_provider=lambda: {"email": _cfg()}, on_log=_noop)

    # 全局未开启
    assert ts.EmailNotifier.enabled_globally(_cfg(enabled=False)) is False
    assert ts.EmailNotifier.enabled_globally(_cfg(host="")) is False
    assert ts.EmailNotifier.enabled_globally(_cfg(sender="")) is False
    # 全局开启
    assert ts.EmailNotifier.enabled_globally(_cfg()) is True

    # 任务级覆盖默认
    task = {"notify_email": True, "email_recipients": "t1@x.com, t2@x.com"}
    assert notifier.resolve_recipients(task, _cfg()) == ["t1@x.com", "t2@x.com"]

    # 任务级为空 -> 回退默认
    task2 = {"notify_email": True, "email_recipients": ""}
    assert notifier.resolve_recipients(task2, _cfg()) == ["def@x.com"]

    # 均无 -> 空
    task3 = {"notify_email": True, "email_recipients": ""}
    assert notifier.resolve_recipients(task3, _cfg(default="")) == []

    # 任务级只写本地部分（如手机号），自动用默认收件人域名补全
    task4 = {"notify_email": True, "email_recipients": "13800138000"}
    assert notifier.resolve_recipients(task4, _cfg(default="13552261922@139.com")) == ["13800138000@139.com"]

    # 混写：已有完整地址保持不变，本地部分补全
    task5 = {"notify_email": True, "email_recipients": "full@example.com, 13800138000"}
    assert notifier.resolve_recipients(task5, _cfg(default="13552261922@139.com")) == ["full@example.com", "13800138000@139.com"]

    # should_notify
    assert notifier.should_notify({"notify_email": True}) is True
    assert notifier.should_notify({"notify_email": False}) is False


# ---------------------------------------------------------------------------
# 4) _send 按加密方式选择 SMTP 类并调用 login/sendmail
# ---------------------------------------------------------------------------

class _FakeConn:
    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port
        self.logged_in = False
        self.starttls_called = False
        self.sent = None
        self.closed = False

    def login(self, user, pwd):
        self.logged_in = True
        self.user = user
        self.pwd = pwd

    def starttls(self, context=None):
        self.starttls_called = True

    def sendmail(self, frm, to, msg):
        self.sent = (frm, to, msg)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.closed = True


def test_send_routing():
    def make_provider(cfg):
        return {"email": cfg}

    # SSL
    cfg_ssl = {"enabled": True, "smtp_host": "s.x.com", "port": 465,
               "security": ts.EmailNotifier.SECURITY_SSL,
               "username": "u", "password": "p", "sender": "n@x.com",
               "default_recipients": "def@x.com"}
    notifier = ts.EmailNotifier(settings_provider=lambda: make_provider(cfg_ssl), on_log=_noop)
    conn = _FakeConn("s.x.com", 465)
    # 修订 64：生产代码传 context=smtp_ssl_context()，mock 需接收该关键字
    ts.smtplib.SMTP_SSL = lambda host, port, timeout=None, context=None: conn
    notifier._send("主题", "正文", ["a@x.com"], cfg_ssl)
    assert conn.logged_in and conn.user == "u" and conn.pwd == "p"
    assert conn.sent and conn.sent[1] == ["a@x.com"]

    # 无加密
    cfg_none = dict(cfg_ssl, security=ts.EmailNotifier.SECURITY_NONE, port=25)
    conn2 = _FakeConn("s.x.com", 25)
    ts.smtplib.SMTP = lambda host, port, timeout=None: conn2
    notifier._send("主题", "正文", ["a@x.com"], cfg_none)
    assert conn2.logged_in and conn2.sent

    # STARTTLS（需 ssl.create_default_context）
    cfg_tls = dict(cfg_ssl, security=ts.EmailNotifier.SECURITY_STARTTLS, port=587)
    conn3 = _FakeConn("s.x.com", 587)
    ts.smtplib.SMTP = lambda host, port, timeout=None: conn3
    # 修订 64：smtp_ssl_context() 内部调 create_default_context() 并设属性，
    # mock 必须返回真 context（返回 None 会 .set_ciphers 报错）
    notifier._send("主题", "正文", ["a@x.com"], cfg_tls)
    assert conn3.starttls_called and conn3.logged_in and conn3.sent


# ---------------------------------------------------------------------------
# 5) TaskExecutor 在『执行时 / 完成后』调用 on_notify
# ---------------------------------------------------------------------------

def _make_email_task(now, notify_email):
    hhmm = f"{now.hour:02d}:{now.minute:02d}"
    return {
        "id": 999001, "enabled": True, "name": "邮件测试任务", "action": "显示提醒",
        "args": "提醒内容", "time": hhmm, "repeat": "interval", "days": [],
        "every_n": 1, "start_date": now.date().isoformat(), "exclude_weekends": False,
        "notify_email": notify_email, "notify_on_start": True, "notify_on_complete": True,
        "email_recipients": "to@x.com",
    }


def test_executor_notify_routing(monkeypatch):
    # 屏蔽漏跑检测，避免走补跑分支（用 monkeypatch 避免类属性泄漏到其它测试）
    monkeypatch.setattr(
        ts.TaskExecutor, "_is_missed",
        staticmethod(lambda task, now: False))

    now = datetime.datetime.now()
    task = _make_email_task(now, True)
    calls = []

    def on_notify(t, stage, success, detail):
        calls.append((stage, success))

    ex = ts.TaskExecutor(
        get_tasks_callback=lambda: [task],
        on_warning=None, on_reminder=_noop, on_executed=_noop,
        on_skip=_noop, on_log=_noop, on_catchup=None, on_notify=on_notify,
    )
    ex.start()
    try:
        for _ in range(50):
            if any(s == "complete" for s, _ in calls):
                break
            ts.time.sleep(0.1)
    finally:
        ex.stop()
        ex.join(timeout=2)

    stages = [s for s, _ in calls]
    assert "start" in stages, f"应触发 start 通知，实际: {calls}"
    assert "complete" in stages, f"应触发 complete 通知，实际: {calls}"
    assert any(s == "complete" and ok for s, ok in calls), f"complete 应成功: {calls}"


def test_executor_notify_skipped_when_disabled(monkeypatch):
    monkeypatch.setattr(
        ts.TaskExecutor, "_is_missed",
        staticmethod(lambda task, now: False))

    now = datetime.datetime.now()
    task = _make_email_task(now, False)
    calls = []

    def on_notify(t, stage, success, detail):
        calls.append(stage)

    ex = ts.TaskExecutor(
        get_tasks_callback=lambda: [task],
        on_warning=None, on_reminder=_noop, on_executed=_noop,
        on_skip=_noop, on_log=_noop, on_catchup=None, on_notify=on_notify,
    )
    ex.start()
    try:
        for _ in range(40):
            ts.time.sleep(0.1)
    finally:
        ex.stop()
        ex.join(timeout=2)
    assert calls == [], f"未开启邮件的任务不应触发通知，实际: {calls}"


# ---------------------------------------------------------------------------
# 6) P0-2：send_test 异步（后台线程 + on_result 回调，不阻塞 UI）
# ---------------------------------------------------------------------------

def test_send_test_async_returns_none_and_calls_callback(monkeypatch):
    notifier = ts.EmailNotifier(settings_provider=lambda: {"email": _cfg()}, on_log=_noop)
    captured = []
    # 不发真实邮件
    monkeypatch.setattr(notifier, "_send", lambda *a, **k: None)

    # 同步路径（无 on_result）仍返回字符串，保持向后兼容
    sync = notifier.send_test("a@x.com")
    assert isinstance(sync, str) and "已发送" in sync, sync

    # 异步路径：立即返回 None，结果经 on_result 在后台线程回传
    ret = notifier.send_test("a@x.com", on_result=captured.append)
    assert ret is None
    for _ in range(60):
        if captured:
            break
        ts.time.sleep(0.05)
    assert captured, "on_result 应被后台线程调用"
    assert "已发送" in captured[0], captured[0]


def test_send_test_async_reports_disabled(monkeypatch):
    notifier = ts.EmailNotifier(settings_provider=lambda: {"email": _cfg(enabled=False)},
                                 on_log=_noop)
    captured = []
    ret = notifier.send_test("a@x.com", on_result=captured.append)
    assert ret is None
    # 禁用态：同步分支也会立即回调（无需发信）
    assert captured and "未开启" in captured[0], captured


# ---------------------------------------------------------------------------
# 7) P0-3：executor 对仅存在于 PATH 的命令不应静默跳过
# ---------------------------------------------------------------------------

def test_executor_runs_path_only_command(monkeypatch):
    monkeypatch.setattr(
        ts.TaskExecutor, "_is_missed", staticmethod(lambda t, now: False))

    calls = []

    class _FakePopen:
        def __init__(self, args, **kw):
            calls.append(args)
            self.pid = 12345  # executor._start_program 会读取 proc.pid

        def wait(self, *a, **k):
            return 0

        def poll(self, *a, **k):
            return 0

        def communicate(self, *a, **k):
            return (b"", b"")

        stdout = None
        stderr = None
        returncode = 0

    monkeypatch.setattr(executor_mod.subprocess, "Popen", _FakePopen)
    # 关键：路径不在磁盘，但 shutil.which 解析到 PATH 命令 → 不应被静默跳过
    monkeypatch.setattr(
        executor_mod.shutil, "which",
        lambda p: r"C:\Windows\System32\cmd.exe" if p == "myfakecmd" else None)

    now = datetime.datetime.now()
    task = _make_email_task(now, False)  # 关邮件，避免通知线程干扰判定
    task = dict(task, id=777001, name="PATH命令任务", action="启动", path="myfakecmd",
                time=f"{now.hour:02d}:{now.minute:02d}", repeat="interval", every_n=1)

    ex = ts.TaskExecutor(
        get_tasks_callback=lambda: [task],
        on_warning=None, on_reminder=_noop, on_executed=_noop,
        on_skip=_noop, on_log=_noop, on_catchup=None, on_notify=_noop,
    )
    ex.start()
    try:
        for _ in range(60):
            if calls:
                break
            ts.time.sleep(0.1)
    finally:
        ex.stop()
        ex.join(timeout=2)
    assert calls, "PATH 命令(myfakecmd) 不应被静默跳过，应尝试启动"


# ---------------------------------------------------------------------------
# 8) 构建修订 33 / 方案A：完成通知模板与完成监听线程
# ---------------------------------------------------------------------------

def test_build_message_completion_template():
    task = {
        "name": "夜间备份", "action": "启动",
        "notify_complete_subject": "【完成】{name} 退出码 {exit_code} 耗时 {duration}",
        "notify_complete_body": "任务 {name} 于 {time} {status}\n输出尾部:\n{stdout}",
        "_exit_code": 0, "_duration": 12, "_stdout": "done\nok",
    }
    subj, body = ts.EmailNotifier.build_message(task, "complete", True, "")
    assert subj == "【完成】夜间备份 退出码 0 耗时 12秒", subj
    assert "任务 夜间备份 于" in body
    assert "{stdout}" not in body and "done" in body and "ok" in body


def test_build_message_completion_default_appends_exit_info():
    # 无模板时，默认完成正文应附上退出码/耗时/输出尾部（仅当被注入）
    task = {"name": "x", "action": "启动", "_exit_code": 2, "_duration": 5,
            "_stdout": "err line"}
    subj, body = ts.EmailNotifier.build_message(task, "complete", False, "崩了")
    assert "退出码：2" in body
    assert "耗时：5秒" in body
    assert "输出尾部：" in body and "err line" in body
    assert "详情：崩了" in body


class _FakeProc:
    """极简 Popen 替身：wait 返回预设退出码；可挂 _capture_file 模拟输出捕获。"""
    def __init__(self, rc=0, capture_file=None):
        self._rc = rc
        self._capture_file = capture_file
        self.pid = 99999
        self.last_timeout = None  # 记录 _completion_watcher 传入的 wait(timeout=)

    def wait(self, timeout=None):
        self.last_timeout = timeout
        return self._rc


def _make_watcher_executor(task):
    notifies, histories, fails = [], [], []

    def on_notify(t, stage, success, detail):
        d = dict(t)
        d["_notify_detail"] = detail  # 便于断言完成邮件 detail 文案
        notifies.append((stage, success, d))

    def on_history(t, result, detail, source):
        histories.append((result, detail))

    def on_fail(t, detail):
        fails.append(detail)

    ex = ts.TaskExecutor(
        get_tasks_callback=lambda: [task],
        on_warning=None, on_reminder=_noop, on_executed=_noop,
        on_skip=_noop, on_log=_noop, on_catchup=None,
        on_notify=on_notify, on_fail=on_fail, on_history=on_history,
    )
    return ex, notifies, histories, fails


def test_completion_watcher_always_sends_with_exit_code():
    task = {"name": "批处理", "action": "启动", "notify_email": True,
            "notify_on_complete": True, "wait_for_exit": True,
            "notify_trigger": "总是"}
    ex, notifies, histories, fails = _make_watcher_executor(task)
    ex._completion_watcher(task, _FakeProc(rc=3))
    assert len(notifies) == 1
    stage, success, ext = notifies[0]
    assert stage == "complete" and success is False
    assert ext["_exit_code"] == 3
    assert histories and histories[0][0] == "fail"
    assert fails  # 退出码≠0 弹失败气泡


def test_completion_watcher_trigger_success_only():
    # 仅成功：退出码0 才发；退出码1 不发
    task = {"name": "t", "action": "启动", "notify_email": True,
            "notify_on_complete": True, "wait_for_exit": True,
            "notify_trigger": "仅成功(退出码0)"}
    ex, notifies, _, _ = _make_watcher_executor(task)
    ex._completion_watcher(task, _FakeProc(rc=0))
    assert len(notifies) == 1 and notifies[0][1] is True

    ex2, notifies2, _, _ = _make_watcher_executor(task)
    ex2._completion_watcher(task, _FakeProc(rc=1))
    assert notifies2 == [], "仅成功模式：退出码≠0 不应发信"


def test_completion_watcher_trigger_failure_only():
    task = {"name": "t", "action": "启动", "notify_email": True,
            "notify_on_complete": True, "wait_for_exit": True,
            "notify_trigger": "仅失败(退出码≠0)"}
    ex, notifies, _, _ = _make_watcher_executor(task)
    ex._completion_watcher(task, _FakeProc(rc=0))
    assert notifies == [], "仅失败模式：退出码0 不应发信"
    ex2, notifies2, _, _ = _make_watcher_executor(task)
    ex2._completion_watcher(task, _FakeProc(rc=1))
    assert len(notifies2) == 1 and notifies2[0][1] is False


def test_completion_watcher_captures_output_tail(tmp_path):
    log = tmp_path / "out.log"
    log.write_text("line1\nline2\nline3\nline4\nline5\n", encoding="utf-8")
    task = {"name": "t", "action": "启动", "notify_email": True,
            "notify_on_complete": True, "wait_for_exit": True,
            "notify_trigger": "总是", "capture_output": True, "stdout_tail": 3}
    ex, notifies, _, _ = _make_watcher_executor(task)
    ex._completion_watcher(task, _FakeProc(rc=0, capture_file=str(log)))
    assert notifies, "应发信"
    ext = notifies[0][2]
    # 仅末尾 3 行
    assert "line1" not in ext["_stdout"]
    assert "line3" in ext["_stdout"] and "line5" in ext["_stdout"]


# ---------------------------------------------------------------------------
# V1.0.42（方案A+D）：视为成功的退出码白名单 + 三态状态文案
# ---------------------------------------------------------------------------

def test_parse_success_codes():
    f = executor_mod._parse_success_codes
    assert f("0") == [0]
    assert f("0,255") == [0, 255]
    assert f("") == [0]
    assert f("  0 ; 255 , 1 ") == [0, 255, 1]
    assert f("0, 0xC000013A") == [0, 3221225786]
    assert f("abc, 255") == [255]          # 非法项丢弃，合法项保留
    assert f("xyz") == [0]                  # 全非法回退 [0]


def test_completion_watcher_whitelist_treats_255_as_normal():
    # BK166 场景：批处理末行 ssh 返回 255，但用户把它列入白名单
    task = {"name": "BK166", "action": "启动", "notify_email": True,
            "notify_on_complete": True, "wait_for_exit": True,
            "notify_trigger": "总是", "success_codes": "0,255"}
    ex, notifies, histories, fails = _make_watcher_executor(task)
    ex._completion_watcher(task, _FakeProc(rc=255))
    assert len(notifies) == 1
    stage, success, ext = notifies[0]
    assert stage == "complete"
    assert success is True, "白名单内的 255 应视为成功"
    assert ext["_exit_status"] == "ended_ok"
    # detail 注记（on_notify 的 detail 字符串已存入 ext["_notify_detail"]）
    assert "已按约定视为正常" in notifies[0][2]["_notify_detail"], "完成邮件 detail 应标注『已按约定视为正常』"
    assert histories and histories[0][0] == "success", "运行历史记成功"
    assert not fails, "白名单内不弹失败气泡"


def test_completion_watcher_whitelist_still_fails_real_error():
    # 白名单 0,255，但真实异常退出码 1 -> 仍判失败
    task = {"name": "BK166", "action": "启动", "notify_email": True,
            "notify_on_complete": True, "wait_for_exit": True,
            "notify_trigger": "总是", "success_codes": "0,255"}
    ex, notifies, histories, fails = _make_watcher_executor(task)
    ex._completion_watcher(task, _FakeProc(rc=1))
    stage, success, ext = notifies[0]
    assert success is False
    assert ext["_exit_status"] == "failed"
    assert histories[0][0] == "fail"
    assert fails, "真实失败仍弹气泡"


def test_completion_watcher_default_still_fails_255():
    # 未配置白名单（默认仅 0）：255 仍判失败（回归守护）
    task = {"name": "t", "action": "启动", "notify_email": True,
            "notify_on_complete": True, "wait_for_exit": True,
            "notify_trigger": "总是"}
    ex, notifies, histories, fails = _make_watcher_executor(task)
    ex._completion_watcher(task, _FakeProc(rc=255))
    assert notifies[0][1] is False
    assert notifies[0][2]["_exit_status"] == "failed"


def test_completion_watcher_wait_timeout_passed_to_wait():
    # 防卡死超时（V1.0.42）：wait_timeout 应作为 wait(timeout=) 传入
    task = {"name": "t", "action": "启动", "notify_email": True,
            "notify_on_complete": True, "wait_for_exit": True,
            "notify_trigger": "总是", "wait_timeout": 5}
    ex, _, _, _ = _make_watcher_executor(task)
    proc = _FakeProc(rc=0)
    ex._completion_watcher(task, proc)
    assert proc.last_timeout == 5, "wait_timeout 应作为 wait(timeout=) 传入"


def test_build_message_three_state_ended_ok():
    # 方案D：白名单内非 0 退出码的邮件文案
    task = {"name": "BK166", "action": "启动",
            "_exit_status": "ended_ok", "_exit_code": 255}
    subj, body = ts.EmailNotifier.build_message(
        task, "complete", True, "退出码 255（已按约定视为正常）")
    assert "执行结束" in subj and "255" in subj and "已按约定视为正常" in subj
    assert "已正常结束" in body
    assert "状态：已正常结束" in body


def test_build_message_three_state_success_and_failed_unchanged():
    ok = {"name": "t", "action": "启动", "_exit_status": "success", "_exit_code": 0}
    s_subj, s_body = ts.EmailNotifier.build_message(ok, "complete", True, "")
    assert "执行成功" in s_subj and "状态：成功" in s_body

    bad = {"name": "t", "action": "启动", "_exit_status": "failed", "_exit_code": 1}
    b_subj, b_body = ts.EmailNotifier.build_message(bad, "complete", False, "崩了")
    assert "执行失败" in b_subj and "状态：失败" in b_body
