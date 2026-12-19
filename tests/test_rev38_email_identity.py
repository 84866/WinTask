"""构建修订 38：完成（退出）邮件的「任务标识兜底」与退出码语义化。

用户报：任务运行时的「开始执行」邮件能看出任务名，但**退出邮件**看不出是哪个任务——
实机取证（`WinTask_v1.0.32/WinTask/config/scheduler_config.json`）：

    任务 name="1" / action="启动" / path="D:\\1.CMD"
    notify_complete_subject = "{name}"      -> 主题渲染成裸 `1`
    notify_complete_body    = "{exit_code}" -> 正文渲染成裸 `3221225786`

根因：任务级完成模板**整段替换**了默认主题与正文（而「开始执行」邮件不受模板影响，
走默认结构，所以能看出任务名）。且 `3221225786` = 0xC000013A（STATUS_CONTROL_C_EXIT，
日志里输出末行是 `^C`，即那次任务被人工 Ctrl+C 中断），一串数字毫无可读性。

修复（模板仍可自定义，但不得让邮件失去任务标识）：
  主题 ① 含任务名且有附加信息 → 尊重模板；② 只给任务名 → 回退默认主题（含状态词）；
       ③ 不含任务名 → 前置 `任务「{name}」`；④ 留空 → 默认主题。
  正文 不含任务名 → 前置「任务名称：/状态：」身份抬头。
  退出码统一经 `format_exit_code` 渲染，NTSTATUS 型大数给出可读说明。
"""
import notifier as notifier_mod
import task_scheduler as ts


# ---------------------------------------------------------------------------
# 1) 主题：四类模板都必须留下任务标识
# ---------------------------------------------------------------------------

def test_subject_template_only_task_name_falls_back_to_default():
    """① 主题模板只给任务名（判断不出成败）→ 回退默认主题（含状态词）。"""
    task = {"name": "1", "action": "启动", "notify_complete_subject": "{name}",
            "notify_complete_body": "", "_exit_code": 3221225786, "_duration": 25}
    subj, _ = ts.EmailNotifier.build_message(
        task, "complete", False, "退出码 3221225786")
    assert subj == "[WinTask] 任务「1」执行失败", subj


def test_subject_template_without_task_name_gets_identity_prefix():
    """② 主题模板不含任务名 → 前置 `任务「name」`（保留模板内容；自定义主题不加品牌前缀）。"""
    task = {"name": "1", "action": "启动",
            "notify_complete_subject": "退出码 {exit_code}"}
    subj, _ = ts.EmailNotifier.build_message(task, "complete", False, "x")
    assert subj == "任务「1」 退出码 N/A", subj


def test_subject_template_with_name_and_extra_info_is_respected():
    """③ 主题模板已含任务名且有附加信息 → 原样尊重（不画蛇添足）。"""
    task = {"name": "夜间备份", "action": "启动",
            "notify_complete_subject": "【完成】{name} 退出码 {exit_code}",
            "_exit_code": 0}
    subj, _ = ts.EmailNotifier.build_message(task, "complete", True, "")
    assert subj == "【完成】夜间备份 退出码 0", subj


def test_subject_default_when_template_empty():
    """④ 主题模板留空 → 默认主题（含任务名与状态）。"""
    task = {"name": "备份", "action": "启动", "notify_complete_subject": "",
            "_exit_code": 0}
    subj, _ = ts.EmailNotifier.build_message(task, "complete", True, "")
    assert subj == "[WinTask] 任务「备份」执行成功", subj


def test_subject_keeps_host_prefix_with_identity_fallback():
    """主机标识前缀与「任务标识兜底」可共存（真实现场：host_in_subject=True）。"""
    task = {"name": "1", "action": "启动", "notify_complete_subject": "{name}",
            "_exit_code": 1}
    hi = {"label": "10.11.3.73", "in_subject": True, "in_body": False}
    subj, _ = ts.EmailNotifier.build_message(task, "complete", False, "退出码 1", hi)
    assert subj == "【10.11.3.73】任务「1」执行失败", subj


# ---------------------------------------------------------------------------
# 2) 正文：模板缺任务名 → 前置身份抬头
# ---------------------------------------------------------------------------

