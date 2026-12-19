"""主窗口几何测量：为设计稿的效果图提供 1:1 真实比例数据。"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import task_scheduler as ts  # noqa: E402

_tmp = tempfile.mkdtemp(prefix="ws_maingeom_")
ts.CONFIG_DIR = _tmp
ts.CONFIG_FILE = os.path.join(_tmp, "scheduler_config.json")
ts.HISTORY_FILE = os.path.join(_tmp, "history.json")
ts.LOG_DIR = os.path.join(_tmp, "logs")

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


def box(name, w, ref=None):
    try:
        x, y = w.winfo_rootx(), w.winfo_rooty()
        if ref is not None:
            x -= ref.winfo_rootx()
            y -= ref.winfo_rooty()
        print("  %-22s x=%-5d y=%-5d w=%-5d h=%-5d" % (name, x, y, w.winfo_width(),
                                                        w.winfo_height()))
    except Exception as e:
        print("  %-22s 读取失败 %r" % (name, e))


def main():
    app = ts.SchedulerApp()
    root = app.root
    try:
        root.geometry("1280x780+40+40")
        for _ in range(6):
            root.update()
            time.sleep(0.2)
            if hasattr(app, "list_inner"):
                break
        try:
            app.executor.stop()
        except Exception:
            pass
        app.tasks = [dict(t) for t in SAMPLE]
        app._refresh_list()
        root.update()
        time.sleep(1.0)

        print("主窗口 %dx%d" % (root.winfo_width(), root.winfo_height()))
        print()
        print("[侧栏 / 主体]")
        for n in ("sidebar", "sidebar_logo", "logo_lbl", "mainarea"):
            w = getattr(app, n, None)
            if w is not None:
                box(n, w, root)
        print()
        print("[页头]")
        for n in ("title_lbl", "subtitle_lbl", "big_clock", "sched_pill", "new_task_btn"):
            w = getattr(app, n, None)
            if w is not None:
                box(n, w, root)
        print()
        print("[KPI]")
        for k, info in app._kpi.items():
            print("  %-8s" % k, end=" ")
            box("card", info["val"].master, root)
        print()
        print("[工具栏 / 双栏]")
        for n in ("toolbar", "search_box", "cal_panel", "mini_cal", "list_container",
                  "bottom_bar"):
            w = getattr(app, n, None)
            if w is not None:
                box(n, w, root)
        print()
        print("[任务表]")
        if getattr(app, "_th_labels", None):
            box("表头首列", app._th_labels[0], root)
        for tid, info in list(app._row_frames.items())[:2]:
            box("行 %s" % tid, info["frame"], root)
        print()
        print("[字号]")
        for n in ("title_lbl", "subtitle_lbl"):
            w = getattr(app, n, None)
            if w is not None:
                print("  %-14s %s" % (n, w.cget("font")))
        bc = getattr(app, "big_clock", None)
        if bc is not None:
            for sub in ("time_lbl", "cd_lbl"):
                w = getattr(bc, sub, None)
                if w is not None:
                    print("  clock.%-8s %s" % (sub, w.cget("font")))
        for k, info in app._kpi.items():
            print("  kpi.%-8s %s" % (k, info["val"].cget("font")))
        try:
            print("  侧栏宽 =", app.sidebar.winfo_width())
        except Exception:
            pass
    finally:
        try:
            root.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    main()
