"""图标几何回归测试（V1.0.45 修订 50）。

背景：V1.0.44 的侧栏图标被反馈「显示异常」，根因是 ``widgets.py`` 的 ``_ICONS`` 里两条
几何写错，肉眼读代码基本看不出来，只有渲染出来才刺眼：

  1. ``file``（日志）的轮廓折线止于 (6,21) 却没回到起点 (6,3)，左边框缺失——
     渲染出来是一张缺了左边的一条「半张纸」（截图里是个开口的 Γ 形）；
  2. ``settings``（设置）画成「外圈 r=8 + 内圈 r=3 + 8 根悬空短线(r=5~8)」，
     短线两头都不粘（各留约 2 单位空隙），14px 下退化成一簇散点（截图里的雪花点）。

这两类问题都能用纯几何断言拦住，故落成测试。本测试用 ``ast`` 直接读 ``_ICONS`` 的字面量，
不 import widgets 模块，因此在没有 Tcl 运行时的环境里也能跑。
"""

import ast
import math
import os
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SRC = os.path.join(HERE, "widgets.py")

CENTER = (12.0, 12.0)
CLOSED_TOL = 0.15        # 折线首尾重合的判定阈值


def endpoints(prim):
    """line 原语 -> ((x1, y1), (x2, y2), 线宽)；line = (类型, x1, y1, x2, y2, 线宽)"""
    return (prim[1], prim[2]), (prim[3], prim[4]), prim[5]


def connected(inner_radius, line_w, circle_r, circle_w):
    """射线内端 + 线宽 是否真的探到圆上（圆的外描边边缘）。"""
    ray_reach = inner_radius - line_w / 2.0
    circle_edge = circle_r + circle_w / 2.0
    return ray_reach <= circle_edge + 0.05, ray_reach, circle_edge

# 形状本身就该「开口」的图标：折线是 V 形 / 折角 / 弧线，故意不闭合。
# 新图标若不在本集合内，其 poly 轮廓必须首尾闭合。
EXPECTED_OPEN_POLY = {
    "user", "chevron_down", "chevron_right", "chevron_left", "power",
    "restart", "mail", "check", "warning", "refresh",
}


def load_icons():
    """从 widgets.py 里静态解析出 _ICONS（避免导入 tkinter 相关模块）。"""
    tree = ast.parse(open(_SRC, encoding="utf-8").read(), filename=_SRC)
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "_ICONS":
                return ast.literal_eval(node.value)
    raise AssertionError("widgets.py 里找不到 _ICONS")


ICONS = load_icons()


def poly_points(prim):
    """poly 原语 -> [(x, y), ...]"""
    pts = prim[1:-1]
    return [(pts[i], pts[i + 1]) for i in range(0, len(pts), 2)]


class IconGeometryTest(unittest.TestCase):

    def test_icons_loaded(self):
        self.assertGreaterEqual(len(ICONS), 25, "_ICONS 图标数量异常")

    def test_no_unintentionally_open_polygon(self):
        """除 EXPECTED_OPEN_POLY 外，所有 poly 轮廓都必须首尾闭合。"""
        offenders = []
        for name, spec in ICONS.items():
            if name in EXPECTED_OPEN_POLY:
                continue
            for prim in spec:
                if prim[0] != "poly":
                    continue
                pts = poly_points(prim)
                gap = math.dist(pts[0], pts[-1])
                if gap >= CLOSED_TOL:
                    offenders.append(f"{name}: 起点{pts[0]} 终点{pts[-1]} 缺口{gap:.2f}")
        self.assertEqual(offenders, [], "以下图标轮廓未闭合（缺一段描边）：\n" + "\n".join(offenders))

    def test_file_outline_closed(self):
        """日志图标：文档轮廓必须闭合（补回收尾点 6,3）。"""
        spec = ICONS["file"]
        outlines = [p for p in spec if p[0] == "poly"]
        self.assertEqual(len(outlines), 1)
        pts = poly_points(outlines[0])
        self.assertLess(math.dist(pts[0], pts[-1]), CLOSED_TOL, "文档轮廓未闭合，左边框会缺一段")
        # 左边框的两端点必须都在 x=6 上（缺口就在这条边）
        xs = [p[0] for p in pts]
        self.assertIn(6, xs)

    def test_settings_single_ring_with_attached_rays(self):
        """设置图标：只能有一圈，8 根放射线必须探到圈上（否则渲染成一簇散点）。"""
        spec = ICONS["settings"]
        circles = [p for p in spec if p[0] == "circle"]
        self.assertEqual(len(circles), 1,
                         "设置图标必须只有一圈：外圈 + 内圈 + 悬空短线会渲染成一簇散点")
        *_, circle_r, circle_w = circles[0]   # circle = (类型, cx, cy, r, 线宽)
        lines = [p for p in spec if p[0] == "line"]
        self.assertEqual(len(lines), 8, "设置图标应有 8 根放射线")
        for prim in lines:
            a, b, w = endpoints(prim)
            inner = min(math.dist(a, CENTER), math.dist(b, CENTER))
            ok, reach, edge = connected(inner, w, circle_r, circle_w)
            self.assertTrue(
                ok,
                f"射线 {a}->{b} 内端探到 r={reach:.2f}，圆外缘 r={edge:.2f}，"
                f"中间有缝 → 渲染后会悬空成一撮散点",
            )

    def test_sun_rays_attach_to_circle(self):
        """太阳图标（浅色主题开关）：同样是放射线，内端不能被线宽之外的缝甩开。"""
        spec = ICONS["sun"]
        circles = [p for p in spec if p[0] == "circle"]
        self.assertEqual(len(circles), 1)
        *_, circle_r, circle_w = circles[0]   # circle = (类型, cx, cy, r, 线宽)
        for prim in spec:
            if prim[0] != "line":
                continue
            a, b, w = endpoints(prim)
            inner = min(math.dist(a, CENTER), math.dist(b, CENTER))
            ok, reach, edge = connected(inner, w, circle_r, circle_w)
            self.assertTrue(ok, f"太阳射线 {a}->{b} 内端探到 r={reach:.2f}，圆外缘 r={edge:.2f}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
