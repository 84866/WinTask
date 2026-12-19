"""主窗口版式几何审计（构建修订 7 引入）。

用途：**在没有肉眼/截图的情况下**判定主窗口版式是否正确。断言的是几何关系，
而不是像素颜色，因此对配色调整不敏感、对布局回归敏感。

覆盖：
  1. 表头各列与任务行各列对齐（左端列比左边缘，右端列比右边缘）
  2. 4 张 KPI 卡等高，数字未被裁切
  3. 页头：标题/副标题/时钟/状态胶囊/主按钮均未被裁切且互不重叠
  4. 月历卡片与任务表都在 body 内、宽度合理且不重叠
  5. 任务行高度合理，行内含动作图标与三个操作图标
  6. 暗色主题下无浅色底残留
  7. 交互（折叠月历 / 刷新 / 筛选）
  8. 新建·编辑弹窗（构建修订 8 引入）：头尾固定、行标签对齐、底栏按钮在屏内，
     并用**屏幕取点**验证遮罩确实压暗了主窗口（弹窗无遮罩时此值不变）

用法（在分享包根目录）：
    python scripts/audit_layout.py
退出码 0 = 全部通过；1 = 有未通过项（明细已打印）。
"""
import ctypes
import os
import re
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
sys.path.insert(0, ROOT)

os.environ.setdefault("TEMP", tempfile.gettempdir())

import task_scheduler as ts  # noqa: E402  (必须先插入 ROOT 到 sys.path)

_tmp = tempfile.mkdtemp(prefix="ws_audit_")
ts.CONFIG_DIR = _tmp
ts.CONFIG_FILE = os.path.join(_tmp, "scheduler_config.json")
ts.HISTORY_FILE = os.path.join(_tmp, "history.json")
ts.LOG_DIR = os.path.join(_tmp, "logs")

fails = []


def chk(cond, msg):
    print(("  OK   " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def _screen_pixel(x, y):
    """取屏幕上 (x, y) 的 RGB（用 GDI 直接抓 1x1 位图）。

    用于在**看不到截图**的情况下判定遮罩是否真的生效：弹窗打开前后
    取同一个点，压暗说明遮罩在起作用。
    """
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    hdc = user32.GetDC(0)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, 1, 1)
    gdi32.SelectObject(mdc, bmp)
    gdi32.BitBlt(mdc, 0, 0, 1, 1, hdc, int(x), int(y), 0x00CC0020)  # SRCCOPY

    class _BIH(ctypes.Structure):
        _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
                    ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
                    ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                    ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                    ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                    ("biClrImportant", ctypes.c_uint32)]

    bi = _BIH()
    bi.biSize = ctypes.sizeof(_BIH)
    bi.biWidth, bi.biHeight = 1, -1
    bi.biPlanes, bi.biBitCount, bi.biCompression = 1, 24, 0
    buf = ctypes.create_string_buffer(4)
    gdi32.GetDIBits(mdc, bmp, 0, 1, buf, ctypes.byref(bi), 0)
    b, g, r = buf.raw[0], buf.raw[1], buf.raw[2]
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(0, hdc)
    return (r + g + b) / 3.0


def _pixel_scale(root):
    """逻辑像素 → 物理像素的换算比例。

    取点用屏幕 DC 的物理坐标，而 DPI 非感知进程里 Tk 报的是被系统虚拟化过的
    逻辑坐标（本机 3840 物理屏报成 2560），两者差 1.5×。不换算会取到完全不相干
    的像素（曾因此误判「遮罩没生效」）。
    """
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        phys = ctypes.windll.gdi32.GetDeviceCaps(hdc, 118)   # DESKTOPHORZRES
        ctypes.windll.user32.ReleaseDC(0, hdc)
        logical = root.winfo_screenwidth()
        if logical and phys and abs(phys / float(logical) - 1.0) > 0.01:
            return phys / float(logical)
    except Exception:
        pass
    return 1.0


def _row_labels_in(widget):
    """递归收集「96px 标签列」上的行标签（只看已映射的，跳过折叠区）。"""
    out = []
    for child in widget.winfo_children():
        if not child.winfo_ismapped():
            continue
        try:
            if (child.winfo_class() == "Label" and child.winfo_manager() == "grid"
                    and int(child.grid_info().get("column", -1)) == 0
                    and child.master.grid_columnconfigure(0)["minsize"] == 96):
                out.append(child)
        except Exception:
            pass
        out.extend(_row_labels_in(child))
    return out


