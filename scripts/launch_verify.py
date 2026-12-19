#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""启动刚构建的 WinTask onedir EXE，并核验主窗口标题出现。

用法:
  python scripts/launch_verify.py [exe_path]

- 先 taskkill 旧实例（单实例互斥），再后台拉起新 EXE（DETACHED，工具返回后不退出）。
- 轮询 ~30s，用 win32gui 枚举窗口标题，确认含「Windows 定时任务工具」的可见窗口出现。
- 输出: [OK]/[TIMEOUT] + 找到的窗口标题。
"""
import os, sys, time, subprocess, datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_EXE = os.path.join(BASE, "dist", "WinTask", "WinTask.exe")
EXE = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_EXE

def log(*a):
    print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}]", *a, flush=True)

if not os.path.exists(EXE):
    log(f"[FAIL] EXE 不存在: {EXE}")
    sys.exit(2)

# 1) 清旧实例（单实例互斥：第二实例 sys.exit(0)）
try:
    r = subprocess.run(["taskkill", "/F", "/IM", "WinTask.exe"],
                       capture_output=True, text=True, timeout=10)
    log("taskkill:", (r.stdout or r.stderr).strip().replace("\n", " ") or "无旧实例")
except Exception as e:
    log("taskkill 异常(忽略):", e)

# 2) 后台拉起（DETACHED，工具返回后进程不退出）
log(f"启动: {EXE}")
try:
    subprocess.Popen(
        [EXE],
        cwd=os.path.dirname(EXE),
        creationflags=0x00000008 | 0x00000200,  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        close_fds=True,
    )
except Exception as e:
    log(f"[FAIL] 启动失败: {e}")
    sys.exit(3)

# 3) 轮询窗口标题
try:
    import win32gui
except Exception as e:
    log(f"[WARN] 无 pywin32，跳过标题核验: {e}")
    sys.exit(0)

TARGET = "Windows 定时任务工具"
found = []
deadline = time.time() + 35
while time.time() < deadline:
    found = []
    def cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            t = win32gui.GetWindowText(hwnd)
            if t and TARGET in t:
                found.append(t)
    win32gui.EnumWindows(cb, None)
    if found:
        break
    time.sleep(1.0)

if found:
    log(f"[OK] 主窗口已出现: {found[0]}")
    sys.exit(0)
else:
    log("[TIMEOUT] 35s 内未检测到主窗口标题，请手动检查（可能正在解包或启动报错）。")
    sys.exit(1)
