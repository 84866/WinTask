#!/usr/bin/env python3
"""构建冒烟校验（P0-1：CI 加固）。

在 CI 用 PyInstaller 打包出 EXE 后运行，作为「出包冒烟」闸门：
  1. EXE 必须存在；
  2. 体积必须 >= 阈值（默认 15 MiB），用来拦住「残缺 onefile」回归
     —— 历史曾出现过 12.17MB 的残次构建（缺 datas/依赖），
        正常体积应约 19.9MB，显著偏小即构建不完整；
  3. 必须是合法 PE（Windows 可执行）：MZ 头 + PE 签名。

不启动 GUI（headless 环境无需显示器），因此不会在 CI 上挂起。
"""
import os
import sys

# 健康 onefile 构建约 19.9MB；残缺构建曾低至 12.17MB。给 15MiB 余量拦住异常。
MIN_SIZE = 15 * 1024 * 1024


def _is_valid_pe(path: str) -> bool:
    with open(path, "rb") as f:
        dos = f.read(2)
        if dos != b"MZ":
            return False
        f.seek(0x3C)
        pe_off = int.from_bytes(f.read(4), "little")
        if pe_off == 0:
            return False
        f.seek(pe_off)
        return f.read(4) == b"PE\x00\x00"


def main(argv) -> int:
    exe = argv[1] if len(argv) > 1 else os.path.join("dist", "WinTask.exe")
    exe = os.path.abspath(exe)

    if not os.path.isfile(exe):
        print(f"[构建冒烟] 失败：找不到 EXE -> {exe}")
        return 1

    size = os.path.getsize(exe)
    if size < MIN_SIZE:
        print(f"[构建冒烟] 失败：体积异常偏小 {size/1024/1024:.2f} MiB "
              f"(阈值 {MIN_SIZE/1024/1024:.0f} MiB)，疑似残缺构建")
        return 1

    if not _is_valid_pe(exe):
        print(f"[构建冒烟] 失败：不是合法 PE（Windows 可执行）-> {exe}")
        return 1

    print(f"[构建冒烟] 通过：{exe}  ({size/1024/1024:.2f} MiB, 合法 PE)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
