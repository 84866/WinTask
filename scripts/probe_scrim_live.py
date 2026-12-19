"""遮罩实效 + 弹窗留白的**真机**取证（临时诊断脚本，可删）。

与 scripts/audit_layout.py 的差别：这里不依赖 Tk 自报的 geometry，而是真的
把屏幕抓下来存 PNG，再用像素判定「主窗是否被压暗」，同时输出每页内容高度，
为「弹窗下方大片留白」提供可写进设计稿的数字。
"""
import ctypes
import os
import sys
import time
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import ImageGrab  # noqa: E402

import task_scheduler as ts  # noqa: E402

# 与 scripts/audit_layout.py 同款隔离：绝不碰用户真实 config / history / logs
import tempfile  # noqa: E402

_tmp = tempfile.mkdtemp(prefix="ws_scrimprobe_")
ts.CONFIG_DIR = _tmp
ts.CONFIG_FILE = os.path.join(_tmp, "scheduler_config.json")
ts.HISTORY_FILE = os.path.join(_tmp, "history.json")
ts.LOG_DIR = os.path.join(_tmp, "logs")


def phys_scale(root):
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        phys = ctypes.windll.gdi32.GetDeviceCaps(hdc, 118)      # DESKTOPHORZRES
        ctypes.windll.user32.ReleaseDC(0, hdc)
        logical = root.winfo_screenwidth()
        if logical and phys and abs(phys / float(logical) - 1.0) > 0.01:
            return phys / float(logical)
    except Exception:
        pass
    return 1.0


def main():
    app2 = None
    root = None
    try:
        app2 = ts.SchedulerApp()
        root = app2.root
        root.geometry("1280x780+40+40")
        root.update()
        time.sleep(0.6)
        root.attributes("-topmost", True)
        root.update()

        s = phys_scale(root)
        wx, wy = root.winfo_rootx(), root.winfo_rooty()
        ww, wh = root.winfo_width(), root.winfo_height()
        print("主窗 逻辑坐标 = (%d,%d) %dx%d  DPI比例=%g" % (wx, wy, ww, wh, s))

        # 弹窗外观测点：主窗最右侧 60px 内（弹窗宽 760 居中，左右各留空）
        pt = (wx + ww - 60, wy + wh // 2)
        px_before = ImageGrab.grab().getpixel((int(pt[0] * s), int(pt[1] * s)))
        print("开窗前的取点 %s -> %s" % (pt, px_before))

        task = {"id": 1, "name": "11", "action": "显示提醒", "args": "3123123121",
                "path": "", "time": "08:00", "repeat": "once", "enabled": False,
                "skip_dates": [], "warn_before": True, "warn_lead": 60}
        dlg = ts.TaskEditDialog(root, task, palette=app2._ui_palette())
        dlg.update_idletasks()
        root.update()
        time.sleep(0.8)
        dlg.update_idletasks()

        sc = dlg._scrim
        print("遮罩对象       =", sc)
        if sc is not None:
            print("遮罩 geometry  = %s   位置=(%d,%d) 尺寸=%dx%d" % (
                sc.geometry(), sc.winfo_rootx(), sc.winfo_rooty(),
                sc.winfo_width(), sc.winfo_height()))
            print("遮罩 -alpha    =", sc.attributes("-alpha"))
            print("遮罩 mapped    =", sc.winfo_ismapped(), " viewable=", sc.winfo_viewable())
        print("弹窗 geometry  = %s  位置=(%d,%d) 尺寸=%dx%d  子窗数=%d" % (
            dlg.geometry(), dlg.winfo_rootx(), dlg.winfo_rooty(),
            dlg.winfo_width(), dlg.winfo_height(), len(dlg.winfo_children())))

        for w in (sc, dlg):
            try:
                if w is not None:
                    w.attributes("-topmost", True)
            except Exception:
                pass
        root.update()
        time.sleep(0.8)

        shot = ImageGrab.grab()
        out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "..", "_diag_scrim_live.png")
        shot.save(out)
        print("已存截图:", os.path.abspath(out), shot.size)

        px_after = shot.getpixel((int(pt[0] * s), int(pt[1] * s)))
        print("开窗后的取点   -> %s" % (px_after,))
        b = sum(px_before) / 3.0
        a = sum(px_after) / 3.0
        print("亮度 %.1f -> %.1f   压暗比 = %.3f  (遮罩生效应≈1.82，无遮罩=1.00)"
              % (b, a, (b / a) if a else 999))

        print("\n每页内容高度（判断「内容只占一小块、下方大片留白」）:")
        dlg.update_idletasks()
        head = dlg.header.winfo_reqheight()
        tabh = dlg.tabbar.winfo_reqheight()
        foot = dlg.footer.winfo_reqheight()
        win_h = dlg.winfo_height()
        print("  头/页签/尾 = %d/%d/%d  弹窗实高 = %d  正文可用高 = %d"
              % (head, tabh, foot, win_h, win_h - head - tabh - foot))
        for k, (_idx, inner) in dlg.pages.items():
            req = inner.winfo_reqheight()
            print("    %-9s 内容 reqheight = %4d px" % (k, req))

        dlg.destroy()
        root.update()
        time.sleep(0.3)
        px_back = ImageGrab.grab().getpixel((int(pt[0] * s), int(pt[1] * s)))
        print("\n关窗后取点     -> %s（应恢复到开窗前 %s）" % (px_back, px_before))
    finally:
        for obj in (root,):
            try:
                if obj is not None:
                    obj.destroy()
            except Exception:
                pass


if __name__ == "__main__":
    main()
