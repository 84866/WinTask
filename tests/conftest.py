# -*- coding: utf-8 -*-
"""Pytest 共享 fixtures（WinTask 测试套件，V1.0.24 P1-1 迁移）。

提供：
  - isolated_config: 把 config/history/log 目录重定向到临时目录，避免污染真实 config/
  - gui_app:         启动 SchedulerApp，测试结束后安全停止后台线程并销毁 Tk 根
  - tk_root:         提供一个 withdraw 的 Tk 根，测试结束销毁
"""
import time

import pytest
import tkinter as tk

import task_scheduler as ts


@pytest.fixture
def isolated_config(monkeypatch, tmp_path):
    """把配置/历史/日志目录重定向到临时目录，避免污染真实 config/。"""
    monkeypatch.setattr(ts, "CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(ts, "CONFIG_FILE", str(tmp_path / "scheduler_config.json"))
    monkeypatch.setattr(ts, "HISTORY_FILE", str(tmp_path / "history.json"))
    monkeypatch.setattr(ts, "LOG_DIR", str(tmp_path / "logs"))
    # 更名迁移（V1.0.46）的候选目录取自模块常量 BASE_DIR 的同级/父级，**不受上面
    # 三个路径重定向影响**：只要测试机真实存在旧的 WinScheduler*/ 安装目录，构造
    # SchedulerApp 时就会把旧 config + history.json 复制进临时目录，导致
    # `test_history_batch` 之类「历史条数 == N」的断言随机器而变（本机上实测多出 5 条）。
    # 测试要的是隔离，不是迁移，故在夹具里把迁移关掉（置为 no-op）。
    monkeypatch.setattr(ts, "_migrate_legacy_files", lambda *a, **k: None)
    return tmp_path


def _teardown_app(app):
    """安全拆除 SchedulerApp：停止执行线程并 join、关闭 IPC、销毁 Tk 根。

    注意：不要调用 SchedulerApp._quit()，它内部会 sys.exit(0)。
    """
    try:
        if app.executor is not None:
            app.executor.stop()
            app.executor.join(timeout=2)
    except Exception:
        pass
    try:
        if getattr(app, "_ipc_stop", None) is not None:
            app._ipc_stop.set()
    except Exception:
        pass
    try:
        if getattr(app, "tray_icon", None) is not None:
            app.tray_icon.stop()
    except Exception:
        pass
    # 给执行线程循环一个观察 stop() 的机会，避免回调在已销毁的 root 上触发
    time.sleep(0.05)
    try:
        app.root.destroy()
    except Exception:
        pass


@pytest.fixture
def gui_app(isolated_config):
    """启动 SchedulerApp（配置已隔离），测试结束后安全拆除。

    构建修订 16：__init__ 已将重活延后到 root.after(0, _populate_app)，故这里在构造后
    pump 一次事件循环（root.update），让 _populate_app 在 fixture 内同步完成，
    使测试拿到与旧版一致的「完整构建」应用，避免 _row_frames 等属性尚未就绪。
    """
    app = ts.SchedulerApp()
    try:
        app.root.update()
    except Exception:
        pass
    try:
        yield app
    finally:
        _teardown_app(app)


@pytest.fixture
def tk_root():
    """提供一个 withdraw 的 Tk 根，测试结束销毁。"""
    root = tk.Tk()
    root.withdraw()
    try:
        yield root
    finally:
        try:
            root.destroy()
        except Exception:
            pass
