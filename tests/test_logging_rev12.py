# -*- coding: utf-8 -*-
"""V1.0.27 构建修订 12 回归测试。

覆盖三项新增能力：
  1) 专业结构化日志器 AppLogger（格式 / 级别过滤 / 启动·退出 / 按天滚动）；
  2) 底部「保存配置」按钮（存在性 / 主题重着色登记 / 触发落盘）；
  3) 导入后底部操作栏可见性兜底 _ensure_footer_visible（防止导入配置后
     「暂停调度 / 导入导出 / 保存配置」消失导致用户无法继续操作）。

日志行格式（与「执行日志查看器」共用，并被同一正则解析）：
    [YYYY-MM-DD HH:MM:SS.mmm] [LEVEL] [Component] 消息
"""
import datetime as dt
import json
import os
import re

import pytest

import task_scheduler as ts
from theme import UI_DARK


# 与 task_scheduler.py::_show_log_viewer 中解析日志行所用的正则保持一致
# （防止格式漂移到解析器读不出）。
_LOG_LINE_PAT = re.compile(
    r"^\[(\d{4}-\d{2}-\d{2} (\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?))\]\s*\[([A-Za-z]+)\]\s*(.*)$"
)


def _read_log(log_dir):
    """读出 logs/ 目录下全部 .log 文本并按行返回（忽略 errors.log）。"""
    lines = []
    for name in os.listdir(log_dir):
        if name.endswith(".log") and name != "errors.log":
            with open(os.path.join(log_dir, name), "r", encoding="utf-8") as f:
                lines.extend(f.read().splitlines())
    return lines


# ---------- AppLogger：格式 ----------

def test_app_logger_writes_structured_line(tmp_path, monkeypatch):
    """单行必须是 [ts.mmm] [LEVEL] [Component] msg，且能被查看器正则解析。

    AppLogger.info() 不接受 now 参数（仅 _write 接受），故用 monkeypatch
    固定 ts.datetime.now()，让时间戳可确定性断言。
    """
    class _FixedDT:
        @staticmethod
        def now():
            return dt.datetime(2026, 9, 17, 8, 30, 15, 473000)
    monkeypatch.setattr(ts, "datetime", _FixedDT)

    log_dir = str(tmp_path / "logs")
    logger = ts.AppLogger(log_dir)
    logger.info("Task", "示例消息")

    lines = _read_log(log_dir)
    assert len(lines) == 1, lines
    line = lines[0]
    m = _LOG_LINE_PAT.match(line)
    assert m, f"日志行未被查看器正则解析: {line!r}"
    # 正则第 1 捕获组 = 完整时间戳（日期+时间），第 2 捕获组 = 时间子串
    # （与 _show_log_viewer 的解析口径一致：ts 取 group(2)、level 取 group(3)）
    assert m.group(1) == "2026-09-17 08:30:15.473", m.group(1)
    assert m.group(2) == "08:30:15.473", m.group(2)
    assert m.group(3) == "INFO", m.group(3)
    # group4 = 消息（含 [Component] 前缀）
    assert "[Task] 示例消息" == m.group(4), m.group(4)


def test_app_logger_level_filter(tmp_path):
    """低于 min_level 的行不落盘；WARN/ERROR 应落盘。"""
    log_dir = str(tmp_path / "logs")
    logger = ts.AppLogger(log_dir, min_level="WARN")
    logger.debug("X", "debug 应被过滤")
    logger.info("X", "info 应被过滤")
    logger.warning("Y", "warn 应保留")
    logger.error("Z", "error 应保留")

    lines = _read_log(log_dir)
    assert len(lines) == 2, lines
    assert "[WARN]" in lines[0]
    assert "[ERROR]" in lines[1]


def test_app_logger_startup_and_shutdown(tmp_path):
    """启动 / 退出日志带结构化字段，且退出含运行时长。"""
    log_dir = str(tmp_path / "logs")
    logger = ts.AppLogger(log_dir)
    logger.startup(version="V1.0.27", pid=1234, host_id="SRV-A",
                   theme="light", config_file="x.json", log_dir=log_dir)
    logger.shutdown(runtime="1h02m05s", tasks=3, enabled=2)

    lines = _read_log(log_dir)
    assert len(lines) == 2, lines
    assert "WinTask 启动" in lines[0]
    assert "version=V1.0.27" in lines[0] and "host_id=SRV-A" in lines[0]
    assert "WinTask 退出" in lines[1]
    assert "运行时长=1h02m05s" in lines[1]
    assert "tasks=3" in lines[1] and "enabled=2" in lines[1]
    # 两行都应是合法结构
    assert _LOG_LINE_PAT.match(lines[0]) and _LOG_LINE_PAT.match(lines[1])


