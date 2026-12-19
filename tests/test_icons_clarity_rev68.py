"""修订 68（V1.0.62）：小尺寸图标清晰度优化 + 三落点修复回归测试。

用户反馈任务栏/标题栏/托盘图标显示差。根因三条：
  1) ICO 小帧是"红瓣时钟"缩小 → 16px 下成模糊红点，沙漏不可辨；
  2) 托盘从 256 帧两次缩放（256→64→系统16），细节全丢；
  3) iconbitmap(default=) 只设 Tk 默认图标、不发 WM_SETICON，且只有主窗设了。

本版修复：
  - 小帧(16~64)改白描边红沙漏 A 方案（去细时钟刻度），大帧(128/256)保留红瓣时钟；
  - 托盘直接取 64 帧（不经 256 中转）；
  - iconbitmap 去掉 default= + Toplevel hook 给所有弹窗设图标。

测试用真实 ico 文件读帧 + AST/源码守卫，不启 EXE、不建托盘窗口。
"""

import ast
import inspect
import os

import pytest

import task_scheduler as ts

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ico_path():
    return os.path.join(ROOT, "WinTask.ico")


@pytest.fixture
def ico_frames():
    from PIL import Image

    img = Image.open(_ico_path())
    return {size: img.ico.getimage((size, size)).convert("RGBA")
            for size, _ in img.ico.sizes()}


def test_ico_has_all_standard_sizes(ico_frames):
    """ICO 含全部 9 档标准尺寸（20/40 给 DPI 缩放用，不能缺）。"""
    for s in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        assert s in ico_frames, f"缺 {s}px 帧"


def test_small_frames_are_white_outline_hourglass(ico_frames):
    """小帧(16/24/32)必须是白描边沙漏：深色底板 + 明显白色像素 + 红色像素。

    旧版小帧是红瓣时钟缩小，白色只有细环，16px 下几乎无白像素。
    """
    for s in (16, 24, 32):
        px = list(ico_frames[s].getdata())
        opaque = [p for p in px if p[3] > 128]
        white = sum(1 for r, g, b, a in opaque if r > 210 and g > 210 and b > 210)
        red = sum(1 for r, g, b, a in opaque if r > 150 and g < 90 and b < 90)
        # 白描边沙漏：白像素占比应显著（≥8%），且红像素也在（≥8%）
        assert white / len(opaque) >= 0.08, (
            f"{s}px 白色像素过少({white}/{len(opaque)})，可能退回糊版时钟帧"
        )
        assert red / len(opaque) >= 0.06, f"{s}px 红色像素过少({red}/{len(opaque)})"


def test_large_frame_keeps_clock_dna(ico_frames):
    """大帧(256)保留用户确认的红瓣时钟（有细刻度，白像素占比低于小帧的描边版）。"""
    px = list(ico_frames[256].getdata())
    opaque = [p for p in px if p[3] > 128]
    white = sum(1 for r, g, b, a in opaque if r > 210 and g > 210 and b > 210)
    # 大帧是完整时钟，白色占比明显低于小帧的粗描边
    assert white / len(opaque) < 0.30


def test_window_icon_no_default_keyword():
    """关键修复：iconbitmap 不能用 default=（不发 WM_SETICON）。"""
    src = inspect.getsource(ts._set_window_icon)
    assert "win.iconbitmap(ico)" in src
    # 用 AST 排除 docstring/注释干扰，精确查 iconbitmap 调用无 default 关键字
    tree = ast.parse(inspect.getsource(ts._set_window_icon))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "iconbitmap":
            found.append([kw.arg for kw in node.keywords])
    assert found and all("default" not in kws for kws in found), (
        f"iconbitmap 不得用 default= 关键字，实际: {found}"
    )


def test_toplevel_icon_hook_exists_and_installed():
    """关键修复：必须给所有弹窗设图标，且在 __init__ 中安装 hook。"""
    assert hasattr(ts, "_install_toplevel_icon_hook")
    hook_src = inspect.getsource(ts._install_toplevel_icon_hook)
    assert "tk.Toplevel.__init__" in hook_src
    assert "iconbitmap" in hook_src
    # __init__ 中调用了 hook
    init_src = inspect.getsource(ts.SchedulerApp.__init__)
    assert "_install_toplevel_icon_hook()" in init_src


def test_hook_is_idempotent():
    """hook 幂等：重复调用不重复 patch（用函数属性 _done 守卫）。"""
    hook_src = inspect.getsource(ts._install_toplevel_icon_hook)
    assert "_done" in hook_src


def test_tray_image_uses_direct_64_frame():
    """关键修复：托盘直接取 64 帧，不经 256→64 两次缩放。"""
    src = inspect.getsource(ts.SchedulerApp._create_tray_image)
    assert "ico.getimage((64, 64))" in src
    # 不允许再出现整体 resize(64,64) 作为主路径（只允许在 except 兜底）
    assert src.count("resize((64, 64)") <= 1


def test_source_parses_clean():
    """源码静态可解析（AST 兜底，防编辑破坏语法）。"""
    with open(os.path.join(ROOT, "task_scheduler.py"), encoding="utf-8") as fh:
        ast.parse(fh.read())
