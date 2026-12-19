"""WinTask 主题与界面常量（V1.0.24 从 task_scheduler.py 拆分）。

纯常量模块：不含任何 tkinter / 应用状态依赖，供 widgets / dialogs / app 共用。
"""

# 程序资源：Header 头像 GIF（V1.0.15）
AVATAR_GIF = "avatar.gif"

# ---------- V1.0.14 界面主题（浅色卡片风格，参考设计图） ----------
# V1.0.27 构建修订 7：按重设计稿收敛为一套令牌——中性灰阶 + 单一主色，
# 新增 subtle/sunken/text3/primary_soft/ok_text/border_strong/cal_sel_bg/cal_sel_fg。
# 键名保持向后兼容：旧代码访问的键全部保留。
UI = {
    "bg": "#F5F6F8",          # 窗口背景
    "surface": "#FFFFFF",     # 卡片/头部背景
    "subtle": "#F8FAFC",      # 表头 / 极浅底 / 行悬停
    "sunken": "#EBEEF2",      # 分段控件底 / 内凹底
    "border": "#E6E8EC",      # 分隔线/描边
    "border_strong": "#D5D9E0",  # 强调描边
    "row_hover": "#F8FAFC",   # 行悬停
    "row_selected": "#EFF6FF",  # 行选中
    "text": "#0F172A",        # 主文字
    "text_sub": "#5B6577",    # 次要文字
    "text3": "#98A1B0",       # 辅助/占位文字
    "primary": "#2563EB",     # 主色（新建按钮/选中胶囊）
    "primary_dark": "#1D4ED8",
    "primary_fg": "#FFFFFF",
    "primary_soft": "#EFF6FF",  # 主色浅底（选中行/图标底）
    "primary_line": "#B5D4F4",  # 主色浅底上的描边（构建修订 10：导出文件名预览框）
    "ok": "#16A34A",          # 启用/运行中
    "ok_bg": "#ECFDF3",
    "ok_text": "#15803D",     # 绿底上的绿字
    "muted": "#8A94A6",       # 禁用/暂停
    "muted_bg": "#EBEEF2",
    "danger": "#DC2626",      # 失败/错误（V1.0.19 运行历史徽章）
    "danger_bg": "#FEF2F2",
    "warn": "#D97706",         # 警告（执行日志查看器）
    "warn_bg": "#FFFBEB",
    # V1.0.27 方案A：顶部时间条 / KPI / 月历 / 星期胶囊配色
    "soft": "#EFF6FF",        # 时间条浅蓝底（卡片）
    "accent2": "#D97706",     # 倒计时琥珀色
    "cal_today": "#2563EB",   # 月历今日高亮（实心圆）
    "cal_sel": "#2563EB",     # 月历选中日描边
    "cal_sel_bg": "#EFF6FF",  # 月历选中日底色
    "cal_sel_fg": "#1D4ED8",  # 月历选中日文字
    "cal_dot": "#93C5FD",     # 月历有任务圆点
    "cal_weekend": "#9CA3AF", # 周末灰字
    "cal_other": "#C7CDD6",   # 非本月日期灰字
}

UI_FONT = "Microsoft YaHei UI"

# ---------- 构建修订 18：字号层级令牌（收敛「8/9px 泛滥」） ----------
# 背景：修订 17 美化诊断实测，全项目 `UI_FONT, N` 的分布是
#   7px×1、8px×36、9px×43、10px×27、11px×2、14px×1、15px×6、16px×1、20px×2
# ——79 处压在 8–9px，而 12/13px 完全缺失。层级只剩「极小」与「极大」两端，
# 这是界面显「糙」的头号成因（不是配色问题）。
#
# 收敛为 4 档 + 强调数值：标题 17 / 区块 13 / 正文 11 / 说明 10、KPI 数值 24。
# 注意：tkinter 只有 normal / bold 两档字重，**层级靠「字号 + 颜色」拉开**，
# 不要试图模拟 500/600；也**不要再用 < 10px 的字号**（125% 缩放下已接近不可读）。
FS_BRAND = 15      # 侧栏品牌字标 / 品牌标记字母（原 14、16）
FS_TITLE = 17      # 页面标题、对话框标题（原 15，以及某对话框误用的 11 粗体）
FS_SECTION = 13    # 区块 / 卡片标题（原 11 粗体）
FS_BODY = 11       # 正文 / 控件 / 表头 / 表单标签 / 按钮（原 9、10、13）
FS_HINT = 10       # 辅助说明 / 版本号 / 图例 / 日历日期格（原 7、8）
FS_METRIC = 24     # KPI 强调数值（原 20）
# V1.0.55 修订 60：KPI 卡改单行后数值收到 18pt（与标签同排更协调）。
# 不改 FS_METRIC=24——另有对话框（:7160）与测试断言依赖它，各用各的令牌。
FS_KPI_INLINE = 18  # 单行 KPI 卡数值（标签在左、数字在右）

