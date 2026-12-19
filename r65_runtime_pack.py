# -*- coding: utf-8 -*-
"""修订 62b / 纯运行包出包（P1 拆分两种分发形态）—— V1.0.57。

背景与定位：
    WinTask 现有两种分发包，形态分离、互不覆盖：
      1. 源码分享包（对内/开发者）：WinTask_v1.0.57.zip —— 由 r64_release.py 产出，
         含程序本体 + 源码 + 测试 + 脚本 + 设计稿 + 文档，供二次开发。
      2. 纯运行包（对外/运维）：本脚本产出 WinTask_v1.0.57_运行包.zip ——
         只含 WinTask/（onedir 程序本体）+ 校验.txt，供直接双击运行。

关键设计：
    - **白名单收集**：只收 relpath 为 "校验.txt" 或以 "WinTask/" 开头的条目，
      从源头杜绝 tests/scripts/design/根目录开发文件混入。
      ⚠️ 绝不用裸扩展名黑名单——修订 32 血训：把 .zip 放进排除集合会误删
      onedir 引导文件 _internal/base_library.zip 导致 EXE 无法启动。
    - 不 build、不启动 EXE、不 taskkill：纯粹从现有 dist 产物 + 校验.txt 重打包。
    - 硬断言复用 r64：三处 MD5 一致、base_library.zip/python313.dll 在包内、
      条目数与磁盘对齐、WinTask/ 内无 numpy/scipy/OpenBLAS 残留。
    - 旧运行包移入 _stash_r65/（可恢复），不永久删除。

用法：
    python r65_runtime_pack.py          # 产出 WinTask_v1.0.57_运行包.zip
"""
import datetime
import hashlib
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
PKG_DIR = os.path.join(HERE, "WinTask")
PKG_EXE = os.path.join(PKG_DIR, "WinTask.exe")
CHECKSUM = os.path.join(HERE, "校验.txt")
ZIP_PATH = os.path.join(PARENT, "WinTask_v1.0.57_运行包.zip")
STASH = os.path.join(HERE, "_stash_r65")

APP_VERSION_EXPECT = "V1.0.57"
REQUIRED_INTERNAL = ["base_library.zip", "python313.dll"]
BANNED_DEPS = ("numpy", "scipy", "openblas", "pandas", "matplotlib")


def log(*a):
    print("[r65]", *a, flush=True)


def digest(path, algo="md5"):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def in_whitelist(relp):
    """纯运行包白名单：只收程序本体 WinTask/ 与校验.txt。"""
    r = relp.replace("\\", "/")
    return r == "校验.txt" or r.startswith("WinTask/")


def main():
    # ---- 前置：产物齐全 ----
    if not os.path.isfile(PKG_EXE):
        log("FATAL: 缺少 WinTask/WinTask.exe，请先跑 r64_release.py build + pack")
        sys.exit(1)
    if not os.path.isfile(CHECKSUM):
        log("FATAL: 缺少 校验.txt")
        sys.exit(1)
    txt = open(CHECKSUM, encoding="utf-8").read().splitlines()
    if len(txt) < 3:
        log("FATAL: 校验.txt 格式异常")
        sys.exit(1)
    txt_md5 = txt[2].strip()
    fs_md5 = digest(PKG_EXE, "md5")
    if txt_md5 != fs_md5:
        log("FATAL: 校验.txt 与磁盘 EXE 的 MD5 不一致（源码分享包可能已更新但未重跑 pack）")
        log("  校验.txt:", txt_md5, "| 磁盘:", fs_md5)
        sys.exit(1)
    log("前置校验 OK：EXE MD5 =", fs_md5)

    # ---- 旧运行包移入 stash（可恢复）----
    os.makedirs(STASH, exist_ok=True)
    if os.path.isfile(ZIP_PATH):
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = os.path.join(STASH, "旧运行包_%s.zip" % ts)
        os.replace(ZIP_PATH, dst)
        log("旧运行包已移入 stash:", dst)

    # ---- 白名单收集打包 ----
    log("打包纯运行包 ->", ZIP_PATH)
    written = []
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as z:
        # 校验.txt 固定收
        z.write(CHECKSUM, "校验.txt")
        written.append("校验.txt")
        # WinTask/ 子树全收
        for dp, dns, fns in os.walk(PKG_DIR):
            for fn in fns:
                full = os.path.join(dp, fn)
                relp = os.path.relpath(full, HERE).replace("\\", "/")
                if not in_whitelist(relp):
                    continue
                z.write(full, relp)
                written.append(relp)

    size_mb = os.path.getsize(ZIP_PATH) / 1048576
    log("ZIP 完成: %.2f MiB，%d 个文件" % (size_mb, len(written)))

    # ---- 硬断言 ----
    zf = zipfile.ZipFile(ZIP_PATH)
    bad = zf.testzip()
    if bad is not None:
        log("FATAL: ZIP 损坏于", bad)
        sys.exit(1)
    names = zf.namelist()

    # 断言 1：只有白名单内容（根条目只能是 校验.txt 或 WinTask/...）
    illegal = [n for n in names if not in_whitelist(n)]
    if illegal:
        log("FATAL: 运行包混入非白名单文件:", illegal[:10])
        sys.exit(1)

    # 断言 2：关键项齐全（含 onedir 引导文件）
    need = ["WinTask/WinTask.exe", "校验.txt"]
    need += ["WinTask/_internal/" + f for f in REQUIRED_INTERNAL]
    miss = [n for n in need if n not in names]
    if miss:
        log("FATAL: 运行包缺关键项:", miss)
        sys.exit(1)

    # 断言 3：无 numpy/scipy/OpenBLAS 残留（只扫程序本体）
    dirty = [n for n in names
             if n.startswith("WinTask/") and any(b in n.lower() for b in BANNED_DEPS)]
    if dirty:
        log("FATAL: 程序本体混入科学计算依赖:", dirty[:5])
        sys.exit(1)

    # 断言 4：条目数与磁盘对齐
    disk_cnt = 0
    for dp, dns, fns in os.walk(PKG_DIR):
        for fn in fns:
            disk_cnt += 1
    zip_cnt = len([n for n in names if n.startswith("WinTask/")])
    if zip_cnt != disk_cnt:
        log("FATAL: WinTask/ 条目数不符 ZIP=%d 磁盘=%d" % (zip_cnt, disk_cnt))
        sys.exit(1)
    log("WinTask/ 条目: ZIP=%d 磁盘=%d ✅" % (zip_cnt, disk_cnt))

    # 断言 5：三处 MD5 一致（校验.txt / 磁盘 / ZIP 内）
    with zf.open("WinTask/WinTask.exe") as f:
        h = hashlib.md5()
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
        zip_md5 = h.hexdigest()
    same = (txt_md5 == fs_md5 == zip_md5)
    log("三处 MD5:", txt_md5, fs_md5, zip_md5, "| 一致:", same)
    if not same:
        log("FATAL: 三处 MD5 不一致")
        sys.exit(1)

    log("纯运行包校验全过：白名单干净 / 关键项齐全 / 无 numpy / 条目对齐 / MD5 一致")
    log("DONE ->", ZIP_PATH)
    log("（未 build、未启动 EXE、未 taskkill）")


if __name__ == "__main__":
    main()
