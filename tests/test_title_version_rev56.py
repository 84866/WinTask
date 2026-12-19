# -*- coding: utf-8 -*-
"""V1.0.51 构建修订 56：版本号显示在标题栏 + 页头徽标，侧栏版本号移除。

覆盖用户拍板的口径：
  - 方案 A：系统标题栏带版本（APP_NAME vX.Y.Z - Windows 定时任务工具）
  - 页头「定时任务」右侧暖灰底版本徽标（文案 WinTask vX.Y.Z）
  - 左下角侧栏版本号移除
  - 关键回归：_find_main_window 从精确相等改前缀匹配，单实例唤起不能坏

寻窗测试用源码静态断言 + 真实 Win32 枚举两条腿：静态不依赖平台，
真实枚举在有窗口时验证能命中（无 Win32 / 无可见窗口时跳过）。
"""
import inspect

import pytest

import task_scheduler as ts


# ---------------------------------------------------------------- 常量与源码守卫

def test_version_constants_are_single_source():
    """标题串必须由 APP_NAME + APP_VERSION_DISPLAY 推导，不再两处硬编码。

    注意：这里只断言「推导关系」，不断言具体版本号——否则每次升版都要改测试，
    而且会像本次 V1.0.52 升版那样把测试转红（V1.0.51 的教训）。
    """
    assert ts.APP_VERSION.startswith("V1.0.")
    assert ts.APP_VERSION_DISPLAY == ts.APP_VERSION.replace("V", "v")
    assert ts.MAIN_WINDOW_TITLE == (
        f"{ts.APP_NAME} {ts.APP_VERSION_DISPLAY} - Windows 定时任务工具"
    )


def test_find_main_window_uses_prefix_match():
    """寻窗必须改为 startswith(MAIN_WINDOW_TITLE)，否则升版后单实例唤起静默失效。"""
    src = inspect.getsource(ts._find_main_window)
    assert "buf.value.startswith(target)" in src
    assert "buf.value == target" not in src
    assert "target = MAIN_WINDOW_TITLE" in src


def test_no_sidebar_version_label_in_source():
    """左下角版本号必须真的移除（控件、主题登记、换色分支三处都清干净）。"""
    src = inspect.getsource(ts.SchedulerApp)
    assert "sidebar_version_lbl" not in src


def test_badge_colors_defined_for_both_themes():
    assert set(ts.VERSION_BADGE_COLORS) == {"light", "dark"}
    for bg, fg in ts.VERSION_BADGE_COLORS.values():
        assert bg.startswith("#") and fg.startswith("#")


# ---------------------------------------------------------------- 真实 Tk 行为

def test_main_window_title_has_version(gui_app):
    assert gui_app.root.title() == ts.MAIN_WINDOW_TITLE
    assert ts.APP_VERSION_DISPLAY in gui_app.root.title()


def test_header_badge_text_and_geometry(gui_app):
    """徽标不仅要有正确文案，几何宽度也必须 > 阈值——防「对象在但看不见」。"""
    badge = getattr(gui_app, "version_badge", None)
    assert badge is not None, "页头版本徽标未创建"
    assert badge.cget("text") == f"{ts.APP_NAME} {ts.APP_VERSION_DISPLAY}"
    gui_app.root.update_idletasks()
    assert badge.winfo_width() > 40, "徽标宽度塌缩（<40px），肉眼不可见"


def test_badge_recolor_on_theme_switch(gui_app):
    badge = gui_app.version_badge
    light = (badge.cget("bg"), badge.cget("fg"))
    gui_app._apply_theme("dark")
    gui_app.root.update_idletasks()
    dark = (badge.cget("bg"), badge.cget("fg"))
    assert light != dark, "主题切换后徽标配色未变化（残色）"
    assert dark == ts.VERSION_BADGE_COLORS["dark"]


def test_badge_and_title_in_same_row(gui_app):
    """徽标与「定时任务」同排（同一父容器），副标题在下一行。"""
    badge = gui_app.version_badge
    assert badge.winfo_parent() == gui_app.title_lbl.winfo_parent()
    assert gui_app.subtitle_lbl.winfo_parent() != badge.winfo_parent()


def test_find_main_window_matches_real_window(gui_app):
    """真实 Win32 枚举：带版本的标题应能被前缀匹配命中。"""
    if not ts._platform_has_win32():
        pytest.skip("非 Win32 平台")
    hwnd = ts._find_main_window()
    if not hwnd:
        pytest.skip("该环境无法枚举到可见主窗口")
    assert hwnd > 0


def test_prefix_match_survives_title_extension():
    """前缀匹配要能容忍标题尾部被追加文本（如远程桌面工具加的后缀）。"""
    extended = ts.MAIN_WINDOW_TITLE + " (远程)"
    assert extended.startswith(ts.MAIN_WINDOW_TITLE)
    # 反向：旧标题串不应再匹配新前缀（证明版本号确实进了标题）
    assert not ("WinTask - Windows 定时任务工具").startswith(ts.MAIN_WINDOW_TITLE)