def test_app_logger_daily_rotation(tmp_path):
    """不同日期的行写入不同的按天文件 logs/YYMMDD.log。"""
    log_dir = str(tmp_path / "logs")
    logger = ts.AppLogger(log_dir)
    logger._write("INFO", "App", "D1", now=dt.datetime(2026, 9, 17, 1, 0, 0))
    logger._write("INFO", "App", "D2", now=dt.datetime(2026, 9, 18, 1, 0, 0))

    files = sorted(n for n in os.listdir(log_dir) if n.endswith(".log"))
    assert files == ["260917.log", "260918.log"], files
    with open(os.path.join(log_dir, "260917.log"), encoding="utf-8") as f:
        assert "D1" in f.read()
    with open(os.path.join(log_dir, "260918.log"), encoding="utf-8") as f:
        assert "D2" in f.read()


def test_log_format_seconds_formatting():
    """运行时长格式化：0s / Nm Ns / NhNmNs / 非法→未知。"""
    assert ts._log_format_seconds(0) == "0s"
    assert ts._log_format_seconds(45) == "45s"
    assert ts._log_format_seconds(65) == "1m05s"
    assert ts._log_format_seconds(3661) == "1h01m01s"
    assert ts._log_format_seconds("非法") == "未知"


# ---------- 底部「保存配置」按钮 ----------

def test_footer_save_button_present_and_registered(gui_app):
    """底部应存在「保存配置」幽灵按钮，且其 bg 随主题切换重着色。"""
    app = gui_app
    assert hasattr(app, "save_btn"), "缺少 save_btn 属性"
    assert app.save_btn.cget("text") == "保存配置"
    assert app.save_btn in app.footer_btns, "save_btn 未登记进 footer_btns（主题重着色会漏）"
    app.root.update_idletasks()
    assert app.save_btn.winfo_manager() == "pack", "保存配置按钮应可见"


def test_footer_save_button_theme_recolor(gui_app):
    """切换暗色主题后，保存配置按钮底色应更新为暗色 surface。"""
    app = gui_app
    app._toggle_theme()
    app.root.update_idletasks()
    assert app.theme_mode == "dark"
    assert app.save_btn.cget("bg") == UI_DARK["surface"], \
        "ghost 按钮底色未随主题切换（主题重着色遗漏）"


def test_footer_save_button_invokes_save(gui_app, isolated_config):
    """点击「保存配置」应把当前任务落盘到 CONFIG_FILE。"""
    app = gui_app
    app.tasks = [{"id": 99, "name": "测试任务", "action": "启动",
                  "path": r"C:\t\a.exe", "args": "", "repeat": "once",
                  "once_date": "2026-09-20", "time": "09:30", "enabled": True}]
    app.save_btn.invoke()
    app.root.update_idletasks()

    cfg = isolated_config / "scheduler_config.json"
    assert cfg.is_file(), "保存后应生成配置文件"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert "tasks" in data and len(data["tasks"]) == 1
    assert data["tasks"][0]["name"] == "测试任务"


# ---------- 导入后底部栏可见性兜底 ----------

def test_ensure_footer_visible_remaps_unmapped_footer(gui_app):
    """若底部 footer 被意外 pack_forget（导入后可能出现的残留状态），
    _ensure_footer_visible 应重新挂载它，使其恢复可见可用。"""
    app = gui_app
    footer = app.io_btn.master.master  # io_btn -> right -> footer
    assert footer.winfo_manager() == "pack", "前置条件：footer 本应可见"
    footer.pack_forget()
    app.root.update_idletasks()
    assert footer.winfo_manager() == "", "前置条件：footer 应已被隐藏"

    app._ensure_footer_visible()
    app.root.update_idletasks()
    assert footer.winfo_manager() == "pack", "导入兜底后应重新挂回 footer"


def test_ensure_footer_visible_repacks_unmapped_button(gui_app):
    """若某个底部按钮被意外隐藏，_ensure_footer_visible 应重新 pack 它。"""
    app = gui_app
    app.save_btn.pack_forget()
    app.root.update_idletasks()
    assert app.save_btn.winfo_manager() == "", "前置条件：save_btn 应已被隐藏"

    app._ensure_footer_visible()
    app.root.update_idletasks()
    assert app.save_btn.winfo_manager() == "pack", "导入兜底后应重新挂回保存配置按钮"


def test_ensure_footer_visible_idempotent_when_visible(gui_app):
    """footer 本来就可见时调用应无副作用、不抛错。"""
    app = gui_app
    assert app.io_btn.master.master.winfo_manager() == "pack"
    # 连续调用多次也不应破坏可见性
    for _ in range(3):
        app._ensure_footer_visible()
        app.root.update_idletasks()
    assert app.io_btn.master.master.winfo_manager() == "pack"
    assert app.save_btn.winfo_manager() == "pack"
    assert app.suspend_btn.winfo_manager() == "pack"
    assert app.io_btn.winfo_manager() == "pack"
