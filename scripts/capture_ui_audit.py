"""UI 诊断取证：真机截图主窗口 + 编辑弹窗四个页签，并输出几何数据。

产出目录：scripts/_ui_audit/
  main_light.png / main_dark.png        主窗口（浅色 / 暗色）
  dlg_basic.png / dlg_schedule.png      编辑弹窗四个页签（裁剪到弹窗，1:1）
  dlg_remind.png / dlg_advanced.png
  report.txt                            页签高度/内容高度/滚动条状态

隔离：redirect config/history/log 到临时目录，绝不触碰用户真实数据。
"""
import ctypes
import os
import sys
import tempfile
import time
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageGrab  # noqa: E402

import task_scheduler as ts  # noqa: E402

_tmp = tempfile.mkdtemp(prefix="ws_uiaudit_")
ts.CONFIG_DIR = _tmp
ts.CONFIG_FILE = os.path.join(_tmp, "scheduler_config.json")
ts.HISTORY_FILE = os.path.join(_tmp, "history.json")
ts.LOG_DIR = os.path.join(_tmp, "logs")

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_ui_audit")
os.makedirs(OUT, exist_ok=True)

SAMPLE = [
    {"id": 1, "name": "每日数据备份", "action": "启动",
     "path": r"D:\scripts\backup.bat", "time": "08:00", "repeat": "weekly",
     "days": [0, 1, 2, 3, 4], "enabled": True, "skip_dates": []},
    {"id": 2, "name": "下班自动关机", "action": "关机", "path": "shutdown /s /t 60",
     "time": "18:30", "repeat": "weekly", "days": [0, 1, 2, 3, 4], "enabled": True,
     "skip_dates": []},
    {"id": 3, "name": "周报邮件提醒", "action": "显示提醒", "args": "zhang@corp.com",
     "time": "17:00", "repeat": "weekly", "days": [4], "enabled": False, "skip_dates": []},
    {"id": 4, "name": "整点补水提醒", "action": "显示提醒", "args": "喝水",
     "time": "09:00", "repeat": "interval", "every_n": 2, "every_unit": "hours",
     "enabled": True, "skip_dates": []},
]

EDIT_TASK = {
    "id": 178960015297, "name": "11", "group": "未分组", "action": "显示提醒",
    "path": "", "args": "3123123121", "workdir": "",
    "repeat": "once", "time": "08:00", "date": "2026-09-17", "enabled": False,
    "warn_before": True, "warn_lead": 60, "notify_email": False,
    "skip_dates": [], "exclude_enabled": False, "exclude_from": "22:00",
    "exclude_to": "06:00",
}

lines = []


def P(msg):
    print(msg)
    lines.append(msg)


def phys_scale(root):
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        phys = ctypes.windll.gdi32.GetDeviceCaps(hdc, 118)
        ctypes.windll.user32.ReleaseDC(0, hdc)
        logical = root.winfo_screenwidth()
        if logical and phys and abs(phys / float(logical) - 1.0) > 0.01:
            return phys / float(logical)
    except Exception:
        pass
    return 1.0


def grab_box(dlg, s, pad=6):
    """把弹窗（逻辑坐标）按 DPI 比例裁出来。"""
    x = int((dlg.winfo_rootx() - pad) * s)
    y = int((dlg.winfo_rooty() - pad) * s)
    w = int((dlg.winfo_width() + pad * 2) * s)
    h = int((dlg.winfo_height() + pad * 2) * s)
    return ImageGrab.grab().crop((x, y, x + w, y + h))


