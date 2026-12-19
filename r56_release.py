#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修订54 / 正式发布（build + launch + pack）—— V1.0.49。

背景（在 V1.0.48 基础上，升版至 V1.0.49）：
    修复「节假日设置信息不随配置文件导出 / 导入」——纯数据链路修复，无调度语义改动：
      - 报障：节假日设置对话框里编辑的日历，导出配置后文件里没有；从别处导入配置
        后节假日也不恢复；
      - 根因（两侧同一个病）：导出端 _build_export_payload 硬编码 4 项白名单
        （log_retention_days / theme / host_id / host_note）、导入端 _import_config
        硬编码 2 项白名单（log_retention_days / theme），节假日日历
        settings["holidays"]、调休工作日、回溯补跑天数、分组全被漏在名单外，
        且属**静默丢弃**（导入日志照写「含设置=True」，现场看不出来）；
      - 修复：新增模块级 settings_for_export()，导出与导入**共用同一套「排除法」口径**
        ——除本机属性（MACHINE_LOCAL_SETTING_KEYS）、邮件配置（按 scope / 密码策略
        单独处理）、"_" 前缀内部键外，所有设置一律随配置走；以后新增设置项自动随
        配置走，不会重演「加了设置、忘了加白名单」；
      - 导入端新增 _apply_imported_settings()：写入后即时生效（节假日日历注入调度内核、
        分组视图模式同步、回溯补跑天数同步给调度线程），无需重启；
      - 导出 / 导入对话框的「应用设置」说明文案同步写实（含节假日日历、回溯补跑天数、
        分组）；本机属性 / 邮件配置的既有隔离策略完全不变，旧文件向后兼容。

本脚本职责（复用 r54 保险）：
    1. build  —— 将旧 build/ + dist/WinTask 移入 _stash_r56，再用 PyInstaller 6.21.0
                + Python 3.13.12 重建 onedir（不带 --clean，规避 safe-delete 钩子）；
    2. launch —— 真机启动 dist/WinTask/WinTask.exe，探测窗口标题
                「WinTask - Windows 定时任务工具」，读取 logs 确认 version=V1.0.49，退出；
    3. pack   —— 复用当前 dist/WinTask，重打包官方命名 ZIP：<父目录>/WinTask_v1.0.49.zip；
                硬断言（base_library.zip / python313.dll 必在 + 条目数与磁盘等价
                + 三处 MD5 一致 + testzip OK）。

用法：
    python r56_release.py build
    python r56_release.py launch
    python r56_release.py pack
    python r56_release.py all
