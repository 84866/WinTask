"""弹窗几何精确测量：每页的内容高 / 视口高 / 是否被裁 / 滚动条状态。

回答两个问题（不靠肉眼）：
  1. 短页（执行计划）底部为什么留 250px 空白 —— 是 minsize(660,520) 卡住还是别的原因
  2. 不需要滚动的页为什么会常驻显示页内滚动条
"""
import ctypes
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import task_scheduler as ts  # noqa: E402

_tmp = tempfile.mkdtemp(prefix="ws_dlggeom_")
ts.CONFIG_DIR = _tmp
ts.CONFIG_FILE = os.path.join(_tmp, "scheduler_config.json")
ts.HISTORY_FILE = os.path.join(_tmp, "history.json")
ts.LOG_DIR = os.path.join(_tmp, "logs")

TASK = {
    "id": 1, "name": "11", "action": "显示提醒", "args": "3123123121", "path": "",
    "repeat": "once", "time": "08:00", "date": "2026-09-17", "enabled": False,
    "warn_before": True, "warn_lead": 60, "skip_dates": [],
}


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
            app.executor.stop()          # 别让示例任务真的被触发
        except Exception as e:
            print("executor.stop 跳过:", e)
        root.update()

        dlg = ts.TaskEditDialog(root, dict(TASK), palette=app._ui_palette())
        dlg.update_idletasks()
        root.update()
        time.sleep(1.0)
        # 注意：本脚本只量几何，不需要置顶。若置顶，用户误点遮罩会触发
        # _on_global_click → 弹窗被关掉，测量中途 "bad window path name"。
        root.update()
        time.sleep(0.8)

        head = dlg.header.winfo_reqheight()
        tabh = dlg.tabbar.winfo_reqheight()
        foot = dlg.footer.winfo_reqheight()
        chrome = head + tabh + foot
        print("固定件 头/页签/尾 = %d/%d/%d  合计 %d" % (head, tabh, foot, chrome))
        print("minsize =", dlg.minsize(), " maxsize =", dlg.maxsize())
        print("屏幕高 =", dlg.winfo_screenheight())
        print()
        hdr = ("%-9s %-7s %-8s %-8s %-9s %-8s %-9s %-8s %s" % (
            "页签", "窗高", "视口高", "内容req", "内容实高", "内容底", "视口底", "留白", "滚动条"))
        print(hdr)
        print("-" * len(hdr))
        for key in ("basic", "schedule", "remind", "advanced"):
            dlg._select_tab(key)
            for _ in range(4):
                dlg.update_idletasks()
                root.update()
                time.sleep(0.25)
            cv, inner = dlg.pages[key]
            dlg.update_idletasks()
            wh = dlg.winfo_height()
            cvh = cv.winfo_height()
            req = inner.winfo_reqheight()
            ih = inner.winfo_height()
            bottoms = [c.winfo_y() + c.winfo_height()
                       for c in inner.winfo_children() if c.winfo_ismapped()]
            cbottom = max(bottoms) if bottoms else 0
            scroll = ("显示/mapped" if dlg.page_scroll.winfo_ismapped()
                      else ("已 grid" if dlg.page_scroll.winfo_manager() else "隐藏"))
            print("%-9s %-7d %-8d %-8d %-9d %-8d %-9d %-8d %s" % (
                key, wh, cvh, req, ih, cbottom, cvh, cvh - cbottom, scroll))
        print()
        print("说明：「内容req」= winfo_reqheight（_fit_window / _update_page_scroll 用的值）")
        print("      「留白」= 视口底 - 内容底，正值表示下方空白像素数")
        print("      「窗高」若恒为 520 则说明被 minsize(660,520) 卡死，未随内容收缩")

        # 直接验证 _fit_window 的意图值 vs 实际生效值
        dlg._select_tab("schedule")
        dlg.update_idletasks()
        inner = dlg.pages["schedule"][1]
        inner.update_idletasks()
        want = inner.winfo_reqheight() + chrome
        print()
        print("执行计划页 若按内容自适应应为 %d px，实际 %d px，被 minsize 抬高 %d px"
              % (want, dlg.winfo_height(), dlg.winfo_height() - want))

        # ---- vertical budget: 窗口高度到底被谁吃掉 ----
        root.update()
        time.sleep(0.4)
        print()
        print("垂直预算分解（geometry=%s）:" % dlg.geometry())
        layers = [
            ("dialog           ", dlg),
            ("  container      ", dlg.container),
            ("    header       ", dlg.header),
            ("    tabbar       ", dlg.tabbar),
            ("    page_holder  ", dlg.page_holder),
            ("      canvas(basic)", dlg.pages["basic"][0]),
            ("    footer       ", dlg.footer),
        ]
        for name, w in layers:
            try:
                print("   %s 实高=%4d  请求高=%4d  manager=%s" % (
                    name, w.winfo_height(), w.winfo_reqheight(), w.winfo_manager()))
            except Exception as e:
                print("   %s 读取失败 %r" % (name, e))
        tot = (dlg.header.winfo_height() + dlg.tabbar.winfo_height()
               + dlg.footer.winfo_height())
        print("   头+页签+尾 实高合计 = %d ; 窗口实高 = %d ; 差额(理论可视区) = %d"
              % (tot, dlg.winfo_height(), dlg.winfo_height() - tot))
        print("   但画布实高 = %d  → 不明去向 %d px"
              % (dlg.pages["basic"][0].winfo_height(),
                 dlg.winfo_height() - tot - dlg.pages["basic"][0].winfo_height()))

        # ---- 对照实验：给 page_holder 的 row 0 加权重 ----
        # 假设：page_holder 只有 columnconfigure(0, weight=1)，缺 rowconfigure(0,...)，
        # 导致 4 个画布停在请求高度（265）而不是撑满可视区（358）。
        print()
        print("=== 对照实验：page_holder.rowconfigure(0, weight=1) 之后 ===")
        dlg.page_holder.rowconfigure(0, weight=1)
        root.update()
        time.sleep(0.5)
        print("  画布实高 = %d （实验前 265）" % dlg.pages["basic"][0].winfo_height())
        print("  %-9s %-8s %-8s %-8s %s" % ("页签", "视口高", "内容req", "留白", "滚动条"))
        for key in ("basic", "schedule", "remind", "advanced"):
            dlg._select_tab(key)
            for _ in range(3):
                dlg.update_idletasks()
                root.update()
                time.sleep(0.2)
            cv, inner = dlg.pages[key]
            dlg.update_idletasks()
            scroll = ("显示" if dlg.page_scroll.winfo_ismapped()
                      else ("已grid" if dlg.page_scroll.winfo_manager() else "隐藏"))
            print("  %-9s %-8d %-8d %-8d %s" % (
                key, cv.winfo_height(), inner.winfo_reqheight(),
                cv.winfo_height() - inner.winfo_reqheight(), scroll))

        dlg.destroy()
        root.update()
    finally:
        try:
            root.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    main()
