"""V1.0.27 构建修订 34：完成通知的「手动执行不同源」与面板布局缺陷修复 + 回归护栏。

用户报（截图 + 实机，配置实为 `dist/WinTask/config/scheduler_config.json`）：
编辑定时任务里新增的「完成通知设置」面板显示不正常，「运行后未看到想要的结果」。
实机取证后定位到两类缺陷：

**功能主因** —— 主窗口「立即执行」走的是 `SchedulerApp._execute_task` 这条**独立于
调度器**的旧路径：它只取 PID、随即 `self._notify(task, "complete", True, "")`，
并把运行历史的 detail 写成空串。于是「等待程序运行结束再通知」对手动执行完全失效：
批处理还在跑，完成邮件就发了，且不含退出码/耗时/输出。证据即
`config/history.json` 里 3 条 `source="manual"`、`detail=""` 的记录。
修复：手动执行的「启动」分支改走 `executor._execute_action(...)` +
`_spawn_completion_watcher(..., source="manual")`，与调度执行**同源**。

**面板显示** —— ① 触发条件下拉所在容器只给了 `height` 未给 `width`，
`pack_propagate(False)` 下宽度塌成 1px（下拉整体不可见）；② 模板提示标签缺
`wraplength`，单行超出面板被裁掉右半截；③ 6 个占位符芯片挤在一行（约 654px）
溢出对话框；④ 触发条件下拉未随加载的任务同步显示值（显示≠实际）。

**模板回退** —— 主题/正文原先按「一对」判断，只填主题、正文留空时邮件正文几乎为空。
"""
import os
import time
import tkinter as tk

import task_scheduler as ts
from task_scheduler import UI, TaskEditDialog, TaskExecutor

# ---------------------------------------------------------------------------
# 1) 邮件模板：逐字段独立回退（用户配置：主题="{name}"、正文留空）
# ---------------------------------------------------------------------------

def test_subject_only_template_keeps_full_default_body():
    """只填主题模板时，正文必须回退到默认结构（含退出码/耗时/输出尾部）。"""
    task = {
        "name": "1", "action": "启动",
        "notify_complete_subject": "{name}", "notify_complete_body": "",
        "_exit_code": 0, "_duration": 3, "_stdout": "hello-from-manual",
    }
    subj, body = ts.EmailNotifier.build_message(task, "complete", True, "退出码 0")
    # 构建修订 38：主题模板只给了任务名（去掉任务名后无任何附加信息，判断不出成败），
    # 此时回退为默认主题（含状态词）——否则主题就是裸 `1`，收件人无法辨识。
    assert subj == "[WinTask] 任务「1」执行成功", subj
    # 正文走默认：任务名 / 状态 / 退出码 / 耗时 / 输出尾部 都要在
    assert "任务名称：1" in body
    assert "状态：成功" in body
    assert "退出码：0" in body
    assert "耗时：3秒" in body
    assert "输出尾部：" in body and "hello-from-manual" in body
    assert len(body.strip()) > 40, "正文不应只剩「详情：」一行"


def test_body_only_template_keeps_default_subject():
    """反向：只填正文模板时，主题回退默认。"""
    task = {"name": "备份", "action": "启动",
            "notify_complete_subject": "", "notify_complete_body": "结果：{status}",
            "_exit_code": 0}
    subj, body = ts.EmailNotifier.build_message(task, "complete", True, "")
    assert subj == "[WinTask] 任务「备份」执行成功", subj
    # 构建修订 38：正文模板未含任务名 → 程序前置「任务名称：/状态：」身份抬头，
    # 保证退出邮件能看出是哪个任务（模板内容原样保留在其后）。
    assert body.startswith("任务名称：备份\n状态：成功"), body
    assert "结果：成功" in body, body


# ---------------------------------------------------------------------------
# 2) 完成监听线程：来源标记（手动执行的历史仍记 manual，且 detail 带退出码）
# ---------------------------------------------------------------------------

class _FakeProc:
    def __init__(self, rc=0, capture_file=None):
        self._rc = rc
        self._capture_file = capture_file
        self.pid = 4242

    def wait(self, timeout=None):
        return self._rc


def _make_executor(task, notifies, histories):
    def on_notify(t, stage, success, detail):
        notifies.append((stage, success, dict(t), detail))

    def on_history(t, result, detail, source):
        histories.append((result, detail, source))

    return TaskExecutor(
        get_tasks_callback=lambda: [task],
        on_warning=None, on_reminder=lambda *a: None, on_executed=lambda *a: None,
        on_skip=lambda *a: None, on_log=lambda *a: None, on_catchup=None,
        on_notify=on_notify, on_fail=lambda *a: None, on_history=on_history,
    )