"""
import datetime
import hashlib
import os
import shutil
import subprocess
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
PY = sys.executable

STASH = os.path.join(HERE, "_stash_r56")
ONEDIR_DIR = os.path.join(HERE, "dist", "WinTask")
ONEDIR_EXE = os.path.join(ONEDIR_DIR, "WinTask.exe")
INTERNAL = os.path.join(ONEDIR_DIR, "_internal")
PKG_DIR = os.path.join(HERE, "WinTask")
PKG_EXE = os.path.join(PKG_DIR, "WinTask.exe")
ZIP_PATH = os.path.join(PARENT, "WinTask_v1.0.49.zip")
CHECKSUM = os.path.join(HERE, "校验.txt")
SPEC = os.path.join(HERE, "WinTask.spec")

SRC = ["task_scheduler.py", "widgets.py", "theme.py",
       "scheduler_core.py", "notifier.py", "executor.py"]

EXCLUDE_DIRS = {
    "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache",
    "build", "dist", "config", "logs", "导出", ".git", ".github",
    "_stash_r16", "_stash_r17", "_stash_r18", "_stash_r19",
    "_stash_r24", "_stash_r25", "_stash_r26", "_stash_r27", "_stash_r28",
    "_stash_r29", "_stash_r30", "_stash_r31", "_stash_r32", "_stash_r33",
    "_stash_r34", "_stash_r35", "_stash_r36", "_stash_r37", "_stash_r38",
    "_stash_r39", "_stash_r40", "_stash_r41", "_stash_r42", "_stash_r43",
    "_stash_r44", "_stash_r45", "_stash_r46", "_stash_r47", "_stash_r48",
    "_stash_r49", "_stash_r50", "_stash_r51", "_stash_r52", "_stash_r53",
    "_stash_r54",
    "_stash_r55",
    "_stash_v1038",
}
# 修订 32 起：不可再放 .zip！见 r32_release.py 模块 docstring。
EXCLUDE_FILES = {".pyc", ".pyo"}
EXCLUDE_NAMES = {
    "nul", "con", "prn", "aux",
    "com1", "com2", "com3", "com4", "com5", "com6", "com7", "com8", "com9",
    "lpt1", "lpt2", "lpt3", "lpt4", "lpt5", "lpt6", "lpt7", "lpt8", "lpt9",
    "1.cmd",
    "r16_minimal_build_pack.py", "r17_release.py", "r19_release.py",
    "r24_release.py", "r25_release.py", "r26_release.py", "r27_release.py",
    "r28_release.py", "r29_release.py", "r30_release.py", "r31_release.py",
    "r32_release.py", "r33_release.py", "r34_release.py", "r35_release.py",
    "r36_release.py", "r37_release.py", "r38_release.py", "r39_release.py",
    "r40_release.py", "r41_release.py", "r42_release.py", "r43_release.py",
    "r44_release.py", "r45_release.py", "r46_release.py", "r47_release.py",
    "r48_release.py", "r49_release.py", "r50_release.py", "r51_release.py",
    "r52_release.py", "r53_release.py", "r54_release.py", "r55_release.py",
    "r56_release.py",
    "_dll_dep_audit.py", "_pkg_dep_scan.py",
}

# 修订 32 硬断言：onedir 启动引导的必需文件（缺任一 → EXE 无法启动）
REQUIRED_INTERNAL = ["base_library.zip", "python313.dll"]
APP_VERSION_EXPECT = "V1.0.49"


def log(*a):
    print("[r56]", *a, flush=True)


def is_pe(p):
    with open(p, "rb") as f:
        if f.read(2) != b"MZ":
            return False
        f.seek(0x3C)
        off = int.from_bytes(f.read(4), "little")
        if off == 0:
            return False
        f.seek(off)
        return f.read(4) == b"PE\x00\x00"


def dir_size(d):
    return sum(os.path.getsize(os.path.join(dp, fn))
               for dp, _, fns in os.walk(d) for fn in fns)


def digest(path, algo="md5"):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def should_skip(relp, fn):
    """修订 32 的排除判定——按「相对路径 + 文件名」，而非裸扩展名一刀切。"""
    if fn.startswith(("_ws_", "_crop_", "_shot_", "_probe_")):
        return True
    ext = os.path.splitext(fn)[1].lower()
    if ext in EXCLUDE_FILES:
        return True
    if ext == ".zip":
        parts = relp.replace("\\", "/").split("/")
        if len(parts) == 1:
            return True
    return False


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------
def stage_build():
    os.makedirs(STASH, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    for name in ("build", "dist"):
        p = os.path.join(HERE, name)
        if os.path.isdir(p):
            dst = os.path.join(STASH, "%s_%s" % (name, ts))
            shutil.move(p, dst)
            log("旧 %s 已移入 stash: %s" % (name, dst))
    log("PyInstaller 构建 onedir ...")
    # 注意：不带 --clean。--clean 会触发沙箱 safe-delete 钩子（SAFE_DELETE_FAIL_CLOSED），
    # 本脚本已先 shutil.move 旧 build/dist 到 _stash_r56，无需 PyInstaller 自行清理。
    rc = subprocess.call([PY, "-m", "PyInstaller", SPEC, "--noconfirm"])
    if rc != 0:
        log("FATAL: PyInstaller 退出码", rc)
        sys.exit(rc)
    if not (os.path.isfile(ONEDIR_EXE) and is_pe(ONEDIR_EXE)):
        log("FATAL: 构建产物缺失或非 PE", ONEDIR_EXE)
        sys.exit(1)
    log("构建完成: %.2f MiB" % (os.path.getsize(ONEDIR_EXE) / 1048576))
    log("DONE build")


# ---------------------------------------------------------------------------
# launch（真机启动核验）
# ---------------------------------------------------------------------------
def _detect_title():
    """用 PowerShell 读取 WinTask 进程的 MainWindowTitle（绕过 ctypes 在本会话的假阴性）。"""
    import tempfile
    tmp = os.path.join(tempfile.gettempdir(), "ws_title_probe_%d.txt" % os.getpid())
    ps = (
        "Get-Process WinTask -ErrorAction SilentlyContinue | "
        "Where-Object { $_.MainWindowTitle } | "
        "ForEach-Object { $_.MainWindowTitle } | "
        "Out-File -FilePath '%s' -Encoding utf8" % tmp.replace("\\", "/")
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       check=False, capture_output=True)
    except Exception:
        return ""
    try:
        if os.path.isfile(tmp):
            with open(tmp, encoding="utf-8-sig") as f:
                return f.read()
    except Exception:
        return ""
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return ""


def stage_launch():
    if not os.path.isfile(ONEDIR_EXE):
        log("FATAL: 未找到构建产物", ONEDIR_EXE)
        sys.exit(1)
    # 先杀遗留实例，避免全局单实例互斥体占用导致新实例 sys.exit(0)
    os.system("taskkill /F /IM WinTask.exe >nul 2>&1")
    time.sleep(1.5)

    proc = subprocess.Popen([ONEDIR_EXE], cwd=os.path.dirname(ONEDIR_EXE))
    log("launched pid", proc.pid)

    title = "WinTask - Windows 定时任务工具"
    ok_title = False
    for _ in range(40):  # 最多 20s
        rc = proc.poll()
        if rc is not None:
            log("FATAL: 进程已退出 code=%s（可能被单实例互斥拦截）" % rc)
            os.system("taskkill /F /IM WinTask.exe >nul 2>&1")
            sys.exit(1)
        txt = _detect_title()
        if title in txt:
            ok_title = True
            log("探测到窗口标题:", txt.strip().splitlines())
            break
        time.sleep(0.5)

    ver_ok = False
    logdir = os.path.join(ONEDIR_DIR, "logs")
    if os.path.isdir(logdir):
        logs = sorted(os.listdir(logdir))
        if logs:
            latest = os.path.join(logdir, logs[-1])
            with open(latest, encoding="utf-8", errors="ignore") as f:
                txt = f.read()
            ver_ok = ("version=%s" % APP_VERSION_EXPECT in txt) or (APP_VERSION_EXPECT in txt)
            log("最新日志:", logs[-1], "| version=%s:" % APP_VERSION_EXPECT, ver_ok)
    else:
        log("WARN: 无 logs 目录")

    # 关闭被测实例
    os.system("taskkill /F /IM WinTask.exe >nul 2>&1")
    time.sleep(1)

    if ok_title and ver_ok:
        log("LAUNCH VERIFY PASS ✅")
    else:
        log("LAUNCH VERIFY FAIL ❌ (title=%s ver=%s)" % (ok_title, ver_ok))
        sys.exit(1)


# ---------------------------------------------------------------------------
# pack
# ---------------------------------------------------------------------------
def stage_pack():
    os.makedirs(STASH, exist_ok=True)
    if os.path.isdir(PKG_DIR):
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.move(PKG_DIR, os.path.join(STASH, f"prev_WinTask_{ts}"))
    shutil.copytree(ONEDIR_DIR, PKG_DIR)
    log("copied onedir ->", PKG_DIR)

    sz = os.path.getsize(PKG_EXE)
    m, s = digest(PKG_EXE, "md5"), digest(PKG_EXE, "sha256")
    rel = os.path.relpath(PKG_EXE, HERE).replace("\\", "/")
    with open(CHECKSUM, "w", encoding="utf-8") as f:
        f.write(rel + "\n" + str(sz) + "\n" + m + "\n" + s + "\n")
    log("校验.txt:", rel, sz, m)

    os.makedirs(STASH, exist_ok=True)
    if os.path.isfile(ZIP_PATH):
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = os.path.join(STASH, "旧包_%s.zip" % ts)
        shutil.move(ZIP_PATH, dst)
        log("旧正式包已移入 stash:", dst)
    log("打包正式版 ZIP ->", ZIP_PATH)
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as z:
        for dp, dns, fns in os.walk(HERE):
            dns[:] = [d for d in dns if d not in EXCLUDE_DIRS]
            for fn in fns:
                if fn.lower() in EXCLUDE_NAMES:
                    continue
                full = os.path.join(dp, fn)
                try:
                    relp = os.path.relpath(full, HERE)
                except ValueError:
                    continue
                if relp.startswith("."):
                    continue
                if relp.split(os.sep)[0] in EXCLUDE_DIRS:
                    continue
                if relp.split(os.sep)[0].startswith("_stash_"):
                    continue
                if should_skip(relp, fn):
                    continue
                if fn.lower().endswith(".bak"):
                    continue
                if os.path.abspath(full) == os.path.abspath(ZIP_PATH):
                    continue
                if STASH in os.path.abspath(full):
                    continue
                z.write(full, relp)
    log("ZIP 完成: %.2f MiB" % (os.path.getsize(ZIP_PATH) / 1048576))

    zf = zipfile.ZipFile(ZIP_PATH)
    bad = zf.testzip()
    if bad is not None:
        log("FATAL: ZIP 损坏于", bad)
        sys.exit(1)
    names = zf.namelist()

    # ---- 硬断言 1：关键项齐全（含 onedir 启动引导文件）----
    need = ["WinTask/WinTask.exe", "WinTask/_internal/",
            "task_scheduler.py", "widgets.py", "WinTask.spec",
            "校验.txt", "发布说明.md", "技术文档.md", "项目索引导读.md",
            "requirements.txt", "requirements.lock.txt", "构建说明.txt",
            "scripts/verify_extract_launch.py"]
    need += ["WinTask/_internal/" + f for f in REQUIRED_INTERNAL]
    miss = [n for n in need if not any(x.startswith(n) for x in names)]
    if miss:
        log("FATAL: ZIP 缺关键项", miss)
        sys.exit(1)

    # ---- 硬断言 2：WinTask/ 子树条目数与磁盘逐一对齐（防静默丢文件）----
    disk_cnt = 0
    for dp, dns, fns in os.walk(PKG_DIR):
        dns[:] = [d for d in dns if d not in EXCLUDE_DIRS]
        for fn in fns:
            if fn.lower() in EXCLUDE_NAMES:
                continue
            relp = os.path.relpath(os.path.join(dp, fn), HERE)
            if should_skip(relp, fn) or fn.lower().endswith(".bak"):
                continue
            disk_cnt += 1
    zip_cnt = len([x for x in names if x.startswith("WinTask/") and not x.endswith("/")])
    log("WinTask/ 条目: ZIP=%d 磁盘(期望)=%d" % (zip_cnt, disk_cnt))
    if zip_cnt != disk_cnt:
        log("FATAL: WinTask/ 条目数不符（有文件被静默排除）")
        sys.exit(1)

    with zf.open("WinTask/WinTask.exe") as f:
        h = hashlib.md5()
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
        zip_md5 = h.hexdigest()
    txt_md5 = open(CHECKSUM, encoding="utf-8").read().splitlines()[2]
    fs_md5 = digest(PKG_EXE, "md5")
    same = (zip_md5 == txt_md5 == fs_md5)
    log("三处 MD5: 校验.txt=%s | 文件=%s | ZIP内=%s" % (txt_md5, fs_md5, zip_md5))
    log("cross md5 ok:", same)
    if not same:
        log("FATAL: 三处 MD5 不一致")
        sys.exit(1)

    log("ZIP testzip OK；条目数=%d；关键项齐全；base_library.zip 在内" % len(names))
    log("DONE ->", ZIP_PATH)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("build", "all"):
        stage_build()
    if mode in ("launch", "all"):
        stage_launch()
    if mode in ("pack", "all"):
        stage_pack()
