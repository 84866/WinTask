# -*- coding: utf-8 -*-
"""修订 66（V1.0.60）回归：沙漏时钟新图标资产 + 全落点引用。

只做文件/源码级校验，不启动 EXE、不建 Tk、不 taskkill。
"""
import os
import struct

import task_scheduler as ts

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICO = os.path.join(ROOT, "WinTask.ico")
LOGO = os.path.join(ROOT, "logo.png")
EXPECTED_SIZES = {16, 20, 24, 32, 40, 48, 64, 128, 256}


def test_version_bumped():
    assert ts.APP_VERSION.startswith("V1.0.")
    assert ts.APP_VERSION_DISPLAY == ts.APP_VERSION.replace("V", "v")


def test_ico_exists_and_multiframe():
    assert os.path.isfile(ICO), "缺少 WinTask.ico"
    with open(ICO, "rb") as f:
        head = f.read(6)
    _res, typ, count = struct.unpack("<HHH", head)
    assert typ == 1, "不是 ICO 类型"
    assert count >= 9, f"ICO 帧数不足: {count}"
    data = open(ICO, "rb").read()
    sizes = set()
    for i in range(count):
        off = 6 + 16 * i
        w = data[off] or 256  # 256 在 ICO 里写 0
        sizes.add(w)
    assert EXPECTED_SIZES <= sizes, f"缺尺寸: {EXPECTED_SIZES - sizes}"


def test_logo_is_256_rgba_transparent():
    from PIL import Image
    assert os.path.isfile(LOGO), "缺少 logo.png"
    im = Image.open(LOGO)
    assert im.size == (256, 256), f"logo 尺寸错: {im.size}"
    assert im.mode == "RGBA", f"logo 非透明: {im.mode}"
    a = im.getchannel("A")
    assert a.getextrema()[0] == 0, "logo 四角应透明（AI 白底须抠掉）"


def test_spec_references_icons():
    spec = os.path.join(ROOT, "WinTask.spec")
    src = open(spec, encoding="utf-8").read()
    assert "icon=_ICO" in src, "spec 未设 EXE 图标"
    assert "_ICO = os.path.join" in src
    assert "_LOGO = os.path.join" in src
    assert "_AVATAR" in src
    assert "datas=[(_AVATAR, '.'), (_ICO, '.'), (_LOGO, '.')]" in src


def test_code_icon_landings():
    """窗口图标 / 侧栏 logo / 托盘图标三处引用都还在。"""
    src = open(os.path.join(ROOT, "task_scheduler.py"), encoding="utf-8").read()
    assert "_set_window_icon(self.root)" in src, "主窗未设图标"
    assert '_resource_path("WinTask.ico")' in src
    assert '_resource_path("logo.png")' in src, "侧栏 logo 引用丢失"
    assert "_create_tray_image" in src, "托盘图标生成逻辑丢失"


def test_tray_uses_ico_not_hardcoded_color():
    """托盘优先读 WinTask.ico（新图标才会进托盘）。"""
    import inspect
    src = inspect.getsource(ts.SchedulerApp._create_tray_image)
    assert '_resource_path("WinTask.ico")' in src
