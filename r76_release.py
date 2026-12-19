"""修订69 / 静态出包（build + pack only）—— V1.0.63。

延续用户要求：不启动 EXE / 不 taskkill。launch 入口跳过。

改动（V1.0.63 修订69，正确性三补丁，来自 V1.0.62 体检 Top3）：
    1) 日报「过点即发」+ 去重落 settings["daily_report"]["last_sent_date"]：
       原 strftime("%H:%M")==send_time 卡死那一分钟、主线程被占就永久漏发；
       去重内存变量重启清零会重发。对话框 _apply 保留 last_sent_date。
    2) _save_history 持 _log_lock 浅拷贝快照后再原子写，防并发遍历吞记录。
    3) 新增 threading.excepthook，后台线程未捕获异常写 errors.log
       （onedir --windowed 无控制台，之前完全静默）。

用法：python r76_release.py build / pack / all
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

STASH = os.path.join(HERE, "_stash_r76")
ONEDIR_DIR = os.path.join(HERE, "dist", "WinTask")
ONEDIR_EXE = os.path.join(ONEDIR_DIR, "WinTask.exe")
INTERNAL = os.path.join(ONEDIR_DIR, "_internal")
PKG_DIR = os.path.join(HERE, "WinTask")
PKG_EXE = os.path.join(PKG_DIR, "WinTask.exe")
ZIP_PATH = os.path.join(PARENT, "WinTask_v1.0.63_源码分享包.zip")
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
    "_stash_r56",
    "_stash_r57",
    "_stash_r58",
    "_stash_r59",
    "_stash_r60",
    "_stash_r61",
    "_stash_r62",
    "_stash_r63",
    "_stash_r64",
    "_stash_r66",
    "_stash_r67",
    "_stash_r68",
    "_stash_r70",
    "_stash_r72",
    "_stash_r74",
    "_stash_r76",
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
    "r56_release.py", "r57_release.py", "r58_release.py", "r59_release.py", "r60_release.py", "r61_release.py", "r62_release.py", "r63_release.py", "r64_release.py", "r66_release.py", "r68_release.py", "r70_release.py", "r72_release.py", "r74_release.py", "r76_release.py",
    "_dll_dep_audit.py", "_pkg_dep_scan.py",
}

# 修订 32 硬断言：onedir 启动引导的必需文件（缺任一 → EXE 无法启动）
REQUIRED_INTERNAL = ["base_library.zip", "python313.dll"]
APP_VERSION_EXPECT = "V1.0.63"


def log(*a):
    print("[r76]", *a, flush=True)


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
    # 本脚本已先 shutil.move 旧 build/dist 到 _stash_r76，无需 PyInstaller 自行清理。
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

    title = "Windows 定时任务工具"  # 修订 56：标题带版本，用子串口径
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

    # ---- 硬断言 1b（修订 62）：包内不得有 numpy/scipy/OpenBLAS 残留 ----
    # 程序源码无一处 import numpy；若这些出现，说明 spec 的 excludes 被绕过
    # （构建环境装了科学计算栈，PyInstaller hook 又把它收进来），白塞 26MB。
    banned = ("numpy", "scipy", "openblas", "pandas", "matplotlib")
    # 只扫程序本体 WinTask/ 子树——根目录的 tests/test_no_numpy_rev62.py
    # 文件名含 numpy 是回归测试本身，不是依赖残留，不能误伤。
    dirty = [n for n in names
             if n.startswith("WinTask/") and any(b in n.lower() for b in banned)]
    if dirty:
        log("FATAL: 程序本体混入无用的科学计算依赖（%d 处）:" % len(dirty), dirty[:5])
        sys.exit(1)
    log("WinTask/ 内无 numpy/scipy 残留 ✅（修订 62 硬断言）")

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
    if mode == "launch":
        log("跳过 launch：按用户要求不启动任何 EXE / 不 taskkill。")
        sys.exit(0)
    if mode in ("build", "all"):
        stage_build()
    if mode in ("pack", "all"):
        stage_pack()
    log("静态出包完成；未启动 EXE（真机验收需用户另行指定隔离环境）。")
