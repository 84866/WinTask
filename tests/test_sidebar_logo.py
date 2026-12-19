# -*- coding: utf-8 -*-
"""V1.0.27 修订 26（M2）：侧栏底部由「84×84 品牌 logo」改为「下次执行」迷你列表回归测试。

背景：修订 4 曾把左下角改显示图片，修订 26 改为展示接下来将要执行的任务（最多 3 条）。
覆盖：
  - 侧栏底部容器存在并已 pack 在侧栏内（沿用旧属性名 sidebar_clock）
  - 「下次执行」标题与行容器（_sidebar_upcoming_hdr / _upcoming_rows_frame）存在
  - 无启用任务时显示占位文案「暂无待执行任务」
  - 有启用任务时按下次执行升序渲染行（任务名 + 时间）
  - 浅色/暗色主题下调用 _update_sidebar_upcoming 均不抛异常（动态行随主题重绘）
  - 旧翻页时钟块 _clock_blocks 已移除
  - 顶部大时钟（BigClock）仍存在并由 1 秒定时器刷新
"""
import os
from datetime import datetime, timedelta

import task_scheduler as ts


def test_sidebar_upcoming_container_packed(gui_app):
    app = gui_app
    assert hasattr(app, "sidebar_clock"), "侧栏底部容器存在"
    assert app.sidebar_clock in app.sidebar.pack_slaves(), "容器已 pack 在侧栏"
    assert hasattr(app, "_sidebar_upcoming_hdr"), "「下次执行」标题存在"
    assert hasattr(app, "_upcoming_rows_frame"), "行容器存在"


def test_old_flip_clock_removed(gui_app):
    app = gui_app
    assert not hasattr(app, "_clock_blocks"), "旧翻页时钟块 _clock_blocks 应已移除"


def test_logo_resource_still_packaged():
    # logo.png 仍是打包资源（用于窗口图标等），不应因侧栏改动而被删除
    path = ts._resource_path("logo.png")
    assert __import__("os").path.exists(path), f"logo.png 资源存在 (got {path})"


def test_upcoming_shows_placeholder_when_empty(gui_app):
    app = gui_app
    app.tasks = []
    app._update_sidebar_upcoming()
    labels = [w for w in app._upcoming_rows_frame.winfo_children()
              if isinstance(w, __import__("tkinter").Label)]
    assert labels, "空任务时应渲染占位 label"
    assert "暂无待执行任务" in labels[0].cget("text"), "无启用任务显示占位文案"


def test_upcoming_renders_sorted_rows(gui_app):
    # 用「今天起 +3 天」的动态未来日期，避免硬编码日期过期后 compute_next_scheduled 返回 None
    future = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d")
    # 本应用无 "daily" 重复类型，用 once + 未来 once_date 构造两条启用任务
    app = gui_app
    app.tasks = [
        {"name": "每日备份", "enabled": True, "repeat": "once", "once_date": future,
         "time": "09:00", "action": "exec", "path": "C:/backup.bat"},
        {"name": "凌晨同步", "enabled": True, "repeat": "once", "once_date": future,
         "time": "03:30", "action": "exec", "path": "C:/sync.bat"},
        {"name": "已停用", "enabled": False, "repeat": "once", "once_date": future,
         "time": "01:00", "action": "exec", "path": "C:/x.bat"},
    ]
    app._update_sidebar_upcoming()
    rows = app._upcoming_rows_frame.winfo_children()
    assert len(rows) == 2, "只渲染启用任务（最多 3 条），此处应 2 行"
    # 升序：03:30 在 09:00 之前
    first_time = rows[0].winfo_children()[1].cget("text")
    second_time = rows[1].winfo_children()[1].cget("text")
    assert first_time < second_time, "行应按下次执行升序排列"
    names = [r.winfo_children()[0].cget("text") for r in rows]
    assert "凌晨同步" in names and "每日备份" in names, "应显示启用任务名"


def test_upcoming_follows_theme(gui_app):
    app = gui_app
    app.tasks = [{"name": "测试任务", "enabled": True, "repeat": "once", "once_date": "2026-09-24",
                  "time": "08:00", "action": "exec", "path": "C:/t.bat"}]
    app.theme_mode = "light"
    app._update_sidebar_upcoming()  # 不应抛异常
    app.theme_mode = "dark"
    app._update_sidebar_upcoming()  # 不应抛异常
    assert app._upcoming_rows_frame.winfo_children(), "暗色下仍渲染行"


def test_big_clock_still_refreshed(gui_app):
    app = gui_app
    assert getattr(app, "big_clock", None) is not None, "顶部大时钟仍存在"
    app._update_sidebar_clock()  # 1 秒定时器回调，不应抛异常


def test_sidebar_logo_restored(gui_app):
    """V1.0.34 恢复品牌 logo；V1.0.35 上移至左上角品牌位（原蓝底「S」方块隐藏）。"""
    app = gui_app
    assert hasattr(app, "_sidebar_logo_lbl"), "应存在品牌 logo Label"
    lbl = app._sidebar_logo_lbl
    # V1.0.35：logo 位于左上角品牌区（_brand_frame），不再位于左下角 sidebar_clock 容器
    assert lbl.master is app._brand_frame, "logo 应位于左上角品牌区（_brand_frame）"
    assert lbl.master is not app.sidebar_clock, "logo 不应再位于左下角容器内"
    if os.path.exists(ts._resource_path("logo.png")):
        # 资源存在：应渲染图片到 Label（cget('image') 为 PhotoImage 内部名，非空）
        assert lbl.cget("image") != "", "logo.png 存在时应渲染图片到 Label"
    else:
        # 资源缺失：回退「S」字标
        assert lbl.cget("text") == "S", "资源缺失时应回退字标 S"
