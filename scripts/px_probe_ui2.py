"""UI 诊断 v2：自动定位弹窗 bbox，再量「遮罩是否生效 / 内容留白」。

关键判据：若 45% 黑色遮罩真的铺上，主窗内所有浅色区域会被压到约 0.55*亮度。
未压暗 ⇒ 遮罩未生效（这正是「前景/背景糊在一起」的量化证据）。
"""
from PIL import Image
import glob
import os

TITLE_BAR = (42, 49, 66)   # 弹窗标题栏底色（截图实测）


def near(p, q, tol=10):
    return all(abs(a - b) <= tol for a, b in zip(p, q))


def find_dialog(im):
    W, H = im.size
    xs, ys = [], []
    for y in range(0, H, 2):
        for x in range(0, W, 2):
            if near(im.getpixel((x, y)), TITLE_BAR):
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def ink_rows(im, x1, y1, x2, y2):
    out = []
    for y in range(y1, y2):
        cnt = 0
        for x in range(x1, x2, 2):
            p = im.getpixel((x, y))
            if not near(p, (255, 255, 255), 16) and not near(p, (248, 250, 252), 12):
                cnt += 1
        out.append((y, cnt))
    return out


def probe(path):
    im = Image.open(path).convert("RGB")
    W, H = im.size
    print("=" * 74)
    print(os.path.basename(path)[-28:], "size =", im.size)
    bb = find_dialog(im)
    if not bb:
        print("  未找到弹窗标题栏")
        return
    x1, y1, x2, y2 = bb
    print("  弹窗标题栏 bbox = (%d,%d)-(%d,%d)  宽=%d" % (x1, y1, x2, y2, x2 - x1))
    # 弹窗底边：从标题栏向下找最后一行“非遮罩色”的连续白区
    print("  遮罩判据（主窗内、弹窗外区域采样，白色应被压到 ~140 才算遮罩生效）:")
    samples = {
        "主窗头部空白(中左)": (x1 - 60, y1 - 90),
        "主窗右上角": (W - 80, 120),
        "主窗底部条": (W - 120, H - 30),
        "侧栏中段": (150, H // 2),
    }
    for k, (x, y) in samples.items():
        if 0 <= x < W and 0 <= y < H:
            print("    %-20s (%4d,%4d) -> %s" % (k, x, y, im.getpixel((x, y))))

    # 弹窗内部：找内容最后一行的位置（判断留白）
    body_y1 = y1 + 130          # 跳过标题栏 + 头部
    body_y2 = y2 - 10
    rows = ink_rows(im, x1 + 20, body_y1, x2 - 20, body_y2)
    inks = [y for y, c in rows if c >= 2]
    if inks:
        print("  弹窗正文区 y=%d..%d，首个内容行 y=%d，末个内容行 y=%d" %
              (body_y1, body_y2, min(inks), max(inks)))
        print("    ⇒ 内容底之下留白 = %d px（占正文区高度 %d%%）" %
              (body_y2 - max(inks), int(100 * (body_y2 - max(inks)) / (body_y2 - body_y1))))


paths = sorted(glob.glob(
    r"C:\Users\slon\.workbuddy\clipboard-images\clipboard-2026-09-29T07-36-28-4*.png"))
for p in paths:
    probe(p)
