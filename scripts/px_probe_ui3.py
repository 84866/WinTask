"""UI 诊断 v3：按行扫描，定位弹窗白色区与外部区域亮度，判定遮罩是否生效。"""
from PIL import Image
import glob
import os

P = r"C:\Users\slon\.workbuddy\clipboard-images\clipboard-2026-09-29T07-36-28-441Z-d855efae.png"
im = Image.open(P).convert("RGB")
W, H = im.size
print("size =", im.size)


def runs_of(row, pred, min_len=80):
    out = []
    s = None
    for x in range(W):
        if pred(im.getpixel((x, row))):
            if s is None:
                s = x
        else:
            if s is not None and x - s >= min_len:
                out.append((s, x))
            s = None
    if s is not None and W - s >= min_len:
        out.append((s, W))
    return out


is_white = lambda p: p == (255, 255, 255)
is_lightish = lambda p: min(p) > 200

print("\n--- 逐行找「纯白长条」(弹窗或卡片) ---")
for y in range(60, H, 40):
    r = runs_of(y, is_white, 80)
    if r:
        print("  y=%4d  白条: %s" % (y, r))

print("\n--- 弹窗垂直范围：统计每行纯白像素总数 ---")
cnts = []
for y in range(0, H, 4):
    c = sum(1 for x in range(0, W, 4) if im.getpixel((x, y)) == (255, 255, 255))
    cnts.append((y, c))
mx = max(c for _, c in cnts)
big = [y for y, c in cnts if c > mx * 0.6]
print("  纯白最多行 y=%d (count=%d)；白区行范围 y=%d..%d" % (
    max(cnts, key=lambda t: t[1])[0], mx, min(big), max(big)))

# 弹窗纵向中点附近，横向采样外部区域亮度
ymid = (min(big) + max(big)) // 2
print("\n--- y=%d 行横向采样（判断主窗是否被压暗） ---" % ymid)
for x in [10, 60, 150, 250, 330, 360, 380, 400, 1560, 1650, 1750, 1850, 1910]:
    print("   x=%4d -> %s" % (x, im.getpixel((x, ymid))))

print("\n--- 弹窗下方（主窗底部区）采样 ---")
ybot = max(big) + 60
print("   y=%d" % ybot)
for x in [230, 300, 400, 900, 1400, 1600, 1750, 1850]:
    print("   x=%4d -> %s" % (x, im.getpixel((x, ybot))))
print("\n  主窗最底行 y=%d" % (H - 20))
for x in [230, 300, 400, 900, 1400, 1600, 1750, 1850]:
    print("   x=%4d -> %s" % (x, im.getpixel((x, H - 20))))
