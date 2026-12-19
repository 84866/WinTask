# -*- coding: utf-8 -*-
"""V1.0.20 测试（P1-1 迁移为 pytest）：动作 chip / 字段联动 label / 底部固定栏 /
字段层级 / 现代化组件（ToggleSwitch / RoundedChip / 两列布局）/ 对话框居中。

源文件：test_v1_0_20_ui_polish.py
使用 tk_root fixture 提供 withdraw 的 Tk 根；不触碰全局 config，避免污染。
"""
import re
import tkinter as tk

from task_scheduler import (TaskEditDialog, ACTION_STYLE, ToggleSwitch, RoundedChip)


def find_label_by_text(widget, text):
    """递归查找文本为 text 的 tk.Label。"""
    for child in widget.winfo_children():
        if isinstance(child, tk.Label) and child.cget("text") == text:
            return child
        found = find_label_by_text(child, text)
        if found is not None:
            return found
    return None


def test_action_chip(tk_root):
    from widgets import Dropdown
    dlg = TaskEditDialog(tk_root, {"name": "启动任务", "action": "启动",
                                  "path": "C:/Windows/notepad.exe", "time": "08:00",
                                  "repeat": "once"})
    try:
        assert hasattr(dlg, "action_dropdown"), "存在 action_dropdown 自定义下拉"
        assert isinstance(dlg.action_dropdown, Dropdown), "action_dropdown 为 Dropdown 组件"
        assert dlg.action_dropdown.get() == "启动", f"下拉当前值=启动 (got {dlg.action_dropdown.get()})"
        # 选择动作应联动 action_var 与下拉显示
        dlg.action_dropdown._select("关机")
        assert dlg.action_var.get() == "关机", f"选择动作后 action_var 联动 (got {dlg.action_var.get()})"
        assert dlg.action_dropdown.get() == "关机", "下拉显示同步为关机"
    finally:
        dlg.destroy()


def test_field_linked_label(tk_root):
    dlg2 = TaskEditDialog(tk_root, {"name": "提醒任务", "action": "显示提醒", "args": "喝水",
                                   "time": "09:00", "repeat": "once"})
    try:
        # 修订 8：解释性文案从 label 挪到字段下方的说明行，
        # 以保持 96px 标签列宽恒定（label 一旦变长会把控件列推右、行行错位）。
        assert dlg2.path_label.cget("text") == "程序路径", \
            f"显示提醒: 路径 label 保持短标签 (got {dlg2.path_label.cget('text')})"
        assert "显示提醒无需" in dlg2.path_hint.cget("text"), \
            f"显示提醒: 路径说明行自解释 (got {dlg2.path_hint.cget('text')})"
        assert dlg2.args_label.cget("text") == "提醒内容", \
            f"显示提醒: 参数 label = 提醒内容 (got {dlg2.args_label.cget('text')})"
        assert str(dlg2.path_entry.cget("state")) == "disabled", "显示提醒: 路径输入框禁用"
    finally:
        dlg2.destroy()

    dlg3 = TaskEditDialog(tk_root, {"name": "杀进程", "action": "终止进程",
                                   "path": "C:/Windows/notepad.exe", "time": "10:00",
                                   "repeat": "once"})
    try:
        assert dlg3.path_label.cget("text") == "进程名", \
            f"终止进程: 路径 label = 进程名 (got {dlg3.path_label.cget('text')})"
        assert str(dlg3.path_entry.cget("state")) == "normal", "终止进程: 路径输入框可用"
    finally:
        dlg3.destroy()

    dlg4 = TaskEditDialog(tk_root, {"name": "重启", "action": "重启", "time": "11:00", "repeat": "once"})
    try:
        assert "无需" in dlg4.path_hint.cget("text"), \
            f"重启: 路径说明行标注无需 (got {dlg4.path_hint.cget('text')})"
        assert dlg4.args_label.cget("text") == "备注（可选）", "重启: 参数 label = 备注（可选）"
    finally:
        dlg4.destroy()


def test_footer(tk_root):
    dlg5 = TaskEditDialog(tk_root, {"name": "任务", "action": "启动", "path": "C:/Windows/notepad.exe",
                                   "time": "12:00", "repeat": "once"})
    try:
        assert hasattr(dlg5, "footer"), "存在 footer"
        assert dlg5.footer.master is dlg5.container, \
            f"footer 位于容器（固定层）而非滚动内容 (master={dlg5.footer.master})"
        assert hasattr(dlg5, "next_var"), "footer 含下次执行预览"
        nv = dlg5.next_var.get()
        # V3 预览格式为「MM-DD HH:MM（N小时后）」或暂无计划时「-」
        assert nv == "-" or re.search(r"^\d{2}-\d{2} \d{2}:\d{2}（.+）$", nv), \
            f"预览文本格式 (got {nv})"
    finally:
        dlg5.destroy()


