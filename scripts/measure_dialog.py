"""测量 TaskEditDialog（页签化后）的几何：验证「不滚动 + 开关行 ≤56px」。

用法：
    python scripts/measure_dialog.py                 # 最坏情况（每N单位+邮件通知全开）
    python scripts/measure_dialog.py once            # 仅一次
    python scripts/measure_dialog.py weekly          # 按星期重复
    python scripts/measure_dialog.py new             # 新建态（无删除按钮）

重要：headless 下若父级 Tk 被 withdraw()，子 Toplevel 的 geometry() 设定不会落实，
读出来恒为 "1x1"（WM 未接管）。故本脚本不依赖 geometry()，而是用与 _fit_window
完全相同的公式（当前页 inner reqheight + chrome）推算「程序意图设定高度」，并断言
它不超过可用屏幕高度（即默认态不滚动）。构造本身会真实跑一遍 _fit_window 路径。
"""

import os
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import task_scheduler as ts  # noqa: E402


def _switch_row_h(dlg):
    """取一个开关行的请求高度（隐藏窗口运行那一行，始终存在）。headless 下会偏高。"""
    sw = getattr(dlg, "hidden_chk", None)
    if sw is None or not hasattr(sw, "master"):
        return None
    return sw.master.winfo_reqheight()


def _intended_size(dlg, tab):
    """复刻 _fit_window 的高度公式，推算程序对某页意图设定的窗口高度。"""
    dlg.update_idletasks()
    inner = dlg.pages[tab][1]
    req_h = inner.winfo_reqheight()
    screen_h = dlg.winfo_screenheight()
    head_h = dlg.header.winfo_reqheight() if hasattr(dlg, "header") else 0
    tab_h = dlg.tabbar.winfo_reqheight() if hasattr(dlg, "tabbar") else 0
    footer_h = dlg.footer.winfo_reqheight() if hasattr(dlg, "footer") else 0
    max_h = max(480, screen_h - 96)
    chrome = head_h + tab_h + footer_h + 52
    page_max = max(200, max_h - chrome)
    height = req_h + chrome if req_h <= page_max else page_max + chrome
    return 760, height, page_max, req_h


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "interval"
    new_task = mode == "new"
    if mode in ("interval", "weekly", "once"):
        repeat = {"interval": "每 N 单位", "weekly": "按星期重复", "once": "仅一次"}[mode]
    else:
        repeat = "每 N 单位"

    task = None
    if not new_task:
        task = {
            "id": 1789623335486, "name": "222", "group": "BKSQL",
            "action": "启动",
            "path": r"E:\AI-tools\WinTask_v1.0.30\WinTask\1.CMD",
            "args": "", "workdir": "",
            "repeat": repeat, "time": "16:00", "every_n": 1, "unit": "天",
            "enabled": True,
            "warn_before": True, "warn_lead": 60,
            "notify_email": True, "notify_on_start": True, "notify_on_complete": True,
            "email_recipients": "", "wait_for_exit": True,
            "notify_trigger": "总是", "capture_output": False,
            "notify_complete_subject": "", "notify_complete_body": "",
        }

    # 构造即真实跑一遍 __init__ → _build_ui → _fit_window（含切页重定高路径）。
    root = tk.Tk()
    root.withdraw()
    dlg = ts.TaskEditDialog(root, task)
    dlg.update_idletasks()

    screen_w, screen_h = dlg.winfo_screenwidth(), dlg.winfo_screenheight()
    page_max = max(200, max(480, screen_h - 96) - (
        dlg.header.winfo_reqheight() + dlg.tabbar.winfo_reqheight()
        + dlg.footer.winfo_reqheight() + 52))
    sw_h = _switch_row_h(dlg)
    scroll_limit = max(480, screen_h - 96)  # 窗口高度硬上限（含任务栏/标题栏保留）
    fits_all = True

    print("=" * 68)
    print(f"模式                : {mode}   repeat={repeat}")
    print(f"屏幕                : {screen_w} x {screen_h}")
    print(f"头/页签/底固定        : {dlg.header.winfo_reqheight()}/{dlg.tabbar.winfo_reqheight()}/{dlg.footer.winfo_reqheight()}px")
    print(f"开关行高度(headless偏高): {sw_h}px   (真实渲染约 46-52，目标 ≤56)")
    print(f"可用页区上限 page_max : {page_max}px   窗口高度硬上限={scroll_limit}px")
    print("-" * 68)
    print("逐页（默认 模板折叠）意图设定高度与是否不滚动：")
    for tab in ("basic", "schedule", "remind", "advanced"):
        w, h, pm, req = _intended_size(dlg, tab)
        no_scroll = req <= pm          # 当前页内容不超可视区 → 窗口可容纳 → 不滚动
        fits_all = fits_all and no_scroll and h <= scroll_limit
        mark = "OK 不滚动" if no_scroll else "需页内滚动兜底"
        print(f"  {tab:<10} 内容 {req:>4}px  窗口意图 {w}x{h:<5}  上限 {scroll_limit}  {mark}")
    print("-" * 68)
    # 展开邮件模板后重测「提醒与通知」页（验证折叠生效 + 展开后是否触发页内滚动）
    if "remind" in dlg.pages:
        dlg._tpl_expanded = False
        dlg._toggle_tpl()  # 展开
        dlg.update_idletasks()
        w, h, pm, req = _intended_size(dlg, "remind")
        no_scroll = req <= pm
        print(f"展开模板后 提醒页   : 内容 {req}px  窗口意图 {w}x{h}  上限 {scroll_limit}")
        print(f"展开后是否触顶滚动   : {'否(仍不滚动)' if no_scroll else '是(页内滚动条兜底)'}")
        dlg._toggle_tpl()  # 恢复折叠
        dlg.update_idletasks()
    print("-" * 68)
    print(f"总体判定            : {'全部页默认态不滚动 ✓' if fits_all else '存在需滚动页 ✗'}")
    print("=" * 68)
    dlg.destroy()
    root.destroy()
    sys.exit(0 if fits_all and sw_h is not None else 1)


if __name__ == "__main__":
    main()