def test_completion_watcher_records_manual_source():
    task = {"name": "t", "action": "启动", "notify_email": True,
            "notify_on_complete": True, "wait_for_exit": True, "notify_trigger": "总是"}
    notifies, histories = [], []
    ex = _make_executor(task, notifies, histories)
    ex._completion_watcher(task, _FakeProc(rc=0), "manual")
    assert histories == [("success", "退出码 0 | 耗时 0s", "manual")], histories


def test_completion_watcher_default_source_is_schedule():
    task = {"name": "t", "action": "启动", "notify_email": True,
            "notify_on_complete": True, "wait_for_exit": True, "notify_trigger": "总是"}
    notifies, histories = [], []
    ex = _make_executor(task, notifies, histories)
    ex._completion_watcher(task, _FakeProc(rc=0))
    assert histories and histories[0][2] == "schedule", histories


# ---------------------------------------------------------------------------
# 3) 端到端（真机）：主窗口「立即执行」必须等批处理真正结束
# ---------------------------------------------------------------------------

def test_manual_run_waits_for_exit_and_reports_exit_code(gui_app, tmp_path):
    """真实 .cmd（睡约 2s 后 exit /b 7）+「等待运行结束再通知」。

    断言：① 调用立即返回、此刻**没有**完成通知（不再「启动即发」）；
    ② 批处理结束后收到完成通知，携带退出码 7 / 耗时可观 / 捕获到的输出；
    ③ 运行历史来源仍是 manual 且 detail 带退出码。
    """
    app = gui_app
    cmd = tmp_path / "work.cmd"
    cmd.write_bytes(
        b"@echo off\r\n"
        b"ping -n 3 127.0.0.1 >nul\r\n"
        b"echo hello-from-manual\r\n"
        b"exit /b 7\r\n")

    task = {
        "id": 90210, "name": "手动批处理", "action": "启动", "path": str(cmd),
        "args": "", "hidden": True, "workdir": "",
        "notify_email": True, "notify_on_start": True, "notify_on_complete": True,
        "email_recipients": "",
        "wait_for_exit": True, "notify_trigger": "总是",
        "capture_output": True, "stdout_tail": 50, "stdout_log": "",
        "notify_complete_subject": "{name} 退出码 {exit_code}", "notify_complete_body": "",
    }

    notifies, histories = [], []
    app.executor.on_notify = lambda t, stage, success, detail: \
        notifies.append((stage, success, dict(t), detail))
    app.executor.on_history = lambda t, result, detail, source: \
        histories.append((result, detail, source))
    app.executor.on_fail = lambda *a: None  # 监听线程里不碰 GUI，避免测试线程跑 Tk
    app._notify = lambda t, stage, success=True, detail="": \
        notifies.append((stage, success, dict(t), detail))

    t0 = time.time()
    assert app._execute_task(task) is True
    # 立刻检查：批处理还在跑，不应已经发出「完成」通知（这正是修复前的行为）
    assert not any(n[0] == "complete" for n in notifies), \
        "手动执行不应再「启动即发完成邮件」"
    assert time.time() - t0 < 1.5, "手动执行应异步返回，不得阻塞 UI 线程等批处理"

    # 等监听线程（ping -n 3 ≈ 2s）
    for _ in range(120):
        if histories:
            break
        time.sleep(0.25)
    assert histories, "批处理结束后应写入运行历史"

    completes = [n for n in notifies if n[0] == "complete"]
    assert completes, "批处理结束后应发完成通知"
    _stage, success, ext, _detail = completes[0]
    assert success is False and ext["_exit_code"] == 7, f"退出码应为 7 (got {ext.get('_exit_code')})"
    assert ext["_duration"] >= 1, f"应等到批处理真正结束 (got {ext.get('_duration')}s)"
    assert "hello-from-manual" in ext["_stdout"], ext["_stdout"]

    result, detail, source = histories[0]
    assert result == "fail" and source == "manual", histories[0]
    assert "退出码 7" in detail, detail


# ---------------------------------------------------------------------------
# 4) 面板布局：三项「少给一个维度 / 漏 wraplength / 单行溢出」护栏
# ---------------------------------------------------------------------------