def main():
    app = ts.SchedulerApp()
    root = app.root
    try:
        root.geometry("1280x780+40+40")
        # 构建修订 16：_build_ui 由 root.after(0, _populate_app) 延后到事件循环首拍，
        # 必须先 update() 让它跑完，否则 self.list_inner 尚未存在。
        for _ in range(6):
            root.update()
            time.sleep(0.25)
            if hasattr(app, "list_inner"):
                break
        if not hasattr(app, "list_inner"):
            raise RuntimeError("延迟初始化未完成（list_inner 缺失）")
        app.tasks = [dict(t) for t in SAMPLE]
        app._refresh_list()
        root.update()
        root.attributes("-topmost", True)
        root.update()
        s = phys_scale(root)
        P("DPI 逻辑->物理比例 = %g" % s)
        time.sleep(1.0)

        wx, wy = root.winfo_rootx(), root.winfo_rooty()
        ww, wh = root.winfo_width(), root.winfo_height()
        P("主窗逻辑区域 = (%d,%d) %dx%d" % (wx, wy, ww, wh))

        # ---- 主窗口（浅色）----
        root.update()
        time.sleep(0.6)
        full = ImageGrab.grab()
        img = full.crop((int(wx * s), int(wy * s), int((wx + ww) * s), int((wy + wh) * s)))
        img.save(os.path.join(OUT, "main_light.png"))
        P("已存 main_light.png %s" % (img.size,))

        # ---- 主窗口（暗色）----
        app._apply_theme("dark")
        root.update()
        time.sleep(0.8)
        full = ImageGrab.grab()
        img = full.crop((int(wx * s), int(wy * s), int((wx + ww) * s), int((wy + wh) * s)))
        img.save(os.path.join(OUT, "main_dark.png"))
        P("已存 main_dark.png %s" % (img.size,))
        app._apply_theme("light")
        root.update()
        time.sleep(0.5)

        # ---- 编辑弹窗：单滚动表单（基本信息/执行计划/提醒与通知/高级选项）----
        dlg = ts.TaskEditDialog(root, dict(EDIT_TASK), palette=app._ui_palette())
        dlg.update_idletasks()
        root.update()
        time.sleep(0.9)
        for w in (dlg._scrim, dlg):
            try:
                if w is not None:
                    w.attributes("-topmost", True)
            except Exception:
                pass
        root.update()
        time.sleep(0.6)

        head = dlg.header.winfo_reqheight()
        foot = dlg.footer.winfo_reqheight()
        dlg.update_idletasks()
        wh_d = dlg.winfo_height()
        avail = wh_d - head - foot
        req = dlg.content.winfo_reqheight()
        scroll = "显示" if dlg.content_scroll.winfo_manager() else "隐藏"
        P("")
        P("弹窗固定件：头 %d / 底栏 %d px" % (head, foot))
        P("弹窗实高 %d / 正文可用高 %d / 内容高度 %d / 底部留白 %d / 内容区滚动条 %s"
          % (wh_d, avail, req, avail - req, scroll))
        im = grab_box(dlg, s)
        im.save(os.path.join(OUT, "dlg_single_form.png"))
        P("已存单表单截图 dlg_single_form.png")

        # 展开「高级选项」（结束日期 / 排除时间段）后再截一张
        try:
            dlg._toggle_advanced()
            dlg.update_idletasks()
            root.update()
            time.sleep(0.55)
            im = grab_box(dlg, s)
            im.save(os.path.join(OUT, "dlg_single_form_advanced.png"))
            P("已存展开高级选项截图 dlg_single_form_advanced.png")
        except Exception as e:
            P("展开高级选项失败：%s" % e)

        # 「显示提醒」动作应隐藏路径/工作目录行
        try:
            dlg.action_var.set("显示提醒")
            dlg.update_idletasks()
            root.update()
            time.sleep(0.45)
            im = grab_box(dlg, s)
            im.save(os.path.join(OUT, "dlg_action_remind.png"))
            P("已存「显示提醒」动作截图 dlg_action_remind.png")
        except Exception as e:
            P("切换动作失败：%s" % e)

        P("")
        P("已存弹窗截图到 %s" % OUT)

        dlg.destroy()
        root.update()
    finally:
        try:
            root.destroy()
        except Exception:
            pass
        with open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))


if __name__ == "__main__":
    main()