def test_body_template_without_name_gets_identity_header():
    task = {"name": "1", "action": "启动", "notify_complete_body": "{exit_code}",
            "_exit_code": 3221225786}
    _, body = ts.EmailNotifier.build_message(task, "complete", False, "退出码 3221225786")
    assert body.startswith("任务名称：1\n状态：失败"), body
    assert "3221225786" in body


def test_body_template_with_name_is_respected():
    task = {"name": "备份", "action": "启动",
            "notify_complete_body": "任务 {name} 结果 {status}"}
    _, body = ts.EmailNotifier.build_message(task, "complete", True, "")
    assert body.startswith("任务 备份 结果 成功"), body
    assert not body.startswith("任务名称："), body


def test_body_default_unchanged_when_no_template():
    task = {"name": "x", "action": "启动", "_exit_code": 0, "_duration": 2,
            "_stdout": "line"}
    _, body = ts.EmailNotifier.build_message(task, "complete", True, "")
    assert body.startswith("WinTask 邮件通知\n任务名称：x"), body
    assert "状态：成功" in body and "耗时：2秒" in body


def test_body_template_only_name_falls_back_to_default():
    """正文模板只给了任务名（如 `{name}`）→ 用默认正文（含状态/退出码/耗时）。"""
    task = {"name": "1", "action": "启动", "notify_complete_body": "{name}",
            "_exit_code": 0, "_duration": 4}
    _, body = ts.EmailNotifier.build_message(task, "complete", True, "")
    assert body.startswith("WinTask 邮件通知"), body
    assert "状态：成功" in body and "退出码：0" in body and "耗时：4秒" in body


# ---------------------------------------------------------------------------
# 3) 任务名判定必须用「词边界」，不能用子串包含
# ---------------------------------------------------------------------------

def test_mentions_name_requires_word_boundary_for_short_names():
    """任务名「1」不应被退出码 ``3221225786`` 里的数字 1「蹭到」。"""
    assert notifier_mod.mentions_name("3221225786", "1") is False
    assert notifier_mod.mentions_name("任务 1 执行失败", "1") is True
    assert notifier_mod.mentions_name("[1]", "1") is True
    assert notifier_mod.mentions_name("夜间备份完成", "夜间备份") is True
    assert notifier_mod.mentions_name("", "1") is False
    assert notifier_mod.mentions_name("任意文本", "") is False


# ---------------------------------------------------------------------------
# 4) {id} 占位符（同名任务可区分）
# ---------------------------------------------------------------------------

def test_id_placeholder_available():
    task = {"id": 1789623335486, "name": "1", "action": "启动",
            "notify_complete_subject": "任务 {name}（#{id}）"}
    subj, _ = ts.EmailNotifier.build_message(task, "complete", False, "x")
    assert "1789623335486" in subj, subj


# ---------------------------------------------------------------------------
# 5) 退出码语义化
# ---------------------------------------------------------------------------

def test_explain_exit_code():
    assert notifier_mod.explain_exit_code(0) == "", "0 = 成功，不需要说明"
    assert notifier_mod.explain_exit_code(None) == ""
    assert notifier_mod.explain_exit_code("abc") == ""
    note = notifier_mod.explain_exit_code(3221225786)
    assert "0xC000013A" in note and "中断" in note, note
    assert notifier_mod.explain_exit_code(9009), "cmd 的 9009 应有说明"
    # 未知大数 → 十六进制，便于搜索
    assert notifier_mod.explain_exit_code(3221229999).startswith("0x"), \
        notifier_mod.explain_exit_code(3221229999)
    # 小整数无对照表 → 只给原值
    assert notifier_mod.explain_exit_code(7) == ""


def test_format_exit_code():
    assert notifier_mod.format_exit_code(0) == "0"
    assert notifier_mod.format_exit_code(7) == "7"
    assert notifier_mod.format_exit_code(3221225786).startswith("3221225786（")


def test_default_body_exit_code_has_note():
    task = {"name": "x", "action": "启动", "_exit_code": 3221225786}
    _, body = ts.EmailNotifier.build_message(task, "complete", False, "退出码 3221225786")
    assert "退出码：3221225786（" in body, body
    # 保持既有断言兼容：成功路径仍写作「退出码：0」
    task0 = {"name": "x", "action": "启动", "_exit_code": 0}
    _, body0 = ts.EmailNotifier.build_message(task0, "complete", True, "")
    assert "退出码：0" in body0 and "（" not in body0.split("退出码：0")[1][:1], body0
