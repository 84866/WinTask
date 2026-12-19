#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解压级启动验收：把发布 ZIP 解压到临时目录并实际拉起 EXE，验证「能启动」。

为什么需要它（修订 32 教训）：
    打包脚本曾按扩展名误排 ``WinTask/_internal/base_library.zip``，
    ZIP 校验（testzip / 条目数 / MD5）**全部通过**，但用户解压后双击 EXE
    直接报 ``Failed to start embedded python interpreter!``。
    → 「包能解开」≠「程序能跑」。必须在**解压后的副本**上真机启动。

判定标准：
    1. ZIP 内 ``_internal/base_library.zip``、``_internal/python313.dll`` 存在；
    2. 解压后同样存在；
    3. 启动后进程存活，且出现标题含 ``WinTask`` 的可见窗口；
    4. stdout/stderr 与弹窗中不出现 ``Failed to start embedded python interpreter``
       或 ``Failed to load Python DLL``。

用法：
    python scripts/verify_extract_launch.py [ZIP路径 | 已解压根目录] [--keep]
      - 传 ZIP：解压到临时目录后验收（默认）
      - 传目录：直接验收该目录下的 WinTask/WinTask.exe（原地启动，不清理）
    退出码 0 = 通过，1 = 失败。
"""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

DEFAULT_ZIP = r"E:/AI-tools/WinTask_v1.0.31.zip"
REQUIRED_INTERNAL = ["base_library.zip", "python313.dll"]
BAD_MARKERS = [
    "Failed to start embedded python interpreter",
    "Failed to load Python DLL",
]
WAIT_SECONDS = 35

user32 = ctypes.windll.user32
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


def log(*a):
    print("[verify]", *a, flush=True)


def all_window_titles():
    titles = []

    def _cb(hwnd, _l):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if buf.value:
                    titles.append(buf.value)
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return titles


def main():
    argv = [a for a in sys.argv[1:] if not a.startswith("--")]
    keep = "--keep" in sys.argv
    target = argv[0] if argv else DEFAULT_ZIP

    work = None
    temp_created = False   # 只有我们自己 mkdtemp 出来的临时目录才允许删除
    if os.path.isdir(target):
        # 直接验收「已解压目录」：该目录应含 WinTask/WinTask.exe
        work = target
        log("原地验收已解压目录 ->", work)
    elif os.path.isfile(target):
        # ---- 1) ZIP 内静态检查 ----
        with zipfile.ZipFile(target) as z:
            names = z.namelist()
            for f in REQUIRED_INTERNAL:
                key = "WinTask/_internal/" + f
                if key not in names:
                    log("FATAL: ZIP 内缺", key)
                    return 1
            log("ZIP 静态检查通过（%d 条目，含 base_library.zip / python313.dll）" % len(names))

        # ---- 2) 解压到临时目录 ----
        work = tempfile.mkdtemp(prefix="winsched_verify_")
        temp_created = True
        log("解压 ->", work)
        with zipfile.ZipFile(target) as z:
            z.extractall(work)
    else:
        log("FATAL: 路径不存在 ->", target)
        return 1

    exe = os.path.join(work, "WinTask", "WinTask.exe")
    internal = os.path.join(work, "WinTask", "_internal")
    if not os.path.isfile(exe):
        log("FATAL: 未找到 EXE ->", exe)
        return 1
    for f in REQUIRED_INTERNAL:
        p = os.path.join(internal, f)
        if not os.path.isfile(p):
            log("FATAL: 缺", p)
            return 1
    log("关键文件齐全（含 base_library.zip）")

    # ---- 3) 清掉遗留实例（单实例互斥会让新实例静默退出）----
    subprocess.run(["taskkill", "/F", "/IM", "WinTask.exe"],
                   capture_output=True)
    time.sleep(1.5)

    out_f = open(os.path.join(work, "_stdout.txt"), "wb")
    err_f = open(os.path.join(work, "_stderr.txt"), "wb")
    log("启动:", exe)
    proc = subprocess.Popen([exe], cwd=os.path.dirname(exe),
                            stdout=out_f, stderr=err_f)

    found_title = None
    error_dialog = None
    for _ in range(WAIT_SECONDS):
        if proc.poll() is not None:
            break
        titles = all_window_titles()
        # 只认本程序真实主窗口标题（APP_NAME - Windows 定时任务工具）。
        # 注意：Tk 主窗口在 __init__ 约 1~3s 后才 set_title，此前默认标题为 "tk"；
        # 若在此窗口期用 startswith("WinTask") 兜底，会误命中资源管理器里
        # 以源码目录命名的窗口（如「WinTask_v1.0.30_分享包」）。故不加兜底，
        # 等待真实标题出现即判通过；35s 内必出现。
        hit = [t for t in titles if "Windows 定时任务工具" in t]
        if hit:
            found_title = hit[0]
            break
        bad = [t for t in titles
               if "Error" in t or "Python" in t or "interpreter" in t]
        if bad:
            error_dialog = bad[0]
            break
        time.sleep(1)

    out_f.close()
    err_f.close()
    std_out = open(os.path.join(work, "_stdout.txt"), "rb").read().decode("utf-8", "replace")
    std_err = open(os.path.join(work, "_stderr.txt"), "rb").read().decode("utf-8", "replace")

    alive = proc.poll() is None
    log("进程存活:", alive, "| 退出码:", proc.poll())
    log("窗口标题:", found_title or "（未探测到）")
    log("错误弹窗:", error_dialog or "无")

    bad_hit = [m for m in BAD_MARKERS if m in std_out or m in std_err]
    if bad_hit:
        log("FATAL: 输出含启动失败标志:", bad_hit)

    # 收尾：结束进程
    subprocess.run(["taskkill", "/F", "/IM", "WinTask.exe"],
                   capture_output=True)
    if temp_created and not keep:
        shutil.rmtree(work, ignore_errors=True)
    elif temp_created:
        log("保留临时目录:", work)
    else:
        log("原地验收：未删除被验收目录")

    if found_title and not bad_hit:
        log("PASS ✅ 解压副本可正常启动")
        return 0
    log("FAIL ❌ 解压副本未能正常启动")
    if std_err.strip():
        log("--- stderr ---")
        log(std_err.strip()[:2000])
    return 1


if __name__ == "__main__":
    sys.exit(main())