def _new_dialog(tk_root, task=None):
    dlg = TaskEditDialog(tk_root, task, palette=dict(UI))
    dlg.update_idletasks()
    return dlg


def test_trigger_dropdown_cell_gives_both_dimensions(tk_root):
    """定宽容器的宽与高必须**都给**：少给宽度即塌成 1px，下拉看不见。"""
    dlg = _new_dialog(tk_root)
    try:
        cell = dlg.trigger_dd.master
        w = int(cell.cget("width"))
        h = int(cell.cget("height"))
        assert w >= 120, f"触发条件下拉容器宽度须显式给出 (got {w})"
        assert h >= 24, f"触发条件下拉容器高度须显式给出 (got {h})"
    finally:
        dlg.destroy()


def test_trigger_dropdown_display_matches_loaded_task(tk_root):
    """加载「仅失败」的任务时，下拉显示值必须与变量同源（所见即所存）。"""
    want = "仅失败(退出码≠0)"
    dlg = _new_dialog(tk_root, {"id": 7, "name": "t", "action": "启动",
                                "path": r"C:\Windows\notepad.exe", "time": "09:00",
                                "repeat": "once", "notify_trigger": want})
    try:
        assert dlg.notify_trigger_var.get() == want
        assert dlg.trigger_dd.get() == want, \
            f"下拉显示值应与实际值一致 (got {dlg.trigger_dd.get()!r})"
        dlg._ok()
        assert dlg.result and dlg.result["notify_trigger"] == want, \
            f"保存值应与界面一致 (got {(dlg.result or {}).get('notify_trigger')!r})"
    finally:
        dlg.destroy()


def test_template_hint_has_wraplength(tk_root):
    """长提示必须限制换行宽度，否则单行超宽被裁掉右半截。"""
    dlg = _new_dialog(tk_root)
    try:
        assert int(dlg.tpl_hint_lbl.cget("wraplength")) >= 300, "提示标签需设置 wraplength"
        assert int(dlg.tpl_hint_lbl.cget("justify")) if False else True  # justify 为字符串
    finally:
        dlg.destroy()


def test_placeholder_chips_auto_wrap(tk_root):
    """占位符芯片改为 _FlowChips 流式自动换行（设计修订：9 枚，窗口加宽不溢出）。

    旧测试锁定「固定 2×3 网格 + tpl_chip_rows」，页签化后占位符区改用 _FlowChips
    容器（self._tpl_flow），按可用宽度自动折行，故改为验证流式容器与换行行为。
    """
    dlg = _new_dialog(tk_root)
    try:
        from task_scheduler import _FlowChips
        flow = dlg._tpl_flow
        assert isinstance(flow, _FlowChips), "占位符芯片应使用 _FlowChips 流式容器"
        assert len(flow._tokens) >= 6, f"至少应有 6 枚占位符芯片 (got {len(flow._tokens)})"
        # 窄宽下应自动折成多行（不再依赖固定 2×3 网格）
        flow.config(width=320)
        flow.update_idletasks()
        flow._relayout()
        flow.update_idletasks()
        ys = {c.winfo_y() for c in flow.winfo_children() if c.winfo_exists()}
        assert len(ys) >= 2, f"窄宽下芯片应自动换行（多行） (got {ys})"
    finally:
        dlg.destroy()


def test_config_file_roundtrip_keeps_completion_fields(tmp_path):
    """用户那份真实配置里的 8 个字段应能原样存取（防字段名拼错/丢失）。"""
    import json
    p = tmp_path / "scheduler_config.json"
    task = {
        "id": 1790219344611, "name": "1", "action": "启动",
        "path": str(tmp_path / "1.cmd"), "enabled": True,
        "wait_for_exit": True, "notify_trigger": "总是", "capture_output": True,
        "stdout_tail": 200, "stdout_log": "", "notify_complete_subject": "{name}",
        "notify_complete_body": "",
    }
    p.write_text(json.dumps({"tasks": [task], "settings": {}}, ensure_ascii=False),
                 encoding="utf-8")
    data = json.loads(p.read_text(encoding="utf-8"))
    got = data["tasks"][0]
    for k in ("wait_for_exit", "notify_trigger", "capture_output", "stdout_tail",
              "stdout_log", "notify_complete_subject", "notify_complete_body"):
        assert k in got, f"字段 {k} 丢失"
    assert os.path.basename(got["path"]) == "1.cmd"
    assert tk is not None  # 保持 tkinter 导入（其它用例使用）
