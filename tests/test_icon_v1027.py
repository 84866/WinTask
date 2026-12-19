# -*- coding: utf-8 -*-
"""V1.0.27 修订 2：程序图标（WinTask.ico）交付物守卫测试。

覆盖：
- 分享包根目录存在合法多尺寸 .ico，且含 256 与 16 两档（大图标 + 小图标都不得缺）
- `_set_window_icon` 在 ico 存在时会尝试设置；在窗口对象报错时静默不抛出
- `WinTask.spec` 同时以 `icon=` 与 `datas` 两种方式引用该 ico（EXE 嵌入 + 运行时可用）
"""
import os

from PIL import Image

from task_scheduler import BASE_DIR, _resource_path, _set_window_icon

ICO_NAME = "WinTask.ico"


def test_ico_exists_and_has_expected_sizes():
    ico = os.path.join(BASE_DIR, ICO_NAME)
    assert os.path.exists(ico), f"缺少程序图标 {ico}"
    with Image.open(ico) as im:
        sizes = {tuple(s) for s in im.info.get("sizes", [])}
    assert (256, 256) in sizes, f"缺少 256x256 档，实际 {sizes}"
    assert (16, 16) in sizes, f"缺少 16x16 档，实际 {sizes}"
    assert (32, 32) in sizes, f"缺少 32x32 档，实际 {sizes}"


def test_set_window_icon_attempts_and_swallows_errors():
    # 正常窗口：应调用 iconbitmap（ico 存在）
    calls = []

    class _RecWin:
        def iconbitmap(self, *a, **k):
            calls.append((a, k))

    _set_window_icon(_RecWin())
    assert calls, "ico 存在时应当调用 iconbitmap"

    # 异常窗口：iconbitmap 抛错时必须静默（绝不影响启动）
    class _BoomWin:
        def iconbitmap(self, *a, **k):
            raise RuntimeError("boom")

    _set_window_icon(_BoomWin())  # 不应抛出


def test_spec_embeds_icon_as_exe_icon_and_data():
    spec = os.path.join(BASE_DIR, "WinTask.spec")
    text = open(spec, encoding="utf-8").read()
    assert "icon=_ICO" in text or "icon=" in text, "spec 未设置 EXE 图标"
    assert ICO_NAME in text, f"spec 未引用 {ICO_NAME}"
    assert "datas=" in text, "spec 未把 ico 作为数据文件打包"
    assert os.path.exists(_resource_path(ICO_NAME)), "开发态资源路径应能定位到 ico"
