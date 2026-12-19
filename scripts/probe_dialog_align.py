"""弹窗水平对齐测量：头 / 页签 / 表单 / 底栏 的左基准是否统一。"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import task_scheduler as ts  # noqa: E402

_tmp = tempfile.mkdtemp(prefix="ws_align_")
ts.CONFIG_DIR = _tmp
ts.CONFIG_FILE = os.path.join(_tmp, "scheduler_config.json")
ts.HISTORY_FILE = os.path.join(_tmp, "history.json")
ts.LOG_DIR = os.path.join(_tmp, "logs")

TASK = {"id": 1, "name": "11", "action": "显示提醒", "args": "3123123121", "path": "",
        "repeat": "once", "time": "08:00", "date": "2026-09-17", "enabled": False,
        "warn_before": True, "warn_lead": 60, "skip_dates": []}


def L(w, dlg):
    return w.winfo_rootx() - dlg.winfo_rootx()


def R(w, dlg):
    return L(w, dlg) + w.winfo_width()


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
        root.update()
        dlg = ts.TaskEditDialog(root, dict(TASK), palette=app._ui_palette())
        dlg.update_idletasks()
        root.update()
        time.sleep(1.0)
        dlg._select_tab("basic")
        for _ in range(4):
            dlg.update_idletasks()
            root.update()
            time.sleep(0.25)

        print("弹窗宽 = %d  内容画布宽 = %d" % (
            dlg.winfo_width(), dlg.pages["basic"][0].winfo_width()))
        print()
        print("左基准（相对弹窗左边缘）:")
        print("  画布(页区)本身        x=%d" % L(dlg.pages["basic"][0], dlg))
        # 头部
        head_inner = dlg.header.winfo_children()[0]
        print("  头部 inner            x=%d" % L(head_inner, dlg))
        for ch in head_inner.winfo_children():
            print("      头部件 %-12s x=%d w=%d" % (ch.winfo_class(), L(ch, dlg),
                                                ch.winfo_width()))
        # 页签栏
        print("  页签栏第一项           x=%d" % L(dlg._tab_btns["basic"], dlg))
        # 表单第一行
        page = dlg.pages["basic"][1]
        first_row = page.winfo_children()[0]
        print("  表单容器(页内首个子件)  x=%d" % L(first_row, dlg))
        for lbl in first_row.winfo_children():
            print("      行内 %-10s x=%d w=%d" % (lbl.winfo_class(), L(lbl, dlg),
                                              lbl.winfo_width()))
        # 底栏
        foot_inner = dlg.footer.winfo_children()[0]
        print("  底栏 inner            x=%d" % L(foot_inner, dlg))
        for ch in foot_inner.winfo_children():
            print("      底部件 %-12s x=%-6d w=%-6d 右=%d" % (
                ch.winfo_class(), L(ch, dlg), ch.winfo_width(), R(ch, dlg)))
        print()
        print("右侧基准: 弹窗右边缘 - 各元素右缘（差值越小说明右边距越一致）:")
        wr = dlg.winfo_width()
        items = [("头部 inner", head_inner), ("底栏 inner", foot_inner),
                 ("页签栏末项", dlg._tab_btns["advanced"])]
        for n, w in items:
            print("  %-12s 右边距 = %d" % (n, wr - R(w, dlg)))
        dlg.destroy()
        root.update()
    finally:
        try:
            root.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    main()
