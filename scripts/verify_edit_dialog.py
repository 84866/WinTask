"""真机拉起重构后的编辑弹窗，量几何 + 截图验收（不影响用户数据）。

用法：在 WinTask 项目目录运行
  python scripts/verify_edit_dialog.py
产物：scripts/_verify_dlg_*.png + 终端打印的几何/异常信息。
"""
import ctypes
import os
import sys
import time
import tkinter as tk

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import task_scheduler as ts
from theme import UI, UI_DARK

try:
    from PIL import ImageGrab
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False

OUT = os.path.join(HERE, "_verify_dlg")
os.makedirs(OUT, exist_ok=True)

GROUPS = ["默认", "运维", "报表"]


def phys_scale(root):
    """DPI 逻辑→物理比例。

    ImageGrab 取的是**物理像素**，而 winfo_* 返回逻辑像素；不换算则截图右侧/底部被裁
    （高 DPI 机器上尤其明显）。
    """
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        phys = ctypes.windll.gdi32.GetDeviceCaps(hdc, 118)   # LOGPIXELSX
        ctypes.windll.user32.ReleaseDC(0, hdc)
        logical = root.winfo_screenwidth()
        if logical and phys and abs(phys / float(logical) - 1.0) > 0.01:
            return phys / float(logical)
    except Exception:
        pass
    return 1.0


def run(palette, name, task):
    root = tk.Tk()
    # 用一个 1x1 的 root 挂在屏幕中部，避免空白主窗遮挡弹窗；弹窗会以其为中心定位。
    root.geometry("1x1+400+300")
    try:
        dlg = ts.TaskEditDialog(root, task=task, palette=dict(palette), groups=list(GROUPS))
    except Exception as e:
        print(f"[FAIL] {name}: build raised {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        root.destroy()
        return
    dlg.deiconify()
    root.update_idletasks()
    try:
        dlg.wait_visibility(dlg)
    except Exception as e:
        print(f"[WARN] {name}: wait_visibility: {e}")
    for _ in range(6):
        root.update_idletasks()
        root.update()
        time.sleep(0.05)
    dlg.lift()
    try:
        dlg.attributes("-topmost", True)
    except Exception:
        pass
    root.update_idletasks()
    root.update()
    time.sleep(0.3)

    geo = dlg.geometry()
    w = dlg.winfo_width()
    h = dlg.winfo_height()
    x = dlg.winfo_rootx()
    y = dlg.winfo_rooty()
    # 内容区是否出现滚动条（非映射到内容的标志）
    scroll_mapped = False
    try:
        scroll_mapped = dlg.content_scroll.winfo_ismapped()
    except Exception:
        pass
    # 下次运行预览文字
    next_txt = ""
    try:
        next_txt = dlg.next_var.get()
    except Exception:
        pass
    # 路径/工作目录行在「显示提醒」时应被隐藏
    path_hidden = workdir_hidden = None
    try:
        path_hidden = not dlg.path_row.winfo_ismapped()
        workdir_hidden = not dlg.workdir_row.winfo_ismapped()
    except Exception:
        pass

    if HAVE_PIL:
        try:
            s = phys_scale(root)
            pad = 6
            bx0 = int((x - pad) * s)
            by0 = int((y - pad) * s)
            bx1 = int((x + w + pad) * s)
            by1 = int((y + h + pad) * s)
            img = ImageGrab.grab(bbox=(bx0, by0, bx1, by1))
            img.save(os.path.join(OUT, f"{name}.png"))
        except Exception as e:
            print(f"[WARN] {name}: screenshot failed: {e}")

    print(f"[{name}] geo={geo} size=({w},{h}) scroll={scroll_mapped} "
          f"next='{next_txt}' path_hidden={path_hidden} workdir_hidden={workdir_hidden}")
    try:
        dlg.attributes("-topmost", False)
    except Exception:
        pass
    dlg.destroy()
    root.destroy()
    time.sleep(0.1)


sample_edit = {
    "id": 2301, "name": "备份数据库", "group": "运维", "action": "启动",
    "path": "D:\\backup\\run.bat", "enabled": True, "repeat": "interval",
    "every_n": 1, "every_unit": "days", "time": "15:40", "warning": True,
}
sample_remind = {
    "id": 2302, "name": "整点提醒", "group": "默认", "action": "显示提醒",
    "enabled": True, "repeat": "weekly", "days": [0, 1, 2, 3, 4], "time": "09:00",
}

if __name__ == "__main__":
    print("HAVE_PIL =", HAVE_PIL)
    run(UI, "light_new", None)
    run(UI, "light_edit", sample_edit)
    run(UI_DARK, "dark_edit", sample_edit)
    run(UI, "light_remind", sample_remind)
    print("DONE ->", OUT)
