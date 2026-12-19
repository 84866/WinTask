"""UI 诊断：从用户截图里量出「遮罩是否生效 / 留白 / 行距」等客观数据。

只用 Pillow（无 numpy 依赖），输出可直接写进设计稿诊断卡片。
"""
from PIL import Image
import glob
import os


def probe(path):
    im = Image.open(path).convert("RGB")
    W, H = im.size
    print("=" * 72)
    print(os.path.basename(path), "size =", im.size)

    pts = {
        "侧栏 logo(80,90)": (80, 90),
        "侧栏空底(100,420)": (100, 420),
        "主窗右上(1010,300)": (1010, 300),
        "主窗右下按钮底(870,631)": (870, 631),
        "主窗底部条底(770,631)": (770, 631),
        "弹窗内白底(600,480)": (600, 480),
        "弹窗标题栏(400,127)": (400, 127),
        "顶栏时钟区(690,80)": (690, 80),
        "主窗标题区(240,72)": (240, 72),
    }
    for k, (x, y) in pts.items():
        if 0 <= x < W and 0 <= y < H:
            print("   %-26s -> %s" % (k, im.getpixel((x, y))))

    # 逐行扫描主窗底部条（y=640 行）判断是否被压暗
    row = 631
    samples = [im.getpixel((x, row)) for x in range(600, 1060, 40)]
    print("   y=%d 行采样(600..1050):" % row, samples)

    # 弹窗内容区垂直留白：统计弹窗内部“非白”像素的纵向分布
    # 弹窗大致 x 228..872, y 118..565
    bx1, by1, bx2, by2 = 232, 200, 868, 560
    rows_with_ink = []
    for y in range(by1, by2):
        cnt = 0
        for x in range(bx1, bx2, 3):
            p = im.getpixel((x, y))
            if abs(p[0] - 255) > 18 or abs(p[1] - 255) > 18 or abs(p[2] - 255) > 18:
                cnt += 1
        rows_with_ink.append((y, cnt))
    last_ink = max([y for y, c in rows_with_ink if c >= 2], default=None)
    print("   弹窗内容区最后一行有内容 y =", last_ink,
          " (内容底到弹窗底 y=565 留白 =", (565 - last_ink) if last_ink else "?", "px)")


paths = sorted(glob.glob(
    r"C:\Users\slon\.workbuddy\clipboard-images\clipboard-2026-09-29T07-36-28-4*.png"))
for p in paths:
    probe(p)
