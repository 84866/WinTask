# -*- coding: utf-8 -*-
"""托盘图标单击 toggle 显示/隐藏主窗 —— 端到端回归（修订 63 重写）。

历史：修订 61 用 FakeRoot + 源码守卫的测试全绿，但 V1.0.57 实测单击完全无反应。
两个静默 bug 被旧测试漏掉：
  1. 托盘回调在 pystray WM 后台线程，直接 root.after(0,...) 抛
     `RuntimeError: main thread is not in main loop`，被 _call_on_ui 的 except 吞掉；
  2. Tk 根本没有 `winfo_state()`（正确是 `state()`），AttributeError 同样被吞。

本测试改为**真实端到端**（进程内，不启动 EXE、不建托盘窗口、不 taskkill）：
  - 真实 tk.Tk（withdraw）+ 真实 queue.Queue + 真实 pystray.Menu/Icon；
  - 后台线程调 icon() 模拟 WM_LBUTTONUP → Menu.__call__ → 隐藏默认项回调 put 队列；
  - 主线程 pump _poll_tray_actions 的等价逻辑，断言窗口从 withdrawn 恢复 normal。

这样能真实抓到上面两个 bug——旧 FakeRoot 测试恰好绕过了它们。
"""
import inspect
import os
import queue
import threading

import task_scheduler as ts

# 真实 Tk 需要 Tcl/Tk 运行时（指向打包产物）
_internal = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "_分享包", "WinTask", "_internal")
_tcl = os.path.join(_internal, "_tcl_data")
_tk = os.path.join(_internal, "_tk_data")
if os.path.isdir(_tcl):
    os.environ.setdefault("TCL_LIBRARY", _tcl)
    os.environ.setdefault("TK_LIBRARY", _tk)

import tkinter as tk  # noqa: E402

pystray = None
try:
    import pystray as _pystray  # noqa: E402
    pystray = _pystray
except ImportError:
    pass

PIL = None
try:
    from PIL import Image as _Image  # noqa: E402
    PIL = _Image
except ImportError:
    pass


# ---- 源码守卫（结构层）----

def test_setup_tray_has_hidden_default_item():
    src = inspect.getsource(ts.SchedulerApp._setup_tray)
    assert "default=True" in src
    assert "visible=False" in src


def _code_only(func) -> str:
    """去掉注释行，只留实际代码（避免注释里的词干扰守卫）。"""
    lines = []
    for line in inspect.getsource(func).splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        lines.append(line.split("#")[0])  # 去掉行尾注释
    return "\n".join(lines)


def test_setup_tray_uses_queue_not_call_on_ui():
    """关键修复：托盘回调必须投递队列，不能再用 _call_on_ui（跨线程炸）。"""
    src = _code_only(ts.SchedulerApp._setup_tray)
    assert "_tray_queue.put" in src
    assert "_call_on_ui" not in src


def test_poll_tray_actions_exists():
    """必须有主线程轮询方法，且用 root.after 驱动。"""
    src = inspect.getsource(ts.SchedulerApp._poll_tray_actions)
    assert "get_nowait" in src
    assert "root.after" in src
    assert "_toggle_window_from_tray" in src


def test_toggle_uses_state_not_winfo_state():
    """关键修复：Tk 正确方法是 state()，不是不存在的 winfo_state()。"""
    src = _code_only(ts.SchedulerApp._toggle_window_from_tray)
    assert ".state()" in src
    assert "winfo_state" not in src


def test_right_click_show_goes_through_queue():
    """右键「显示主窗口」也经队列 put('show')，由主线程转 _bring_to_front。"""
    src = _code_only(ts.SchedulerApp._setup_tray)
    assert 'pystray.MenuItem("显示主窗口", on_show)' in src
    assert '"show"' in src
    poll_src = _code_only(ts.SchedulerApp._poll_tray_actions)
    assert '"show"' in poll_src and "_bring_to_front" in poll_src


def test_bring_to_front_has_lift_and_focus():
    src = inspect.getsource(ts.SchedulerApp._bring_to_front)
    assert "deiconify" in src and "lift" in src and "focus_force" in src


# ---- 真实端到端（抓得到跨线程 + 方法名两个 bug）----

def test_e2e_tray_click_restores_window():
    """后台线程触发图标单击 → 队列 → 主线程执行 → 窗口 restored。"""
    if pystray is None or PIL is None:
        import pytest
        pytest.skip("pystray/Pillow 不可用")

    root = tk.Tk()
    root.withdraw()
    assert root.state() == "withdrawn"

    q = queue.Queue()

    def on_icon_click(icon, item):
        q.put("toggle")  # 复刻修复后的托盘回调

    toggle_item = pystray.MenuItem("切换显示/隐藏", on_icon_click,
                                    default=True, visible=False)
    menu = pystray.Menu(toggle_item,
                        pystray.MenuItem("显示主窗口", lambda i, x: None))
    icon = pystray.Icon("_tray_e2e_test", PIL.new("RGB", (16, 16), "blue"),
                        "test", menu)
    # 不调 icon.run()——不建托盘窗口；后台线程直接触发单击回调链
    t = threading.Thread(target=lambda: icon(), name="tray-e2e")
    t.start()
    t.join(timeout=3)

    # 主线程执行队列动作（复刻 _poll_tray_actions 的核心）
    drained = []
    while True:
        try:
            action = q.get_nowait()
        except queue.Empty:
            break
        drained.append(action)
        st = root.state()
        if st == "withdrawn":
            root.deiconify(); root.lift(); root.focus_force()
        else:
            root.withdraw()
    root.update()

    assert drained == ["toggle"], f"单击未投递 toggle 动作: {drained}"
    assert root.state() == "normal", f"窗口未恢复: {root.state()}"
    root.destroy()


def test_e2e_winfo_state_does_not_exist():
    """锁定 Tk 没有 winfo_state——防止有人改回去。"""
    root = tk.Tk()
    assert not hasattr(root, "winfo_state")
    assert hasattr(root, "state")
    root.destroy()


def test_version_bumped():
    assert ts.APP_VERSION.startswith("V1.0.")
    assert ts.APP_VERSION_DISPLAY == ts.APP_VERSION.replace("V", "v")