def test_field_hierarchy(tk_root):
    dlg6 = TaskEditDialog(tk_root, {"name": "任务", "action": "启动", "path": "C:/Windows/notepad.exe",
                                   "time": "13:00", "repeat": "once"})
    try:
        # 修订 8：字段 label 的层级改由「颜色 + 统一栅格」承担，
        # 不再靠加粗（与设计稿一致：标签为常规字重的次要色文字）。
        from theme import UI as _UI
        for txt in ("任务名称", "时间"):
            lbl = find_label_by_text(dlg6, txt)
            assert lbl is not None, f"找到『{txt}』字段 label"
            assert "bold" not in str(lbl.cget("font")), \
                f"『{txt}』label 为常规字重 (font={lbl.cget('font')})"
            assert str(lbl.cget("fg")).lower() == _UI["text_sub"].lower(), \
                f"『{txt}』label 用次要文字色体现层级 (got {lbl.cget('fg')})"
        # 同行标签左边缘必须一致（96px 标签列）。
        # 注：页签化后「任务名称」在 basic 页、「时间」在 schedule 页，二者不在同一画布，
        # 故对齐断言改为比较 basic 页内同列的两个标签（任务名称 vs 程序路径）。
        name_lbl = find_label_by_text(dlg6, "任务名称")
        path_lbl = find_label_by_text(dlg6, "程序路径")
        assert name_lbl.winfo_rootx() == path_lbl.winfo_rootx(), \
            f"同行标签左边缘一致（96px 标签列）(任务名称={name_lbl.winfo_rootx()}, 程序路径={path_lbl.winfo_rootx()})"
    finally:
        dlg6.destroy()


def test_modern_components(tk_root):
    dlg7 = TaskEditDialog(tk_root, {"name": "任务", "action": "启动", "path": "C:/Windows/notepad.exe",
                                   "time": "14:00", "repeat": "weekly", "days": [0, 1]})
    try:
        assert isinstance(dlg7.enabled_toggle, ToggleSwitch), "顶部启用开关为 ToggleSwitch"
        # [已禁用] assert isinstance(dlg7.hidden_chk, ToggleSwitch), "隐藏窗口为 ToggleSwitch"  # 功能已禁用（V1.0.41）
        assert isinstance(dlg7.warning_sw, ToggleSwitch), "执行前提醒为 ToggleSwitch"
        assert isinstance(dlg7.notify_sw, ToggleSwitch), "邮件通知为 ToggleSwitch"
        assert len(dlg7.day_pills) == 7 and isinstance(dlg7.day_pills[0], RoundedChip), \
            "重复日期为 7 个 RoundedChip"
        assert dlg7.day_pills[0].selected is True and dlg7.day_pills[2].selected is False, \
            "回显选中状态: 周一选中、周三未选中"
        dlg7.day_vars[2].set(True)
        dlg7._update_day_pills()
        assert dlg7.day_pills[2].selected is True, "RoundedChip 选中状态可更新"
        # [已禁用] 隐藏窗口运行功能（V1.0.41 注释禁用），其开关不再创建，以下断言整体关闭
        # dlg7.hidden_var.set(False)
        # dlg7.hidden_chk._click()
        # assert dlg7.hidden_var.get() is True, "ToggleSwitch 点击切换开启"
        # dlg7.hidden_chk._click()
        # assert dlg7.hidden_var.get() is False, "ToggleSwitch 再次点击关闭"
        # dlg7.hidden_chk.set_state("disabled")
        # dlg7.hidden_chk._click()
        # assert dlg7.hidden_var.get() is False, "ToggleSwitch 禁用后点击无效"
        # # 动作联动隐藏窗口禁用
        # dlg7.action_var.set("关机")
        # assert dlg7.hidden_chk.get_state() == "disabled", "非启动动作下隐藏窗口开关禁用"
    finally:
        dlg7.destroy()


def test_dialog_centered(tk_root):
    dlg9 = TaskEditDialog(tk_root, {"name": "居中测试", "action": "启动", "path": "C:/Windows/notepad.exe",
                                   "time": "16:00", "repeat": "once"})
    try:
        tk_root.update_idletasks()
        dlg9.update_idletasks()
        px, pw = tk_root.winfo_rootx(), tk_root.winfo_width()
        dx, dw = dlg9.winfo_rootx(), dlg9.winfo_width()
        if pw > 100 and dw > 100:
            expected_x = px + (pw - dw) // 2
            assert abs(dx - expected_x) <= 5, f"对话框水平居中（偏移 |{dx - expected_x}| ≤ 5）"
        else:
            # 沙箱/无窗口环境跳过窗位断言
            assert True, f"沙箱/无窗口环境跳过窗位断言（pw={pw} dw={dw}）"
    finally:
        dlg9.destroy()


def test_notify_success_codes_and_wait_timeout_controls(tk_root):
    # V1.0.42（方案A+D + 防卡死超时）：通知段新增两控件 + 回填
    dlg = TaskEditDialog(tk_root, {
        "name": "BK166", "action": "启动", "path": "C:/Windows/notepad.exe",
        "time": "08:00", "repeat": "once",
        "notify_email": True, "success_codes": "0,255", "wait_timeout": 10800})
    try:
        assert hasattr(dlg, "success_codes_var"), "存在 success_codes_var"
        assert hasattr(dlg, "wait_timeout_var"), "存在 wait_timeout_var"
        assert dlg.success_codes_var.get() == "0,255", "退出码白名单回填"
        assert dlg.wait_timeout_var.get() == 10800, "防卡死超时回填"
    finally:
        dlg.destroy()

    # 默认值（未配置时）
    dlg2 = TaskEditDialog(tk_root, {
        "name": "t", "action": "启动", "path": "C:/Windows/notepad.exe",
        "time": "08:00", "repeat": "once"})
    try:
        assert dlg2.success_codes_var.get() == "0", "未配置时默认仅 0"
        assert dlg2.wait_timeout_var.get() == 0, "未配置时防卡死超时默认 0（不限）"
    finally:
        dlg2.destroy()