# ---------- 构建修订 19：圆角层级令牌（统一「直角描边」与「圆角」两套语言） ----------
# 背景：美化诊断实测，主窗口 5 类「1px 直角描边卡」与 6 类圆角控件混用，
# 边框噪音盖过信息层级，是「糙感」的第二大来源（仅次于字号）。本轮把所有容器
# 统一成圆角 Canvas 卡，圆角取值收敛为 4 档。
RC_WIDGET = 6      # 控件（按钮 / 输入框 / 下拉 / 分段）圆角
RC_CARD = 8        # 卡片（KPI / 月历 / 表格容器 / 分区卡 / 搜索框）圆角
RC_DIALOG = 10     # 对话框外框圆角
RC_PILL = 20       # 胶囊（状态徽章 / 开关）圆角

# ---------- V1.0.25 暗色主题（与浅色同构，仅换配色） ----------
UI_DARK = {
    "bg": "#0B1220",          # 窗口背景
    "surface": "#131C2E",     # 卡片/头部背景
    "subtle": "#0F1828",      # 表头 / 极浅底
    "sunken": "#1A2540",      # 分段控件底
    "border": "#22304A",      # 分隔线/描边
    "border_strong": "#2E3F5C",
    "row_hover": "#17233A",   # 行悬停
    "row_selected": "#1B2B45",  # 行选中
    "text": "#E8EDF5",        # 主文字
    "text_sub": "#98A5B9",    # 次要文字
    "text3": "#6B7A90",       # 辅助文字
    "primary": "#3B82F6",     # 主色
    "primary_dark": "#2563EB",
    "primary_fg": "#FFFFFF",
    "primary_soft": "#16243C",
    "primary_line": "#2B4A78",
    "ok": "#34D399",          # 启用/运行中
    "ok_bg": "#0C2A22",
    "ok_text": "#34D399",
    "muted": "#7A8AA0",       # 禁用/暂停
    "muted_bg": "#22304A",
    "danger": "#F87171",      # 失败/错误
    "danger_bg": "#2A1618",
    "warn": "#FBBF24",         # 警告（执行日志查看器）
    "warn_bg": "#2A2410",
    # V1.0.27 方案A：暗色版对应配色
    "soft": "#16243C",        # 时间条深蓝底
    "accent2": "#FBBF24",     # 倒计时琥珀色
    "cal_today": "#3B82F6",   # 月历今日高亮
    "cal_sel": "#3B82F6",     # 月历选中日描边
    "cal_sel_bg": "#1B2B45",  # 月历选中日底色
    "cal_sel_fg": "#93C5FD",  # 月历选中日文字
    "cal_dot": "#3B82F6",     # 月历有任务圆点
    "cal_weekend": "#6B7A90", # 周末灰字
    "cal_other": "#3A4A63",   # 非本月日期灰字
}

SIDEBAR_DARK = {
    "bg": "#0A1020",
    "bg_sel": "#182236",
    "bg_hover": "#141C2E",
    "fg": "#93A1B5",
    "fg_sel": "#F8FAFC",
    "fg_dim": "#54637B",
    "primary": "#3B82F6",
    "clock_bg": "#0B0F19",
    "clock_fg": "#FFFFFF",
    "clock_dim": "#64748B",
    "clock_gap": "#1E293B",
    "ok": "#34D399",          # 运行中/进程在线（与 UI_DARK.ok 一致，侧栏始终深色底）
}

# 动作 -> (图标, 前景色, 徽章背景色)
# 注：动作到「线性图标名」的映射统一定义在 widgets.ACTION_ICON，此处不重复。
ACTION_STYLE = {
    "启动":    ("▶", "#15803D", "#DCFCE7"),
    "停止":    ("⏸", "#B91C1C", "#FEE2E2"),
    "终止进程": ("✖", "#7E22CE", "#F3E8FF"),
    "关机":    ("⏻", "#374151", "#E5E7EB"),
    "重启":    ("⟳", "#1D4ED8", "#DBEAFE"),
    "显示提醒": ("🔔", "#B45309", "#FEF3C7"),
}

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

# 「每 N 单位」间隔可选单位（V1.0.13）：key 存入配置，label 展示于界面
INTERVAL_UNITS = [
    ("minutes", "分钟"),
    ("hours", "小时"),
    ("days", "天"),
    ("weeks", "周"),
    ("months", "月"),
]
INTERVAL_UNIT_LABELS = {k: v for k, v in INTERVAL_UNITS}
INTERVAL_LABEL_TO_KEY = {v: k for k, v in INTERVAL_UNITS}

# 任务列表列布局：(键, 最小宽度, 权重)。仅名称列可拉伸。
LIST_COLUMNS = [
    ("chk", 44, 0),
    ("name", 240, 1),
    ("action", 100, 0),
    ("plan", 150, 0),
    ("next", 150, 0),
    ("status", 88, 0),
    ("ops", 118, 0),
]
LIST_COL_TITLES = {
    "chk": "", "name": "任务名称", "action": "动作", "plan": "计划",
    "next": "下次执行", "status": "状态", "ops": "操作",
}


def _rounded_rect(canvas, x1, y1, x2, y2, r, **kw):
    """在 Canvas 上绘制圆角矩形（多边形平滑近似，V1.0.20 方向 B）。"""
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(pts, smooth=True, **kw)
