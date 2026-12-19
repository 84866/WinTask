# -*- coding: utf-8 -*-
"""底栏布局回归（构建修订 15）。

问题：导入配置后底部操作栏（暂停调度/保存配置/导入导出）被挤掉、只剩「导入/导出」。
根因：底栏用 pack 横向排布，长文件名文本先按请求宽度足额分配，按钮组被挤到剩余宽度。

本文件锁死三类回归：
  1) 导入长文件名后，三颗底部按钮实得宽度 >= 请求宽度（grid 列2 weight=0 永不被挤）；
  2) 窗口压到 minsize 高度时，底栏仍保留 44px（不被主体吞掉）；
  3) 状态文本在可用列宽不足时中段省略（保留头尾 + …），不溢出、不挤按钮。

注：headless（无真实显示）下 winfo_ismapped() 恒为 0，故断言以几何宽度/高度为准，
这也是修复所保证的「按钮列永不满宽以下」的等价可测条件。
"""
import tkinter as tk

import pytest

LONG_NAME = "WinTask_配置_10.11.3.73_2026-09-18_064436.json"  # 38 字符


@pytest.fixture
def laid_out_app(gui_app):
    """构造并强制完成一次布局（deiconify + 指定几何 + update 强制几何落地）。"""
    root = gui_app.root
    root.deiconify()
    root.geometry("1280x720")
    root.update()              # 比 update_idletasks 更彻底：强制窗口几何落地
    root.update_idletasks()
    return gui_app


def test_footer_buttons_visible_after_long_import(laid_out_app):
    app = laid_out_app
    # 模拟「导入成功」后的状态写入（与 _import_config 一致）
    app._imported_name = LONG_NAME
    app.status_var.set(f"已导入: {LONG_NAME}")
    app._refresh_list()          # count_lbl 不再拼接「已导入」（去掉重复长文本）
    app._truncate_status()       # headless 无 after_idle，直接触发省略
    app.root.update()
    app.root.update_idletasks()

    for b in (app.save_btn, app.suspend_btn, app.io_btn):
        req = b.winfo_reqwidth()
        assert req > 0, f"{b} 请求宽度为 0（未正确布局）"
        # grid 布局下按钮列 weight=0：实得宽度应 >= 请求宽度（不被挤压）
        assert b.winfo_width() >= req - 1, (
            f"{b} 被挤压: width={b.winfo_width()} req={req}")
    # 底栏高度锁定 44
    assert app.foot.winfo_height() >= 44
    # 统计标签不含重复的「已导入」长文本
    assert "已导入" not in app.count_lbl.cget("text")


def test_footer_reserved_at_min_height(laid_out_app):
    app = laid_out_app
    app.root.geometry("1100x560")   # 等于 minsize(1100, 560)
    app.root.update()
    app.root.update_idletasks()
    # 底栏仍保留 44px（不被主体在极小高度下吞掉）
    assert app.foot.winfo_height() >= 44
    # 三颗按钮仍按请求宽度落地（不被挤）
    for b in (app.save_btn, app.suspend_btn, app.io_btn):
        assert b.winfo_width() >= b.winfo_reqwidth() - 1, (
            f"按钮 {b} 在最小高度下被挤: width={b.winfo_width()} "
            f"req={b.winfo_reqwidth()}")


def test_status_truncates_when_narrow(laid_out_app, monkeypatch):
    app = laid_out_app
    long_status = "已导入: " + ("配置文件" * 30)  # 远超可用列宽
    app.status_var.set(long_status)
    # 强制状态列可用宽度很小，触发中段省略逻辑
    monkeypatch.setattr(app.status_lbl, "winfo_width", lambda: 120)
    app._truncate_status()
    disp = app.status_disp_var.get()
    assert "…" in disp, "长状态文本未被省略"
    assert disp != long_status
    f = tk.font.Font(font=app.status_lbl.cget("font"))
    avail = 120 - 32  # padx=16*2
    assert f.measure(disp) <= avail + 1


def test_status_not_truncated_when_fits(laid_out_app):
    app = laid_out_app
    short = "已导入: WinTask_配置.json"
    app.status_var.set(short)
    app._truncate_status()
    assert app.status_disp_var.get() == short


def test_table_header_aligns_with_rows(laid_out_app):
    """构建修订 28：表头固定列须与任务行固定列严格对齐。

    回归点：表头与每个任务行是各自独立的 grid。行「计划」列含星期胶囊 + 时间时
    宽度会超出 minsize（~177px > 168），使该行第 0 列比表头窄、固定列整体错位
    （几何审计实测「计划」列标题右移 9px）。`_sync_table_header` 取所有行固定列的
    最大实际宽度统一回写后，两侧同名列的 x 偏移应一致（≤2px）。

    用 grid_bbox() 比对（不依赖窗口是否已映射，headless 下同样成立）。
    """
    app = laid_out_app
    app.tasks = [
        {"id": 1, "name": "备份", "action": "启动", "path": r"D:\b.bat", "time": "08:00",
         "repeat": "weekly", "days": [0, 1, 2, 3, 4], "enabled": True, "skip_dates": []},
        {"id": 2, "name": "补水", "action": "显示提醒", "args": "喝水", "time": "09:00",
         "repeat": "interval", "every_n": 2, "every_unit": "hours", "enabled": True,
         "skip_dates": []},
    ]
    app._refresh_list()
    app.root.update()
    app._sync_table_header()
    app.root.update()
    row = app._row_frames[1]["frame"]
    th = app._th_labels[0].master
    for col in range(len(app._th_labels)):
        hb = th.grid_bbox(column=col, row=0)
        rb = row.grid_bbox(column=col, row=0)
        assert abs(hb[0] - rb[0]) <= 2, \
            f"第 {col + 1} 列表头 x={hb[0]} 与行 x={rb[0]} 未对齐"