def audit_dialog(app):
    """[8] 新建/编辑弹窗版式 + 遮罩实效（构建修订 8）。"""
    print("\n[8] 编辑弹窗（头尾固定 / 栅格对齐 / 遮罩）")
    app.root.lift()
    app.root.update()
    time.sleep(0.4)
    # 取点要落在自家窗口上：临时置顶，避免被其它窗口挡住导致读到无关像素。
    # 置顶窗口的 transient 子窗（遮罩、弹窗）会一并显示在其上。
    try:
        app.root.attributes("-topmost", True)
    except Exception:
        pass
    app.root.update()

    scale = _pixel_scale(app.root)
    print(f"  · 逻辑→物理像素比例 = {scale:g}")

    def sample(pt):
        return _screen_pixel(pt[0] * scale, pt[1] * scale)

    try:
        wx, wy = app.root.winfo_rootx(), app.root.winfo_rooty()
        ww, wh = app.root.winfo_width(), app.root.winfo_height()
        ymid = wy + wh // 2
        # 弹窗居中且几乎占满窗口高度，只有左右两条空档，两侧各取一点更稳。
        # 弹窗宽 720、居中 → 左边缘约在 wx+(ww-720)/2，取点再往左让 48px。
        probe_l = (wx + (ww - 720) // 2 - 48, ymid)
        probe_r = (wx + ww - 140, ymid)
        before = (sample(probe_l), sample(probe_r))
        print(f"  · 基准点 {probe_l}/{probe_r} 亮度 = {before[0]:.0f}/{before[1]:.0f}")

        dlg = ts.TaskEditDialog(app.root, app.tasks[0], palette=app._ui_palette())
        dlg.update_idletasks()
        app.root.update()
        time.sleep(0.5)
        dlg.update_idletasks()
        # 遮罩 → 弹窗 依次置顶，保证「弹窗在遮罩之上」的层序与真实使用一致
        sc0 = dlg._scrim
        for w in (sc0, dlg):
            try:
                if w is not None:
                    w.attributes("-topmost", True)
            except Exception:
                pass
        app.root.update()
        time.sleep(0.3)

        dy = dlg.winfo_rooty()
        dh = dlg.winfo_height()

        # 头/尾固定在滚动区外，且实高被内容撑开
        chk(dlg.header.master is dlg.container and dlg.footer.master is dlg.container,
            "头部与底栏挂在固定层 container（不随内容滚动）")
        chk(dlg.header.winfo_height() >= 40 and dlg.footer.winfo_height() >= 40,
            f"头/尾实高充足 (header={dlg.header.winfo_height()} footer={dlg.footer.winfo_height()})")

        # 底栏按钮完全落在屏幕内（用户截图里保存键被裁掉的问题）
        scr_h = dlg.winfo_screenheight()
        chk(dy + dh <= scr_h - 20,
            f"弹窗整体在屏幕内，底栏可见 (bottom={dy + dh} 屏高={scr_h})")
        chk(dlg.save_btn.winfo_ismapped() == 1 and dlg.save_btn.winfo_width() > 0,
            f"保存按钮已渲染 ({dlg.save_btn.winfo_width()}x{dlg.save_btn.winfo_height()})")

        # 行标签共用 96px 第 0 列 → 左边缘一致
        lefts = [lbl.winfo_rootx() for lbl in _row_labels_in(dlg.content)]
        chk(len(lefts) >= 5 and len(set(lefts)) == 1,
            f"行标签左边缘一致 (n={len(lefts)}, x={sorted(set(lefts))})")

        # 遮罩：独立 Toplevel、覆盖主窗口、35% 不透明度、位于弹窗之下
        sc = dlg._scrim
        chk(sc is not None, "遮罩 Toplevel 已创建")
        if sc is not None:
            chk(abs(sc.winfo_width() - ww) <= 2 and abs(sc.winfo_height() - wh) <= 2,
                f"遮罩尺寸贴合主窗口 ({sc.winfo_width()}x{sc.winfo_height()} vs {ww}x{wh})")
            chk(abs(sc.winfo_rootx() - wx) <= 2 and abs(sc.winfo_rooty() - wy) <= 2,
                f"遮罩位置贴合主窗口 ({sc.winfo_rootx()},{sc.winfo_rooty()})")
            alpha = float(sc.attributes("-alpha"))
            chk(abs(alpha - dlg.SCRIM_ALPHA) < 0.01, f"遮罩不透明度 = {alpha:.2f}")
            app.root.update()
            time.sleep(0.3)
            after = (sample(probe_l), sample(probe_r))
            print(f"  · 同点亮度 打开前={before[0]:.0f}/{before[1]:.0f} "
                  f"打开后={after[0]:.0f}/{after[1]:.0f}")
            want = 1.0 / (1.0 - dlg.SCRIM_ALPHA)
            for side, b, a in zip(("左", "右"), before, after):
                if b < 40:
                    chk(True, f"{side}侧取点过暗、跳过压暗判定 (亮度 {b:.0f})")
                    continue
                ratio = b / a if a else 999
                chk(abs(ratio - want) < 0.12,
                    f"{side}侧遮罩压暗比例 ≈ {want:.2f} (实测 {ratio:.2f}；无遮罩时应为 1.00)")

        # Esc 关闭应同时销毁遮罩
        dlg._request_close()
        app.root.update()
        time.sleep(0.3)
        chk(getattr(dlg, "_scrim", None) is None, "关闭弹窗后遮罩引用已清空")
        back = (sample(probe_l), sample(probe_r))
        chk(all(abs(a - b) < 25 for b, a in zip(before, back)),
            f"关闭后主窗口亮度恢复 ({before[0]:.0f}/{before[1]:.0f} -> {back[0]:.0f}/{back[1]:.0f})")
    except Exception as exc:                                    # pragma: no cover
        chk(False, f"弹窗审计异常：{exc!r}")
    finally:
        try:
            app.root.attributes("-topmost", False)
        except Exception:
            pass


def audit_export_dialog(app):
    """[9] 导出 / 导入配置对话框（构建修订 10）。

    重点核验「界面看到的 == 实际生效的」：预览文件名与 result 必须同一字符串，
    密码开关在不可用时必须真的置灰（而不是开着却无效）。
    """
    print("\n[9] 导出 / 导入配置对话框")
    app.root.lift()
    app.root.update()
    time.sleep(0.3)
    dlg = None
    try:
        dlg = ts.ExportConfigDialog(app.root, app.settings, len(app.tasks),
                                    initial_dir="", palette=app._ui_palette())
        dlg.update_idletasks()
        app.root.update()
        time.sleep(0.35)
        dlg.update_idletasks()

        # 预览文件名 = 实际文件名
        chk(dlg.filename == "".join(t for t, _ in dlg.fn_parts),
            "文件名预览分段与完整文件名一致")
        chk(re.search(r"_\d{4}-\d{2}-\d{2}_\d{6}\.json$", dlg.filename) is not None,
            f"文件名含日期与时分秒 ({dlg.filename})")

        # 三个单选项的可点区域左边缘对齐
        lefts = {row.winfo_rootx() for _v, row, _i, _t, _s in dlg._scope_rows}
        chk(len(lefts) == 1, f"三个导出范围行左边缘一致 (x={sorted(lefts)})")

        # 弹窗整体在屏幕内，底部按钮可见
        dy, dh = dlg.winfo_rooty(), dlg.winfo_height()
        chk(dy + dh <= dlg.winfo_screenheight() - 20,
            f"弹窗整体在屏幕内 (bottom={dy + dh} 屏高={dlg.winfo_screenheight()})")
        chk(dlg.ok_btn.winfo_ismapped() == 1 and dlg.ok_btn.winfo_width() > 0,
            f"导出按钮已渲染 ({dlg.ok_btn.winfo_width()}x{dlg.ok_btn.winfo_height()})")

        # 密码开关：不可用时必须真置灰
        dlg.scope_var.set(ts.EXPORT_SCOPE_TASKS)
        dlg.update_idletasks()
        chk(dlg.password_sw.get_state() == "disabled", "「仅任务」档密码开关置灰")
        dlg.scope_var.set(ts.EXPORT_SCOPE_ALL)
        dlg.update_idletasks()
        chk(dlg.password_sw.get_state() == "normal", "「全部」档密码开关可用")

        # 勾选密码 → 警示条出现，且弹窗随之增高但仍在屏内
        h_before = dlg.winfo_height()
        dlg.password_var.set(True)
        dlg.update_idletasks()
        app.root.update()
        time.sleep(0.3)
        chk(bool(dlg.warn_banner.winfo_manager()), "勾选密码后出现明文警示条")
        chk(dlg.winfo_rooty() + dlg.winfo_height() <= dlg.winfo_screenheight() - 20,
            f"警示条展开后弹窗仍在屏内 (h {h_before} -> {dlg.winfo_height()})")

        # 离开「全部」档自动关闭，避免「开着却无效」
        dlg.scope_var.set(ts.EXPORT_SCOPE_SETTINGS)
        dlg.update_idletasks()
        chk(dlg.password_var.get() is False, "离开「全部」档密码开关自动关闭")
        chk(not dlg.warn_banner.winfo_manager(), "警示条随之隐藏")

        # 遮罩（与编辑弹窗共用基类实现）
        sc = dlg._scrim
        chk(sc is not None, "导出对话框遮罩已创建")
        if sc is not None:
            alpha = float(sc.attributes("-alpha"))
            chk(abs(alpha - dlg.SCRIM_ALPHA) < 0.01, f"遮罩不透明度 = {alpha:.2f}")

        dlg._ok()
        chk(dlg.result is not None and dlg.result["filename"] == dlg.filename,
            "result 的文件名与预览完全一致")
        app.root.update()

        # 导入对话框：文件不含设置/邮件时，对应分组必须置灰且勾选无效
        d2 = ts.ImportConfigDialog(app.root, "old.json", {}, has_settings=False,
                                   has_email=False, task_count=3, current_count=0,
                                   palette=app._ui_palette())
        d2.update_idletasks()
        d2.settings_var.set(True)
        d2._ok()
        chk(d2.result["import_settings"] is False and d2.result["import_email"] is False,
            "文件不含设置/邮件时勾选也不会导入")
        chk(set(d2.result) == {"import_tasks", "import_settings", "import_email",
                               "import_host_id"},
            f"导入结果键固定四项 ({sorted(d2.result)})")
        d2.destroy()
    except Exception as exc:                                    # pragma: no cover
        chk(False, f"导出/导入对话框审计异常：{exc!r}")
    finally:
        try:
            if dlg is not None:
                dlg.destroy()
        except Exception:
            pass


def main():
    app = ts.SchedulerApp()
    try:
        app.root.geometry("1280x780+40+40")
        app.root.update()
        app.tasks = [
            {"id": 1, "name": "每日数据备份", "action": "启动", "path": r"D:\scripts\backup.bat",
             "time": "08:00", "repeat": "weekly", "days": [0, 1, 2, 3, 4], "enabled": True,
             "skip_dates": []},
            {"id": 2, "name": "下班自动关机", "action": "关机", "path": "shutdown /s /t 60",
             "time": "18:30", "repeat": "weekly", "days": [0, 1, 2, 3, 4], "enabled": True,
             "skip_dates": []},
            {"id": 3, "name": "周报邮件提醒", "action": "显示提醒", "args": "zhang@corp.com",
             "time": "17:00", "repeat": "weekly", "days": [4], "enabled": False,
             "skip_dates": []},
            {"id": 4, "name": "整点补水提醒", "action": "显示提醒", "args": "喝水",
             "time": "09:00", "repeat": "interval", "every_n": 2, "every_unit": "hours",
             "enabled": True, "skip_dates": []},
        ]
        app._refresh_list()
        app.root.update()

        print("\n[1] 表头 vs 行 列对齐")
        info = app._row_frames[1]
        for col, hdr_lbl in enumerate(app._th_labels):
            cell = info["frame"].grid_slaves(column=col, row=0)[0]
            if col == len(app._th_labels) - 1:
                d = ((hdr_lbl.winfo_rootx() + hdr_lbl.winfo_width())
                     - (cell.winfo_rootx() + cell.winfo_width()))
                chk(abs(d) <= 4, f"第 {col + 1} 列(右对齐) 右边缘对齐 (差 {d}px)")
            else:
                d = hdr_lbl.winfo_rootx() - cell.winfo_rootx()
                chk(abs(d) <= 2, f"第 {col + 1} 列左边缘对齐 (差 {d}px)")

        print("\n[2] KPI 卡")
        cards = [app._kpi[k]["val"].master for k in app._kpi]
        hs = [c.winfo_height() for c in cards]
        chk(len(set(hs)) == 1, f"KPI 卡等高 (heights={hs})")
        for k, info_k in app._kpi.items():
            v = info_k["val"]
            chk(v.winfo_height() >= v.winfo_reqheight(),
                f"KPI {k} 数字未被裁切 ({v.winfo_height()} >= {v.winfo_reqheight()})")

        print("\n[3] 页头")
        for name, w in (("标题", app.title_lbl), ("副标题", app.subtitle_lbl)):
            chk(w.winfo_height() >= w.winfo_reqheight(), f"{name}未裁切")
        chk(bool(app.subtitle_lbl.cget("text")), "副标题非空")
        bc = app.big_clock
        chk(bc.winfo_height() >= bc.winfo_reqheight(), "紧凑时钟未裁切")
        chk(bool(bc.time_lbl.cget("text")), f"时钟时间非空 ({bc.time_lbl.cget('text')})")
        chk(bool(bc.cd_lbl.cget("text")), f"倒计时非空 ({bc.cd_lbl.cget('text')})")
        chk(app.sched_state_lbl.winfo_height() >= app.sched_state_lbl.winfo_reqheight(),
            "状态胶囊文字未裁切")
        gap = app.sched_pill.winfo_rootx() - (bc.winfo_rootx() + bc.winfo_width())
        chk(gap >= -1, f"时钟与状态胶囊不重叠 (间隙 {gap}px)")
        btn_r = app.new_task_btn.winfo_rootx() + app.new_task_btn.winfo_width()
        win_r = app.root.winfo_rootx() + app.root.winfo_width()
        chk(btn_r <= win_r, f"新建按钮未溢出窗口 ({btn_r} <= {win_r})")

        print("\n[4] 双栏区域")
        chk(app.cal_panel.winfo_ismapped() == 1, "月历卡片已显示")
        chk(app.list_container.winfo_ismapped() == 1, "任务表已显示")
        chk(app.cal_panel.winfo_width() >= 280, f"月历卡片宽度合理 ({app.cal_panel.winfo_width()}px)")
        chk(app.list_container.winfo_width() >= 600,
            f"任务表宽度合理 ({app.list_container.winfo_width()}px)")
        chk((app.cal_panel.winfo_rootx() + app.cal_panel.winfo_width())
            <= app.list_container.winfo_rootx(), "月历在任务表左侧且不重叠")
        chk(app.mini_cal.winfo_height() >= app.mini_cal.winfo_reqheight(), "月历未被纵向压缩")

        print("\n[5] 任务行")
        for tid, info_t in app._row_frames.items():
            h = info_t["frame"].winfo_height()
            chk(60 <= h <= 90, f"行 {tid} 高度在 60~90px ({h}px)")
        icons = []

        def walk(w):
            if hasattr(w, "_name") and w.winfo_class() == "Canvas":
                icons.append(w._name)
            for c in w.winfo_children():
                walk(c)

        walk(info["frame"])
        chk(any(n in icons for n in ("play", "power", "bell")), f"行内含动作图标 ({icons})")
        chk(all(n in icons for n in ("play", "pencil", "dots")), "行含操作三图标")

        print("\n[6] 深色主题")
        from theme import UI
        app._apply_theme("dark")
        app.root.update()
        light = {UI["bg"].upper(), UI["surface"].upper(), UI["border"].upper()}
        bad = []
        for w in (app.mainarea, app.list_container, app.list_inner, app.title_lbl,
                  app.subtitle_lbl, app.cal_panel, app._th_labels[0]):
            try:
                if str(w.cget("bg")).upper() in light:
                    bad.append(str(w))
            except Exception:
                pass
        chk(not bad, f"暗色下无浅色底残留 ({bad})")
        app._apply_theme("light")
        app.root.update()

        print("\n[7] 交互")
        w0 = app.list_container.winfo_width()
        app._toggle_calendar()
        app.root.update()
        chk(app.cal_panel.winfo_ismapped() == 0 and app.list_container.winfo_width() > w0,
            f"折叠月历生效且任务表变宽 ({w0} -> {app.list_container.winfo_width()})")
        app._toggle_calendar()
        app.root.update()
        chk(app.cal_panel.winfo_ismapped() == 1, "恢复月历生效")

        # [8] 弹窗（含遮罩实效）
        audit_dialog(app)
        # [9] 导出 / 导入配置对话框
        audit_export_dialog(app)
    finally:
        try:
            app.root.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    main()
    print("\n=== 结果 ===")
    if fails:
        print(f"{len(fails)} 项未通过：")
        for f in fails:
            print("  -", f)
        sys.exit(1)
    print("全部通过")
