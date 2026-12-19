# -*- coding: utf-8 -*-
"""V1.0.53 构建修订 58：邮件耗时从纯秒数改为中文时分秒。

用户诉求：邮件「耗时：204s」要显示成「3分24秒」。
口径（已确认）：省略值为 0 的单位，最大到小时（不换算成天）。
"""
import pytest

import notifier as nf


# ---------------------------------------------------------------- 纯函数

@pytest.mark.parametrize("secs,expect", [
    (0, "0秒"),
    (11, "11秒"),
    (59, "59秒"),
    (60, "1分"),
    (61, "1分1秒"),
    (204, "3分24秒"),       # 用户截图里的 BK166
    (3599, "59分59秒"),
    (3600, "1小时"),
    (3725, "1小时2分5秒"),
    (403200, "112小时"),    # 不换算成天
    (-5, "0秒"),            # 负数夹取
])
def test_format_duration_hms(secs, expect):
    assert nf.format_duration_hms(secs) == expect


@pytest.mark.parametrize("bad", [None, "abc", "", object()])
def test_format_duration_hms_bad_input(bad):
    """脏输入不抛异常，返回原样字符串，绝不让邮件发送失败。"""
    out = nf.format_duration_hms(bad)
    assert isinstance(out, str) and out


# ---------------------------------------------------------------- 邮件正文（默认 + 模板）

def test_complete_body_uses_hms():
    task = {"name": "BK166", "action": "启动", "_exit_code": 255,
            "_duration": 204, "_exit_status": "ended_ok"}
    _, body = nf.EmailNotifier.build_message(task, "complete", True, "")
    assert "耗时：3分24秒" in body
    assert "耗时：204s" not in body


def test_complete_template_placeholder_uses_hms():
    """自定义模板的 {duration} 也必须跟随新格式，不能与默认正文分裂。"""
    task = {"name": "BK166", "action": "启动",
            "notify_complete_subject": "{name} 耗时 {duration}",
            "_duration": 3725}
    subj, _ = nf.EmailNotifier.build_message(task, "complete", True, "")
    assert subj == "BK166 耗时 1小时2分5秒"


def test_start_stage_has_no_duration():
    """开始执行邮件不应出现耗时字段（与旧行为一致）。"""
    task = {"name": "BK166", "action": "启动", "_duration": 204}
    _, body = nf.EmailNotifier.build_message(task, "start", True, "")
    assert "耗时" not in body
