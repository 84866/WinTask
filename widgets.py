"""WinTask 自定义界面组件（V1.0.24 从 task_scheduler.py 拆分）。

仅依赖 tkinter + theme，不依赖应用状态。V1.0.26 起新增 IconCanvas（线性图标）
与 Dropdown（自定义下拉），并将 ToggleSwitch / RoundedChip 改为支持 palette 参数，
以便暗色主题下统一着色。
"""

import calendar as _cal
import tkinter as tk
from datetime import datetime

from theme import (
    FS_BODY,
    FS_HINT,
    FS_SECTION,
    RC_CARD,
    RC_WIDGET,
    UI,
    UI_FONT,
    WEEKDAYS,
    _rounded_rect,
)

# ---------------------------------------------------------------------------
# IconCanvas：线性图标（24x24 坐标系，按尺寸缩放，纯 Canvas 绘制）
# 每个图标由若干基础图元组成：line/rect/circle/fillcircle/poly/fillpoly
# ---------------------------------------------------------------------------
_ICONS = {
    "pencil": [
        ("poly", 3, 21, 4.5, 16.5, 15.5, 5.5, 18.5, 8.5, 7.5, 19.5, 3, 21, 1.8),
    ],
    "user": [
        ("circle", 12, 8, 4, 1.8),
        ("poly", 5.5, 20, 8.5, 14, 12, 14, 15.5, 14, 18.5, 20, 1.8),
    ],
    "calendar": [
        ("rect", 4, 5, 20, 21, 1.8),
        ("line", 4, 9, 20, 9, 1.8),
        ("line", 8, 3, 8, 7, 1.8),
        ("line", 16, 3, 16, 7, 1.8),
    ],
    "bell": [
        ("poly", 4, 10, 12, 3, 20, 10, 18, 18, 6, 18, 4, 10, 1.8),
        ("fillcircle", 12, 21, 1.6),
    ],
    "grid": [
        ("rect", 4, 4, 20, 20, 1.8),
        ("line", 4, 12, 20, 12, 1.5),
        ("line", 12, 4, 12, 20, 1.5),
    ],
    "chevron_down": [
        ("poly", 6, 9, 12, 15, 18, 9, 2),
    ],
    "chevron_right": [
        ("poly", 9, 6, 15, 12, 9, 18, 2),
    ],
    "chevron_left": [
        ("poly", 15, 6, 9, 12, 15, 18, 2),
    ],
    "plus": [
        ("line", 12, 5, 12, 19, 2),
        ("line", 5, 12, 19, 12, 2),
    ],
    "minus": [
        ("line", 5, 12, 19, 12, 2),
    ],
    "trash": [
        ("poly", 5, 7, 19, 7, 17, 21, 7, 21, 5, 7, 1.8),
        ("line", 3, 7, 21, 7, 1.8),
        ("line", 10, 11, 10, 17, 1.5),
        ("line", 14, 11, 14, 17, 1.5),
    ],
    "dots": [
        ("fillcircle", 12, 5, 1.6),
        ("fillcircle", 12, 12, 1.6),
        ("fillcircle", 12, 19, 1.6),
    ],
    "close": [
        ("line", 6, 6, 18, 18, 2),
        ("line", 18, 6, 6, 18, 2),
    ],
    "search": [
        ("circle", 11, 11, 6, 1.8),
        ("line", 15.5, 15.5, 20, 20, 2),
    ],
    "play": [
        ("fillpoly", 8, 5, 19, 12, 8, 19),
    ],
    "stop": [
        ("fillpoly", 7, 7, 17, 7, 17, 17, 7, 17),
    ],
    "power": [
        ("circle", 12, 12, 7, 1.8),
        ("line", 12, 4, 12, 10, 1.8),
        ("poly", 8, 7, 12, 3, 16, 7, 1.8),
    ],
    "restart": [
        ("poly", 6, 19, 4, 12, 11, 12, 1.8),
        ("poly", 18, 5, 20, 12, 13, 12, 1.8),
    ],
    "clock": [
        ("circle", 12, 12, 8, 1.8),
        ("line", 12, 12, 12, 7, 1.8),
        ("line", 12, 12, 16, 12, 1.8),
    ],
    "settings": [
        # V1.0.45 修订 50：原画法是「外圈 r=8 + 内圈 r=3 + 悬空的 8 根短线(r=5~8)」，
        # 两圈之间那圈短线两头都不粘（各留 2 单位空隙），14px 下退化成一簇散点 → 截图里的雪花点。
        # 改为与设计稿一致：**单内圈 + 8 根放射线直接连到内圈**（去掉外圈，射线内端落在圈上）。
        ("circle", 12, 12, 2.6, 1.8),
        ("line", 12, 5.2, 12, 9.4, 1.6),
        ("line", 12, 14.6, 12, 18.8, 1.6),
        ("line", 5.2, 12, 9.4, 12, 1.6),
        ("line", 14.6, 12, 18.6, 12, 1.6),
        ("line", 7.19, 7.19, 10.16, 10.16, 1.6),
        ("line", 13.84, 13.84, 16.81, 16.81, 1.6),
        ("line", 13.84, 10.16, 16.81, 7.19, 1.6),
        ("line", 10.16, 13.84, 7.19, 16.81, 1.6),
    ],
    "info": [
        ("circle", 12, 12, 8, 1.8),
        ("line", 12, 11, 12, 16, 2),
        ("fillcircle", 12, 7.5, 0.9),
    ],
    "mail": [
        ("rect", 3, 6, 21, 18, 1.8),
        ("poly", 3, 7, 12, 13, 21, 7, 1.8),
    ],
    "check": [
        ("poly", 5, 12, 10, 17, 19, 7, 2),
    ],
    "warning": [
        ("poly", 12, 4, 21, 20, 3, 20, 1.8),
        ("line", 12, 10, 12, 15, 2),
        ("fillcircle", 12, 18, 0.9),
    ],
    "refresh": [
        ("poly", 6, 19, 4, 12, 11, 12, 1.8),
        ("poly", 18, 5, 20, 12, 13, 12, 1.8),
    ],
    "file": [
        # V1.0.45 修订 50：原折线止于 (6,21) 未回到起点 (6,3)，左边框缺失 → 文档图标断开成「半张纸」
        # （截图里表现为一个开口的「Γ」形）。补回收尾点 (6,3) 闭合轮廓。
        ("poly", 6, 3, 14, 3, 14, 8, 19, 8, 19, 21, 6, 21, 6, 3, 1.8),
        ("line", 9, 12, 16, 12, 1.5),
        ("line", 9, 16, 16, 16, 1.5),
    ],
    "sliders": [
        ("line", 4, 8, 20, 8, 1.5),
        ("line", 4, 16, 20, 16, 1.5),
        ("fillcircle", 9, 8, 2.2),
        ("fillcircle", 15, 16, 2.2),
    ],
    "moon": [
        ("fillpoly", 12, 4, 19, 7, 20, 12, 19, 17, 12, 20,
         15, 16, 16, 12, 15, 8),
    ],
    "sun": [
        ("circle", 12, 12, 5, 1.8),
        ("line", 12, 3, 12, 6, 1.8),
        ("line", 12, 18, 12, 21, 1.8),
        ("line", 3, 12, 6, 12, 1.8),
        ("line", 18, 12, 21, 12, 1.8),
        ("line", 5.6, 5.6, 7.8, 7.8, 1.8),
        ("line", 16.2, 16.2, 18.4, 18.4, 1.8),
        ("line", 5.6, 18.4, 7.8, 16.2, 1.8),
        ("line", 16.2, 7.8, 18.4, 5.6, 1.8),
    ],
}

# 动作名 -> 图标名（用于下拉与任务卡片）
ACTION_ICON = {
    "启动": "play",
    "停止": "stop",
    "终止进程": "close",
    "关机": "power",
    "重启": "restart",
    "显示提醒": "bell",
}

# 所有可用线性图标名（供调用方判断一个字符串是否为图标名）
ICON_NAMES = set(_ICONS.keys())


class IconCanvas(tk.Canvas):
    """线性图标画布：以 24x24 坐标系定义，按给定尺寸等比缩放绘制。"""

    def __init__(self, master, name, size=16, color=None, **kw):
        bg = kw.pop("bg", master.cget("bg"))
        super().__init__(master, width=size, height=size, highlightthickness=0, bg=bg, **kw)
        self._name = name
        self._size = size
        self._color = color
        self._draw()

    def set_color(self, color, bg=None):
        """更新图标颜色；bg 非空时一并更新画布底色（主题切换用）。"""
        self._color = color
        if bg is not None:
            self.configure(bg=bg)
        self._draw()

    def _draw(self):
        self.delete("all")
        spec = _ICONS.get(self._name)
        if not spec:
            return
        col = self._color or "#000000"
        f = self._size / 24.0
        for prim in spec:
            t = prim[0]
            if t == "line":
                x1, y1, x2, y2, w = prim[1:]
                self.create_line(x1 * f, y1 * f, x2 * f, y2 * f,
                                 fill=col, width=w, capstyle="round", joinstyle="round")
            elif t == "rect":
                x1, y1, x2, y2, w = prim[1:]
                self.create_rectangle(x1 * f, y1 * f, x2 * f, y2 * f, outline=col, width=w)
            elif t == "circle":
                cx, cy, r, w = prim[1:]
                self.create_oval((cx - r) * f, (cy - r) * f, (cx + r) * f, (cy + r) * f,
                                outline=col, width=w)
            elif t == "fillcircle":
                cx, cy, r = prim[1:]
                self.create_oval((cx - r) * f, (cy - r) * f, (cx + r) * f, (cy + r) * f,
                                fill=col, outline="")
            elif t == "poly":
                pts = prim[1:-1]
                w = prim[-1]
                self.create_line(*[c * f for c in pts], fill=col, width=w,
                                capstyle="round", joinstyle="round")
            elif t == "fillpoly":
                pts = prim[1:]
                self.create_polygon([c * f for c in pts], fill=col, outline="")


class Dropdown(tk.Frame):
    """自定义下拉选择（替代原生 ttk.Combobox，统一视觉语言）。

    点击弹出浮层，支持可选图标（icon_for(value)->图标名）。选中后更新显示并
    触发 on_select。palette 用于暗色主题着色。
    """

    def __init__(self, master, options, value=None, on_select=None, palette=None,
                 width=None, font_size=FS_BODY, icon_for=None, **kw):
        self._opts = list(options)
        self._value = value if value is not None else (self._opts[0] if self._opts else "")
        self._on_select = on_select
        self._pal = palette or dict(UI)
        self._font_size = font_size
        self._icon_for = icon_for
        self._popup = None
        bg = kw.pop("bg", self._pal["surface"])
        super().__init__(master, bg=bg, **kw)
        self._build()
        self.bind("<Button-1>", self._open)
        root = self.winfo_toplevel()
        self._root_win = root
        root.bind("<Button-1>", self._root_click, add="+")

    def _build(self):
        self.configure(bg=self._pal["surface"], highlightbackground=self._pal["border"],
                       highlightthickness=1)
        if self._icon_for:
            iname = self._icon_for(self._value)
            if iname:
                self._icon = IconCanvas(self, iname, size=self._font_size + 2,
                                        color=self._pal["text_sub"])
                self._icon.pack(side="left", padx=(8, 4))
            else:
                self._icon = None
        else:
            self._icon = None
        # 构建修订 18：显式 anchor="w"。tk.Label 默认 anchor="center"，
        # `fill="x" + expand=True` 只把它拉宽、不会顺带左对齐 —— 全宽下拉会出现
        # 「左端图标 + 文字飘在中间」的错位（用户描述为「对不齐 / 看着很糙」）。
        self._label = tk.Label(self, text=self._value, bg=self._pal["surface"],
                               fg=self._pal["text"], anchor="w",
                               font=(UI_FONT, self._font_size))
        self._label.pack(side="left", fill="x", expand=True, padx=(2, 4))
        self._chev = IconCanvas(self, "chevron_down", size=12, color=self._pal["text_sub"])
        self._chev.pack(side="right", padx=(4, 8))
        for w in (self._label, self._chev):
            w.bind("<Button-1>", self._open)
        if self._icon:
            self._icon.bind("<Button-1>", self._open)

    def set_palette(self, palette):
        self._pal = palette or dict(UI)
        self.configure(bg=self._pal["surface"], highlightbackground=self._pal["border"],
                       highlightthickness=1)
        self._label.configure(bg=self._pal["surface"], fg=self._pal["text"])
        self._chev.set_color(self._pal["text_sub"])
        if self._icon:
            self._icon.set_color(self._pal["text_sub"])
        if self._popup:
            self._refresh_popup()

    def _refresh_popup(self):
        if not self._popup:
            return
        for child in list(self._popup.children.values()):
            child.destroy()
        self._populate(self._popup_inner)

    def _open(self, event=None):
        if self._popup:
            self._close()
            return
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + 2
        self._popup = tk.Toplevel(self)
        self._popup.overrideredirect(True)
        self._popup.configure(bg=self._pal["border"])
        self._popup_inner = tk.Frame(self._popup, bg=self._pal["surface"])
        self._popup_inner.pack(padx=1, pady=1)
        self._populate(self._popup_inner)
        self._popup.geometry(f"+{x}+{y}")
        self._popup.bind("<FocusOut>", lambda e: self._close())
        self._popup.bind("<Escape>", lambda e: self._close())

    def _populate(self, f):
        for opt in self._opts:
            row = tk.Frame(f, bg=self._pal["surface"])
            row.pack(fill="x")
            if self._icon_for:
                iname = self._icon_for(opt)
                if iname:
                    ic = IconCanvas(row, iname, size=self._font_size + 1,
                                    color=self._pal["text_sub"])
                    ic.pack(side="left", padx=(10, 6), pady=6)
                    ic.bind("<Button-1>", lambda e, o=opt: self._select(o))
            lbl = tk.Label(row, text=opt, bg=self._pal["surface"], fg=self._pal["text"],
                           font=(UI_FONT, self._font_size), anchor="w")
            lbl.pack(side="left", fill="x", expand=True, padx=(0, 14), pady=6)
            for w in (row, lbl, ic) if self._icon_for else (row, lbl):
                w.bind("<Enter>", lambda e, r=row: r.configure(bg=self._pal["row_hover"]))
                w.bind("<Leave>", lambda e, r=row: r.configure(bg=self._pal["surface"]))
                w.bind("<Button-1>", lambda e, o=opt: self._select(o))

    def _select(self, opt):
        self._value = opt
        self._label.configure(text=opt)
        if self._icon_for and self._icon:
            iname = self._icon_for(opt)
            if iname:
                self._icon._name = iname
                self._icon._draw()
        self._close()
        if self._on_select:
            try:
                self._on_select(opt)
            except Exception:
                pass

    def _close(self):
        if self._popup:
            try:
                self._popup.destroy()
            except Exception:
                pass
            self._popup = None

    def _root_click(self, event=None):
        if self._popup is None:
            return
        w = event.widget if event else None
        if w is self or w is self._label or w is self._chev or (self._icon and w is self._icon):
            return
        try:
            if str(w).startswith(str(self._popup)) or str(self._popup).startswith(str(w)):
                return
        except Exception:
            pass
        self._close()

    def get(self):
        return self._value

    def set_value(self, v):
        """外部同步：更新内部值与显示（供 `_sync_dropdowns` 等调用）。

        构建修订 17：此前 `_sync_dropdowns` 直接改 `_value` / `_label`，伸手进控件
        内部；改为统一方法后，TimeField 的两个段可以走同一条调用路径，将来新增
        控件也不会再分叉出第二种同步写法。
        """
        self._value = v
        self._label.configure(text=v)
        if self._icon_for and self._icon:
            iname = self._icon_for(v)
            if iname:
                self._icon._name = iname
                self._icon._draw()

    def set_options(self, options):
        """替换选项列表（构建修订 25，供分组新建后刷新）。

        保留当前选中值；若当前值不在新列表则回退到首项并更新显示。
        弹层打开时同步刷新。
        """
        self._opts = list(options)
        if self._value not in self._opts and self._opts:
            self._value = self._opts[0]
        self._label.configure(text=self._value)
        if self._icon_for and self._icon:
            iname = self._icon_for(self._value)
            if iname:
                self._icon._name = iname
                self._icon._draw()
        if self._popup:
            self._refresh_popup()


# ---------------------------------------------------------------------------
# TimeField：可手动输入的时间控件（V1.0.27 构建修订 17）
#
# 取代原来「小时下拉(24 项) + 冒号 + 分钟下拉(60 项)」的组合。动机是自绘
# Dropdown 的浮层尺寸完全由选项内容决定：24 项已达 890px 高、60 项达 2222px，
# 而宽度只有 38px（比控件 54px 还窄）。溢出的浮层底色与表单同为白色，于是界面
# 上只看到「一列孤零零的数字」向下延伸盖住其它控件（用户描述为「时间显示不完整」）。
# 改为可键入后，时间字段不再依赖浮层，问题从源头消失。
# ---------------------------------------------------------------------------
class _TimeSegment(tk.Entry):
    """TimeField 内的一个两位数字段（小时 / 分钟）。

    对外提供与 Dropdown 同名的最小接口（`get` / `set_value`），使时间字段能顶替
    原来的两个只读下拉，让既有调用点（`_time_from_ui`、`_sync_dropdowns`）零改动
    或仅一处改动即可工作。
    """

    _RANGE = {"h": 23, "m": 59}
    _DEFAULT = {"h": 8, "m": 0}

    def __init__(self, master, owner, which, palette, font_size=FS_BODY):
        self._owner = owner
        self._which = which
        self._pal = palette or dict(UI)
        self._max = self._RANGE[which]
        self._var = tk.StringVar()
        self._guard = False
        self._backup = ""
        super().__init__(master, textvariable=self._var, width=2, justify="center",
                         bd=0, relief="flat", highlightthickness=0,
                         bg=self._pal["surface"], fg=self._pal["text"],
                         insertbackground=self._pal["primary"],
                         disabledbackground=self._pal["sunken"],
                         disabledforeground=self._pal["muted"],
                         font=(UI_FONT, font_size))
        self._var.trace_add("write", self._on_write)
        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", lambda e: self._owner._on_seg_focus_out())
        self.bind("<Up>", lambda e: self._step(1, e))
        self.bind("<Down>", lambda e: self._step(-1, e))
        self.bind("<MouseWheel>", self._on_wheel)
        self.bind("<Escape>", self._on_escape)
        self.bind("<KeyPress-colon>", self._on_colon)
        self.bind("<BackSpace>", self._on_backspace)

    # ---------- 值接口（对齐 Dropdown，供既有调用点使用） ----------
    def get(self) -> str:
        """当前值（两位零填充，已夹取到合法范围）。"""
        return f"{self.num():02d}"

    def set_value(self, v) -> None:
        """写入并归一化（接受 "8" / "08" / 8 等）。"""
        self._set_text(f"{self.num(v):02d}")

    def num(self, raw=None) -> int:
        """解析为范围内的整数；空值回落到该段默认值（小时 08 / 分钟 00）。"""
        if raw is None:
            raw = self._var.get()
        digits = "".join(ch for ch in str(raw) if ch.isdigit())
        if not digits:
            return self._DEFAULT[self._which]
        return max(0, min(self._max, int(digits)))

    def out_of_range(self) -> bool:
        """当前输入是否越界（用于失焦后的红描边提示）。"""
        digits = "".join(ch for ch in self._var.get() if ch.isdigit())
        return bool(digits) and int(digits) > self._max

    def normalize(self) -> bool:
        """失焦归一化：补零 + 越界夹取；返回是否发生过越界夹取。"""
        was_bad = self.out_of_range()
        self._set_text(self.get())
        return was_bad

    def set_palette(self, palette) -> None:
        self._pal = palette or dict(UI)
        self.configure(bg=self._pal["surface"], fg=self._pal["text"],
                       insertbackground=self._pal["primary"],
                       disabledbackground=self._pal["sunken"],
                       disabledforeground=self._pal["muted"])

    def set_state(self, state) -> None:
        self.configure(state=("disabled" if state == "disabled" else "normal"))

    # ---------- 内部 ----------
    def _set_text(self, s) -> None:
        if self._var.get() == s:
            return
        self._guard = True
        try:
            self._var.set(s)
        finally:
            self._guard = False

    def _on_write(self, *_) -> None:
        if self._guard:
            return
        raw = self._var.get()
        digits = "".join(ch for ch in raw if ch.isdigit())
        if len(digits) > 2:
            digits = digits[-2:]          # 超长只保留最后两位（连续键入时的心智一致）
        if digits != raw:
            self._set_text(digits)        # 过滤非数字 / 截断；重入由 _guard 挡住
        self._owner._sync_out()
        if len(digits) == 2 and self._which == "h":
            self.after_idle(self._owner._jump_to_minute)

    def _on_focus_in(self, _e=None) -> None:
        self._backup = self._var.get()
        self._owner._on_seg_focus_in()
        self.after_idle(self.select_all)

    def select_all(self) -> None:
        try:
            self.select_range(0, "end")
            self.icursor("end")
        except tk.TclError:
            pass

    def _step(self, delta, event=None) -> str:
        step = 5 if (event is not None and bool(getattr(event, "state", 0) & 0x1)) else 1
        self.set_value(str(self.num() + delta * step))
        self._owner._sync_out()
        self.select_all()
        return "break"

    def _on_wheel(self, event) -> str:
        self._step(1 if getattr(event, "delta", 0) > 0 else -1, event)
        return "break"

    def _on_escape(self, _e=None) -> str:
        self._set_text(self._backup)
        self._owner._sync_out()
        return "break"

    def _on_colon(self, _e=None) -> str:
        self._owner._jump_to_minute()
        return "break"

    def _on_backspace(self, _e=None):
        if self._var.get() == "" and self._which == "m":
            try:
                self._owner.hour_dd.focus_set()
            except tk.TclError:
                pass
            return "break"
        return None


class TimeField(tk.Frame):
    """时间输入：`HH:MM` 两个可编辑段（替代原先的两个只读下拉）。

    交互约定（构建修订 17）：
      - 数字直入，满两位自动跳到下一段；":" 也可跳段
      - ↑/↓ 调 ±1（按住 Shift 为 ±5），鼠标滚轮 ±1；到边界夹取、不环绕
      - Esc 还原为进入编辑前的值
      - 失焦归一化：补零（8 → 08）+ 越界夹取（25 → 23），越界时红描边 0.8s
      - 点击任一段即全选，便于直接覆盖

    兼容垫片：`hour_dd` / `minute_dd` 指向两个段对象（段实现 `get` / `set_value`），
    使 `_time_from_ui()` / `_sync_dropdowns()` 等既有调用点几乎不用改。
    """

    WIDTH = 96
    HEIGHT = 32
    RING_MS = 800

    def __init__(self, master, hour_var, minute_var, palette=None,
                 width=None, font_size=FS_BODY, on_change=None, **kw):
        self._hour_var = hour_var
        self._minute_var = minute_var
        self._on_change = on_change
        self._pal = palette or dict(UI)
        self._font_size = font_size
        self._ring_on = False
        self._flash_job = None
        bg = kw.pop("bg", self._pal["surface"])
        total_w = width or self.WIDTH
        # 实测（构建修订 17）：tk.Frame 的 reqwidth/reqheight 就等于 width/height，
        # highlightthickness 是画在该尺寸**之内**而非之外，故直接给目标尺寸 96x32，
        # 不要内缩（内缩会得到 94x30）。内容实占宽 68px，余量充足不裁切。
        super().__init__(master, width=total_w, height=self.HEIGHT, bg=bg,
                         bd=0, highlightthickness=1,
                         highlightbackground=self._pal["border"],
                         highlightcolor=self._pal["border"], **kw)
        self.pack_propagate(False)
        self._build()
        self._init_from_vars()

    def _build(self) -> None:
        self.hour_seg = _TimeSegment(self, self, "h", self._pal, self._font_size)
        self.hour_seg.pack(side="left", padx=(12, 0), ipadx=4)
        self._colon = tk.Label(self, text=":", bg=self._pal["surface"],
                               fg=self._pal["text"], font=(UI_FONT, self._font_size))
        self._colon.pack(side="left", padx=1)
        self.minute_seg = _TimeSegment(self, self, "m", self._pal, self._font_size)
        self.minute_seg.pack(side="left", ipadx=4)
        # 兼容垫片（构建修订 17）：既有调用点按 hour_dd / minute_dd 取控件
        self.hour_dd = self.hour_seg
        self.minute_dd = self.minute_seg
        self.bind("<Button-1>", lambda e: self.hour_seg.focus_set())
        self._colon.bind("<Button-1>", lambda e: self.hour_seg.focus_set())
        self._refresh_ring()

    # ---------- 对外接口 ----------
    def get(self) -> str:
        return f"{self.hour_seg.get()}:{self.minute_seg.get()}"

    def set_value(self, v) -> None:
        """写入 `"08:00"` / `"8:0"` / `"0800"` / `""`（空 = 回落默认 08:00）。"""
        h, m = self._split(v)
        self.hour_seg.set_value(h)
        self.minute_seg.set_value(m)
        self._sync_out()

    def set_palette(self, palette) -> None:
        self._pal = palette or dict(UI)
        self.configure(bg=self._pal["surface"])
        self._colon.configure(bg=self._pal["surface"], fg=self._pal["text"])
        for seg in (self.hour_seg, self.minute_seg):
            seg.set_palette(self._pal)
        self._refresh_ring()

    def set_state(self, state) -> None:
        for seg in (self.hour_seg, self.minute_seg):
            seg.set_state(state)

    def flash_error(self, ms=None) -> None:
        """红描边提示（越界夹取后调用），到时自动恢复。"""
        if self._flash_job is not None:
            try:
                self.after_cancel(self._flash_job)
            except Exception:
                pass
        self.configure(highlightbackground=self._pal["danger"])
        self._flash_job = self.after(ms or self.RING_MS, self._end_flash)

    # ---------- 内部 ----------
    @staticmethod
    def _split(v):
        s = str(v or "").strip()
        if ":" in s:
            a, b = (s.split(":", 1) + [""])[:2]
        elif len(s) >= 3 and s.isdigit():
            a, b = s[:-2], s[-2:]
        else:
            a, b = s, ""
        return a, b

    def _init_from_vars(self) -> None:
        """载入方向是「变量 → 控件」。

        构建修订 17 的既有约定（技术文档 9.9）：**载入路径读变量，保存路径读控件**。
        故这里先按变量铺显示，再回写一次归一化结果（"8" -> "08"，语义等价），
        绝不能反过来用空显示去覆盖刚载入的变量。
        """
        self.hour_seg.set_value(self._hour_var.get() or "08")
        self.minute_seg.set_value(self._minute_var.get() or "00")
        self._sync_out()

    def _sync_out(self, *_) -> None:
        """把两段的当前值回写到外部变量。

        必须在**所有**取值变化路径上被调用（键入 / ↑↓ / 滚轮 / 归一化 / set_value），
        否则会重演「界面变了、变量没变、保存却是对的」这类半静默不一致
        （构建修订 9 的线上缺陷正是同源问题）。
        """
        h, m = self.hour_seg.get(), self.minute_seg.get()
        if self._hour_var.get() != h:
            self._hour_var.set(h)
        if self._minute_var.get() != m:
            self._minute_var.set(m)
        if self._on_change is not None:
            try:
                self._on_change()
            except Exception:
                pass

    def _jump_to_minute(self) -> None:
        try:
            self.minute_seg.focus_set()
        except tk.TclError:
            pass

    def _on_seg_focus_in(self) -> None:
        self.after_idle(self._recheck_ring)

    def _on_seg_focus_out(self) -> None:
        # FocusOut 早于新控件 FocusIn，延到 idle 再判定，避免跨段切换时闪一下
        self.after_idle(self._normalize_and_recheck)

    def _normalize_and_recheck(self) -> None:
        was_bad = False
        for seg in (self.hour_seg, self.minute_seg):
            if seg.normalize():
                was_bad = True
        self._sync_out()
        self._recheck_ring()
        if was_bad:
            self.flash_error()

    def _recheck_ring(self) -> None:
        try:
            focused = self.winfo_toplevel().focus_get()
        except tk.TclError:
            focused = None
        self._ring_on = focused in (self.hour_seg, self.minute_seg)
        self._refresh_ring()

    def _refresh_ring(self) -> None:
        if self._flash_job is not None:
            return
        self.configure(highlightbackground=(
            self._pal["primary"] if self._ring_on else self._pal["border"]))

    def _end_flash(self) -> None:
        self._flash_job = None
        self._recheck_ring()


class ToggleSwitch(tk.Canvas):
    """现代化开关（V1.0.20 方向 B）：开=on_color / 关=off_color，绑定 BooleanVar。

    提供 set_state(state) 控制禁用；var.trace 驱动重绘，外部直接 var.set 也能同步外观。
    支持 palette 参数以跟随主题。
    """

    W, H = 40, 22

    def __init__(self, master, variable=None, command=None, palette=None,
                 on_color=None, off_color=None, **kw):
        bg = kw.pop("bg", master.cget("bg"))
        super().__init__(master, width=self.W, height=self.H, highlightthickness=0, bg=bg, **kw)
        self._pal = palette or dict(UI)
        self._on_color = on_color or self._pal["ok"]
        self._off_color = off_color or self._pal["muted_bg"]
        self.var = variable if variable is not None else tk.BooleanVar()
        self.command = command
        self._disabled = False
        self.bind("<Button-1>", self._click)
        if self.var is not None:
            self.var.trace_add("write", lambda *a: self._draw())
        self._draw()

    def set_palette(self, palette):
        self._pal = palette or dict(UI)
        self._on_color = self._on_color or self._pal["ok"]
        self._off_color = self._off_color or self._pal["muted_bg"]
        self._draw()

    def _click(self, event=None):
        if self._disabled:
            return
        self.var.set(not self.var.get())
        if self.command:
            try:
                self.command()
            except Exception:
                pass

    def set_state(self, state):
        self._disabled = (state == "disabled")
        # P1（修订 52）：置灰态必须立即重绘，否则 _draw 只由 var.trace 触发，
        # set_state 单独调用时外观不更新，导致「禁用」与「可用」视觉无差别。
        self._draw()

    def get_state(self):
        return "disabled" if self._disabled else "normal"

    def _draw(self):
        self.delete("all")
        on = bool(self.var.get())
        # P1（修订 52）：禁用态改用 muted 配色，与可用态（绿/浅灰）明显区分。
        if self._disabled:
            track = self._pal["muted"]
        else:
            track = self._on_color if on else self._off_color
        y = self.H / 2
        r = self.H / 2 - 1
        self.create_oval(1, y - r, 1 + 2 * r, y + r, fill=track, outline="")
        self.create_oval(self.W - 1 - 2 * r, y - r, self.W - 1, y + r, fill=track, outline="")
        self.create_rectangle(r + 1, y - r, self.W - r - 1, y + r, fill=track, outline="")
        s = r - 2
        cx = self.W - r - 2 if on else r + 2
        self.create_oval(cx - s, y - s, cx + s, y + s, fill="#FFFFFF", outline="")


class RoundedChip(tk.Canvas):
    """圆角胶囊选择器（V1.0.20 方向 B）：选中=蓝底白字，未选中=白底灰字描边。"""

    H = 26

    def __init__(self, master, text, command=None, selected=False, padx=10,
                 palette=None, **kw):
        bg = kw.pop("bg", master.cget("bg"))
        self._pal = palette or dict(UI)
        width = padx * 2 + max(26, len(text) * 13)
        super().__init__(master, width=width, height=self.H, highlightthickness=0, bg=bg, **kw)
        self.text = text
        self.command = command
        self.selected = selected
        self.bind("<Button-1>", self._click)
        self._draw()

    def set_palette(self, palette):
        self._pal = palette or dict(UI)
        self._draw()

    def _click(self, event=None):
        if self.command:
            try:
                self.command()
            except Exception:
                pass

    def set_selected(self, v):
        self.selected = bool(v)
        self._draw()

    def _draw(self):
        self.delete("all")
        W, H = int(self.cget("width")), self.H
        pal = self._pal
        if self.selected:
            _rounded_rect(self, 1, 1, W - 2, H - 2, H / 2, fill=pal["primary"], outline="", width=0)
            fg = pal["primary_fg"]
        else:
            _rounded_rect(self, 1, 1, W - 2, H - 2, H / 2, fill=pal["surface"],
                          outline=pal["border"], width=1)
            fg = pal["text_sub"]
        self.create_text(W / 2, H / 2, text=self.text, fill=fg, font=(UI_FONT, FS_BODY))


class RoundedButton(tk.Canvas):
    """圆角按钮：primary（蓝底白字）/ soft（主色浅底）/ ghost（白底描边）/ danger（描边红字）。

    用 Canvas 绘制圆角矩形 + 居中文字，Hover 切换底色；支持 palette 跟随主题。
    set_state("disabled") 可置灰并屏蔽点击。
    """

    def __init__(self, master, text, command=None, width=110, height=32, variant="primary",
                 font_size=FS_BODY, palette=None, **kw):
        self._pal = palette or dict(UI)
        self._variant = variant
        self._text = text
        self._command = command
        self._font_size = font_size
        self._bw, self._bh = width, height
        self._hover = False
        self._disabled = False
        bgc = kw.pop("bg", master.cget("bg"))
        super().__init__(master, width=width, height=height, highlightthickness=0, bg=bgc, **kw)
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self._draw()

    def _colors(self):
        pal = self._pal
        if self._variant == "primary":
            base, hover, fg = pal["primary"], pal["primary_dark"], pal["primary_fg"]
        elif self._variant == "soft":
            # V1.0.27 修订 8：主色浅底按钮（弹窗「今天」等快捷项）
            base, hover, fg = pal["primary_soft"], pal["row_hover"], pal["primary"]
        elif self._variant == "danger":
            base, hover, fg = pal["surface"], pal["danger_bg"], pal["danger"]
        else:  # ghost
            base, hover, fg = pal["surface"], pal["row_hover"], pal["text"]
        return base, hover, fg

    def _draw(self):
        self.delete("all")
        base, hover, fg = self._colors()
        color = hover if (self._hover and not self._disabled) else base
        if self._disabled:
            # 禁用态：统一灰底灰字，且不响应悬停（与 ToggleSwitch.set_state 语义一致）
            color, fg = self._pal["muted_bg"], self._pal["muted"]
        r = self._bh / 2
        _rounded_rect(self, 1, 1, self._bw - 2, self._bh - 2, r, fill=color, outline=color, width=1)
        self.create_text(self._bw / 2, self._bh / 2, text=self._text, fill=fg,
                         font=(UI_FONT, self._font_size))

    def set_state(self, state):
        """state='normal'|'disabled'。与 ToggleSwitch 同名接口，便于统一联动。"""
        self._disabled = (state == "disabled")
        self._draw()

    def get_state(self):
        return "disabled" if self._disabled else "normal"

    def _click(self, event=None):
        if self._disabled or not self._command:
            return
        try:
            self._command()
        except Exception:
            pass

    def _enter(self, event=None):
        self._hover = True
        self._draw()

    def _leave(self, event=None):
        self._hover = False
        self._draw()

    def set_text(self, text):
        self._text = text
        self._draw()

    def set_palette(self, palette):
        self._pal = palette or dict(UI)
        self._draw()

    def set_disabled(self, disabled):
        self._disabled = bool(disabled)
        self._draw()


class WeekdayChips(tk.Frame):
    """星期胶囊（一二三四五六日）：命中星期高亮蓝底白字，未命中灰底。

    用于任务行内『周期可视化』（V1.0.27 方案A），替代纯文本『每天』。
    `compact=True` 时用更小的字号与内边距（构建修订 7：胶囊并入计划列，
    需把整行高度压在 ~70px 内）。
    支持 palette 跟随主题；set_days 可刷新命中集合。
    """

    CN = ["一", "二", "三", "四", "五", "六", "日"]

    def __init__(self, master, active_days=None, palette=None, compact=False, **kw):
        self._pal = palette or dict(UI)
        self._active = set(active_days or [])
        bg = kw.pop("bg", master.cget("bg"))
        super().__init__(master, bg=bg, **kw)
        self._chips = []
        for i, ch in enumerate(self.CN):
            if compact:
                c = tk.Label(self, text=ch, font=(UI_FONT, FS_HINT), width=1, padx=1, pady=0)
                c.pack(side="left", padx=0)
            else:
                c = tk.Label(self, text=ch, font=(UI_FONT, FS_BODY), width=2, padx=3, pady=1)
                c.pack(side="left", padx=1)
            self._chips.append((i, c))
        self._draw()

    def set_days(self, active_days):
        self._active = set(active_days or [])
        self._draw()

    def _draw(self):
        for i, c in self._chips:
            on = (i in self._active)
            c.config(bg=self._pal["primary"] if on else self._pal["muted_bg"],
                     fg=self._pal["primary_fg"] if on else self._pal["text_sub"])

    def set_palette(self, palette):
        self._pal = palette or dict(UI)
        self._draw()


class BigClock(tk.Frame):
    """页头紧凑时钟：HH:MM:SS + 日期/星期 + 距下一个任务倒计时。

    V1.0.27 方案A 引入「大时钟卡片」；构建修订 7 压缩为页头右侧的一行小字块——
    原卡片在宽屏下大片留白（最下方仅有「暂无需待执行任务」一行小字），
    压缩后信息一条不少，主区域宽度还给任务列表。
    set_now 由 1 秒循环驱动；set_countdown 更新倒计时文案；支持 palette 跟随主题。
    """

    def __init__(self, master, palette=None, **kw):
        self._pal = palette or dict(UI)
        bg = kw.pop("bg", master.cget("bg"))
        super().__init__(master, bg=bg, **kw)
        self._build()

    def _build(self):
        self.time_lbl = tk.Label(self, font=("Consolas", 15, "bold"))
        self.time_lbl.pack(side="left")
        self._right = tk.Frame(self)
        self._right.pack(side="left", padx=(10, 0))
        self.date_lbl = tk.Label(self._right, font=(UI_FONT, FS_BODY), anchor="w")
        self.date_lbl.pack(anchor="w")
        self.cd_lbl = tk.Label(self._right, font=(UI_FONT, FS_HINT), anchor="w")
        self.cd_lbl.pack(anchor="w")
        self._draw()

    def set_now(self, now):
        wd = WEEKDAYS[now.weekday()]
        self.date_lbl.config(text=f"{now.strftime('%Y年%m月%d日')}  {wd}")
        self.time_lbl.config(text=now.strftime("%H:%M:%S"))

    def set_countdown(self, text):
        self.cd_lbl.config(text=text)

    def set_palette(self, palette):
        self._pal = palette or dict(UI)
        self._draw()

    def _draw(self):
        # 页头底色是 bg（不是 surface），时钟直接坐在页头背景上，不再套卡片。
        base = self._pal["bg"]
        self.config(bg=base)
        self._right.config(bg=base)
        self.time_lbl.config(bg=base, fg=self._pal["primary"])
        self.date_lbl.config(bg=base, fg=self._pal["text_sub"])
        self.cd_lbl.config(bg=base, fg=self._pal["text3"])


class MiniCalendar(tk.Frame):
    """月历卡片（V1.0.27 方案A 引入；构建修订 7 重做状态表达）。

    五种日期状态，彼此明确可辨：
      · 今天    —— 主色实心圆 + 白字；若当天也排了任务，圆点改白点（一层表达两条信息）
      · 已选中  —— 浅蓝底 + 1px 主色描边 + 主色字（与「今天」区分；再点一次取消）
      · 有任务  —— 日期下方 4px 圆点（替代原来的粗体/变色，不干扰数字可读性）
      · 周末    —— 灰字，比工作日浅一档但仍清晰
      · 非本月  —— 更浅的灰字，但**仍可点击**（避免跨月选日期被卡住）

    点击某日回调 on_select(date)；支持上/下月导航与「今天」复位。
    set_tasks 传入任务列表与当月命中日集合（due_days），set_selected 高亮选中日。
    支持 palette 跟随主题。
    """

    WK = ["一", "二", "三", "四", "五", "六", "日"]
    CELL = 26      # 日期圆直径
    DOT = 6        # 有任务圆点的画布边长

    def __init__(self, master, palette=None, on_select=None, **kw):
        self._pal = palette or dict(UI)
        self._on_select = on_select
        self._year = datetime.now().year
        self._month = datetime.now().month
        self._tasks = []
        self._due_days = set()
        self._selected = None
        bg = kw.pop("bg", master.cget("bg"))
        super().__init__(master, bg=bg, **kw)
        self._build()

    def _build(self):
        surf = self._pal["surface"]
        top = tk.Frame(self, bg=surf)
        top.pack(fill="x", padx=14, pady=(12, 8))
        self._top_frame = top          # 主题切换时需回写底色
        self.title_lbl = tk.Label(top, font=(UI_FONT, FS_SECTION, "bold"), bg=surf,
                                  fg=self._pal["text"])
        self.title_lbl.pack(side="left")
        # 右上：今天（复位） + 上/下月
        self.today_btn = tk.Label(top, text="今天", font=(UI_FONT, FS_HINT), bg=surf,
                                  fg=self._pal["text_sub"], padx=8, pady=2,
                                  cursor="hand2")
        self.today_btn.pack(side="right")
        self.today_btn.bind("<Button-1>", lambda e: self.go_today())
        self.today_btn.bind("<Enter>", lambda e: self.today_btn.config(fg=self._pal["primary"]))
        self.today_btn.bind("<Leave>", lambda e: self.today_btn.config(fg=self._pal["text_sub"]))
        self.next_btn = IconCanvas(top, "chevron_right", size=13, color=self._pal["text3"])
        self.next_btn.pack(side="right", padx=(6, 10))
        self.next_btn.bind("<Button-1>", lambda e: self._nav(1))
        self.next_btn.bind("<Enter>", lambda e: self.next_btn.set_color(self._pal["primary"]))
        self.next_btn.bind("<Leave>", lambda e: self.next_btn.set_color(self._pal["text3"]))
        self.prev_btn = IconCanvas(top, "chevron_left", size=13, color=self._pal["text3"])
        self.prev_btn.pack(side="right")
        self.prev_btn.bind("<Button-1>", lambda e: self._nav(-1))
        self.prev_btn.bind("<Enter>", lambda e: self.prev_btn.set_color(self._pal["primary"]))
        self.prev_btn.bind("<Leave>", lambda e: self.prev_btn.set_color(self._pal["text3"]))

        wk = tk.Frame(self, bg=surf)
        wk.pack(fill="x", padx=14, pady=(0, 4))
        self._wk_frame = wk            # 主题切换时需回写底色
        self._wk_labels = []
        for ch in self.WK:
            lbl = tk.Label(wk, text=ch, font=(UI_FONT, FS_HINT), bg=surf,
                           fg=self._pal["text3"])
            lbl.pack(side="left", fill="x", expand=True)
            self._wk_labels.append(lbl)

        self.grid_frame = tk.Frame(self, bg=surf)
        self.grid_frame.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        self._cells = []
        for r in range(6):
            for c in range(7):
                cell = tk.Frame(self.grid_frame, bg=surf, cursor="hand2")
                cell.grid(row=r, column=c, sticky="nsew", pady=1)
                self.grid_frame.rowconfigure(r, weight=1)
                self.grid_frame.columnconfigure(c, weight=1)
                day = tk.Canvas(cell, width=self.CELL, height=self.CELL, bg=surf,
                                highlightthickness=0)
                day.pack()
                # 有任务圆点：独立小画布，与「日期圆」分离，两者可同时出现
                dot = tk.Canvas(cell, width=self.DOT, height=self.DOT, bg=surf,
                                highlightthickness=0)
                dot.pack()
                self._cells.append((None, cell, day, dot))
        self._draw()

    def _nav(self, delta):
        if self._month + delta < 1:
            self._year -= 1
            self._month = 12
        elif self._month + delta > 12:
            self._year += 1
            self._month = 1
        else:
            self._month += delta
        self._draw()

    def set_tasks(self, tasks, due_days=None):
        self._tasks = list(tasks or [])
        self._due_days = set(due_days or [])
        self._draw()

    def set_selected(self, date):
        self._selected = date
        self._draw()

    def _draw(self):
        pal = self._pal
        y, m = self._year, self._month
        surf = pal["surface"]
        self.title_lbl.config(text=f"{y}年{m}月")
        offset = datetime(y, m, 1).weekday() % 7        # 周一=0
        ndays = _cal.monthrange(y, m)[1]
        py, pm = (y - 1, 12) if m == 1 else (y, m - 1)
        pdays = _cal.monthrange(py, pm)[1]
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        today = datetime.now().date()
        idx = 0
        for r in range(6):
            for c in range(7):
                cell = self._cells[idx][1]
                day = self._cells[idx][2]
                dot = self._cells[idx][3]
                d = r * 7 + c - offset + 1
                in_month = 1 <= d <= ndays
                if in_month:
                    date, num = datetime(y, m, d).date(), d
                elif d < 1:
                    date = datetime(py, pm, pdays + d).date()
                    num = date.day
                else:
                    date = datetime(ny, nm, d - ndays).date()
                    num = date.day
                # 清空（画布底色必须与格子同步，否则今日/选中圆外会露浅色方块）
                for w in (cell, day, dot):
                    w.config(bg=surf)
                day.delete("all")
                dot.delete("all")

                is_today = (date == today)
                is_sel = (self._selected is not None and date == self._selected)
                is_due = in_month and (num in self._due_days)

                if not in_month:
                    fg = pal["cal_other"]
                elif date.weekday() >= 5:
                    fg = pal["cal_weekend"]
                else:
                    fg = pal["text"]
                if is_sel and not is_today:
                    day.create_oval(1, 1, self.CELL - 1, self.CELL - 1,
                                    fill=pal["cal_sel_bg"], outline=pal["cal_sel"])
                    fg = pal["cal_sel_fg"]
                if is_today:
                    day.create_oval(1, 1, self.CELL - 1, self.CELL - 1,
                                    fill=pal["cal_today"], outline="")
                    fg = pal["primary_fg"]
                day.create_text(self.CELL / 2, self.CELL / 2, text=str(num),
                                fill=fg, font=(UI_FONT, FS_BODY))
                if is_due:
                    # 高亮为实心圆时圆点改白，避免与圆底同色不可见
                    dot_col = pal["primary_fg"] if is_today else pal["cal_dot"]
                    dot.create_oval(0, 0, self.DOT - 1, self.DOT - 1, fill=dot_col, outline="")
                cell.bind("<Button-1>", lambda e, dt=date: self._click(dt))
                idx += 1

    def go_today(self):
        """复位到当月并选中今天（右上「今天」按钮）。"""
        t = datetime.now().date()
        self._year, self._month = t.year, t.month
        self._selected = t
        self._draw()
        if self._on_select:
            try:
                self._on_select(t)
            except Exception:
                pass

    def _click(self, dt):
        if self._on_select:
            try:
                self._on_select(dt)
            except Exception:
                pass

    def set_palette(self, palette):
        self._pal = palette or dict(UI)
        surf = self._pal["surface"]
        # 自身与三个子容器的底色不会随调色板字典自动变化，必须显式回写，
        # 否则暗色下月历面板/日期格间隙仍为浅色（白底深格的花格效果）。
        self.config(bg=surf)
        for _f in (self._top_frame, self._wk_frame, self.grid_frame):
            _f.config(bg=surf)
        # 重建依赖调色板的静态控件
        self.prev_btn.set_color(self._pal["text3"], bg=surf)
        self.next_btn.set_color(self._pal["text3"], bg=surf)
        self.title_lbl.config(bg=surf, fg=self._pal["text"])
        self.today_btn.config(bg=surf, fg=self._pal["text_sub"])
        for lbl in getattr(self, "_wk_labels", []):
            lbl.config(bg=surf, fg=self._pal["text3"])
        # 42 个日期格的画布底色同样要回写（日期圆画在画布上）
        for _a, cell, day, dot in self._cells:
            cell.config(bg=surf)
            day.config(bg=surf)
            dot.config(bg=surf)
        self._draw()


# ---------- 构建修订 19：圆角卡片容器 / 圆角输入框 ----------
# 背景：美化诊断实测，主窗口 5 类「1px 直角描边卡」与 6 类圆角控件混用，边框噪音
# 是「糙感」第二大来源。本轮把 KPI / 月历 / 表格容器 / 搜索框 / 弹窗分区统一成
# 圆角 Canvas 卡，把输入框改成圆角底，圆角取值收敛到 theme.RC_*。
class RoundedCard(tk.Frame):
    """圆角卡片容器：透明底 Frame + 内部 Canvas 画圆角矩形作背景与描边。

    子控件改以 ``card.inner`` 为 parent，``inner`` 通过 ``pack(padx=radius, pady=radius)``
    向内收缩 ``radius`` 像素并把卡片撑高，避免直角子控件戳出圆角（贴边的表头 / 月历 /
    列表尤其需要）。四角露出的颜色 = 父容器底色（outer），使卡片在任意背景上都有正确的
    圆角边界。

    主题接入：构造时按 ``fill_role`` / ``border_role`` / ``outer_role`` 取色；主窗口在
    ``_apply_theme`` 末尾遍历 ``self._theme_cards`` 调 ``apply_palette(self._ui)`` 重绘
    （弹窗在构造时已是正确色，打开期间主题不变，无需重绘）。
    """

    def __init__(self, master, radius=RC_CARD, fill_role="surface", border_role="border",
                 outer_role=None, palette=None, **kw):
        self._radius = radius
        self._fill_role = fill_role
        self._border_role = border_role
        self._outer_role = outer_role
        outer = kw.pop("bg", None)
        if outer is None:
            outer = master.cget("bg")
        super().__init__(master, bg=outer, **kw)
        self._cv = tk.Canvas(self, bd=0, highlightthickness=0, bg=outer)
        self._cv.place(x=0, y=0, relwidth=1, relheight=1)
        self._pal = palette
        fill = self._resolve(fill_role)
        self.inner = tk.Frame(self, bg=fill)
        self.inner.pack(fill="both", expand=True, padx=radius, pady=radius)
        self.bind("<Configure>", self._redraw)
        self._redraw()

    def _resolve(self, role):
        if self._pal is not None and role in self._pal:
            return self._pal[role]
        try:
            return UI[role]
        except KeyError:
            return "#FFFFFF"

    def _redraw(self, event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 1 or h <= 1:
            return
        self._cv.delete("all")
        _rounded_rect(self._cv, 1.5, 1.5, w - 1.5, h - 1.5, self._radius,
                      fill=self._resolve(self._fill_role),
                      outline=self._resolve(self._border_role), width=1)

    def apply_palette(self, ui_fn):
        """主窗口主题切换时调用：按当前主题重算 fill / border / outer 并立即重绘。"""
        fill = ui_fn(self._fill_role)
        border = ui_fn(self._border_role)
        outer = ui_fn(self._outer_role) if self._outer_role else self.master.cget("bg")
        self._pal = {self._fill_role: fill, self._border_role: border,
                     (self._outer_role or "outer"): outer}
        self.configure(bg=outer)
        self._cv.configure(bg=outer)
        self.inner.configure(bg=fill)
        self._redraw()


class RoundedEntry(tk.Frame):
    """圆角输入框（构建修订 19）：透明底 Frame + 内部 Canvas 画圆角矩形背景，内嵌
    ``tk.Entry(bd=0)``。圆角语言与卡片统一（RC_WIDGET=6）。

    通过 ``__getattr__`` 把 Entry 的方法 / 属性转发到内部 Entry，使既有调用点
    （``grid`` / ``_add_placeholder`` / 保存读变量）无需改动；Frame 自身的几何 /
    布局方法（``grid`` / ``pack`` / ``place`` / ``configure`` / ``bind`` / ``cget`` /
    ``winfo_*``）保留，不转发。
    """

    HEIGHT = 32

    # Entry 专属选项：configure / config / cget 时转发给内部 Entry；其余交给 Frame。
    # 注意：不含 "bg" —— Frame 的 bg 是卡片外底色（outer），内嵌 Entry 的 bg 是 surface，
    # 两者语义不同，Entry 的 bg 在 __init__ / set_palette 里直接对 _entry 设置，不走转发。
    ENTRY_OPTS = ("textvariable", "fg", "insertbackground", "font", "state", "show",
                  "justify", "validate", "validatecommand", "invalidcommand", "width",
                  "cursor", "disabledbackground", "disabledforeground")

    def __init__(self, master, textvariable=None, width=None, palette=None, **kw):
        self._pal = palette or dict(UI)
        self._focused = False
        entry_kw = {}
        for _k in ("bg", "fg", "insertbackground", "disabledbackground",
                   "disabledforeground", "font", "cursor", "show", "state",
                   "justify", "validate", "validatecommand", "invalidcommand", "width"):
            if _k in kw:
                entry_kw[_k] = kw.pop(_k)
        if width is not None and "width" not in entry_kw:
            entry_kw["width"] = width
        super().__init__(master, height=self.HEIGHT, bg=master.cget("bg"), **kw)
        self.pack_propagate(False)
        self._cv = tk.Canvas(self, bd=0, highlightthickness=0, bg=self.cget("bg"))
        self._cv.place(x=0, y=0, relwidth=1, relheight=1)
        # font 默认 FS_BODY；调用方（如 _entry）可显式传入覆盖，避免与 entry_kw 重复传值。
        if "font" not in entry_kw:
            entry_kw["font"] = (UI_FONT, FS_BODY)
        self._entry = tk.Entry(self, bd=0, textvariable=textvariable,
                               bg=self._pal["surface"], fg=self._pal["text"],
                               insertbackground=self._pal["text"], **entry_kw)
        self._entry.place(relx=0, rely=0, relwidth=1, relheight=1,
                          x=RC_WIDGET, y=RC_WIDGET,
                          width=-2 * RC_WIDGET, height=-2 * RC_WIDGET)
        self._entry.bind("<FocusIn>", self._on_focus_in)
        self._entry.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Configure>", self._redraw)
        self._redraw()

    def _on_focus_in(self, _event):
        self._focused = True
        self._redraw()

    def _on_focus_out(self, _event):
        self._focused = False
        self._redraw()

    def _redraw(self, event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 1 or h <= 1:
            return
        self._cv.delete("all")
        col = self._pal["primary"] if self._focused else self._pal["border"]
        _rounded_rect(self._cv, 1.5, 1.5, w - 1.5, h - 1.5, RC_WIDGET,
                      fill=self._pal["surface"], outline=col, width=1)

    def set_palette(self, palette=None):
        pal = palette or self._pal
        self._pal = pal
        self._entry.configure(bg=pal["surface"], fg=pal["text"],
                              insertbackground=pal["text"])
        outer = self.master.cget("bg")
        self.configure(bg=outer)
        self._cv.configure(bg=outer)
        self._redraw()

    def configure(self, cnf=None, **kw):
        """转发 Entry 专属选项到内部 Entry；其余（如 bg 底色 / height）交给 Frame。

        支持三种调用形式：无参（返回全部配置字典）→ super；单字符串（查询单项）→
        按归属路由；字典 / 关键字（设置）→ 拆分 entry / frame 两组分别下发。"""
        if cnf is None and not kw:
            return super().configure()
        if isinstance(cnf, str):
            if cnf in self.ENTRY_OPTS:
                return self._entry.configure(cnf)
            return super().configure(cnf)
        merged = {}
        if isinstance(cnf, dict):
            merged.update(cnf)
        merged.update(kw)
        entry_kw = {k: v for k, v in merged.items() if k in self.ENTRY_OPTS}
        frame_kw = {k: v for k, v in merged.items() if k not in self.ENTRY_OPTS}
        if entry_kw:
            self._entry.configure(**entry_kw)
        if frame_kw:
            return super().configure(**frame_kw)
        return None

    config = configure

    def cget(self, key):
        if key in self.ENTRY_OPTS:
            return self._entry.cget(key)
        return super().cget(key)

    def __getattr__(self, name):
        # 仅当常规查找失败时转发到内部 Entry；Frame 自身的几何 / 布局方法不在此列。
        if name == "_entry":
            raise AttributeError(name)
        return getattr(self._entry, name)


# ---------------------------------------------------------------------------
# RoundedStepper：圆角步进器（V1.0.27 构建修订 27 / D6）
# 取代原生 ttk.Spinbox（系统方框 + 小箭头），统一到 RoundedEntry 的圆角控件语言。
# ---------------------------------------------------------------------------
class RoundedStepper(tk.Frame):
    """圆角步进器 ``[−]  值  [＋]``（构建修订 27 / D6），取代原生 ``ttk.Spinbox``。

    圆角背景与 ``RoundedEntry`` 同一套（RC_WIDGET=6）；中间为可输入 ``tk.Entry``——
    保留原 Spinbox 的键入能力（否则「每 N 单位 1..9999」「日志保留天数 0..3650」
    只能靠连点按钮，体验不可接受）。对外接口与 Spinbox 兼容：``.get()`` /
    ``.set(v)`` / ``.configure(state="normal"|"disabled")``，既有调用点无改动替换。
    """

    HEIGHT = 32
    _BTN = 26          # 左右 ± 按钮区宽度
    _PAD = 2           # 值输入区相对按钮区的额外内缩

    def __init__(self, master, variable=None, min_=0, max_=9999, step=1,
                 width=96, palette=None, font_size=None, **kw):
        self._pal = palette or dict(UI)
        self._focused = False
        self._disabled = False
        self._min = int(min_)
        self._max = int(max_)
        self._step = int(step)
        fs = font_size if font_size is not None else FS_BODY
        self._var = variable if variable is not None else tk.IntVar(value=self._min)
        super().__init__(master, width=width, height=self.HEIGHT,
                         bg=master.cget("bg"), highlightthickness=0, bd=0, **kw)
        self.pack_propagate(False)
        self._cv = tk.Canvas(self, bd=0, highlightthickness=0, bg=self.cget("bg"))
        self._cv.place(x=0, y=0, relwidth=1, relheight=1)
        ins = self._BTN + self._PAD
        self._entry = tk.Entry(self, textvariable=self._var, bd=0, relief="flat",
                               bg=self._pal["surface"], fg=self._pal["text"],
                               justify="center", insertbackground=self._pal["text"],
                               font=(UI_FONT, fs), highlightthickness=0)
        self._entry.place(x=ins, y=RC_WIDGET, relwidth=1, relheight=1,
                          width=-2 * ins, height=-2 * RC_WIDGET)
        self._entry.bind("<FocusIn>", self._on_focus_in)
        self._entry.bind("<FocusOut>", self._on_focus_out)
        self._entry.bind("<Return>", self._commit)
        self._entry.bind("<KP_Enter>", self._commit)
        self._entry.bind("<Up>", lambda e: self._nudge(1))
        self._entry.bind("<Down>", lambda e: self._nudge(-1))
        self._cv.bind("<Button-1>", self._on_click)
        self._cv.bind("<Motion>", self._on_motion)
        self._cv.bind("<Leave>", lambda e: self._cv.configure(cursor=""))
        self.bind("<Configure>", self._redraw)
        self._redraw()

    # ---------- 取值 / 设值（对外接口，兼容 Spinbox） ----------
    def get(self):
        return self._var.get()

    def set(self, value):
        self._set_value(value)

    def _value(self):
        try:
            return int(self._var.get())
        except (ValueError, TypeError, tk.TclError):
            return self._min

    def _set_value(self, value):
        try:
            v = int(value)
        except (ValueError, TypeError):
            v = self._min
        v = max(self._min, min(self._max, v))
        try:
            self._var.set(v)
        except tk.TclError:
            pass

    # ---------- 交互 ----------
    def _nudge(self, direction):
        if self._disabled:
            return
        self._set_value(self._value() + direction * self._step)

    def _commit(self, _event=None):
        self._set_value(self._value())

    def _on_click(self, event):
        if self._disabled:
            return
        w = self.winfo_width()
        if event.x <= self._BTN:
            self._nudge(-1)
        elif event.x >= w - self._BTN:
            self._nudge(1)

    def _on_motion(self, event):
        w = self.winfo_width()
        over = (not self._disabled) and (event.x <= self._BTN or event.x >= w - self._BTN)
        self._cv.configure(cursor="hand2" if over else "")

    def _on_focus_in(self, _event):
        self._focused = True
        self._redraw()

    def _on_focus_out(self, _event):
        self._focused = False
        self._commit()
        self._redraw()

    # ---------- 重绘 ----------
    def _redraw(self, _event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 1 or h <= 1:
            return
        cv = self._cv
        cv.delete("all")
        col = self._pal["primary"] if self._focused else self._pal["border"]
        _rounded_rect(cv, 1.5, 1.5, w - 1.5, h - 1.5, RC_WIDGET,
                      fill=self._pal["surface"], outline=col, width=1)
        fg = self._pal["text3"] if self._disabled else self._pal["text_sub"]
        cv.create_text(self._BTN / 2 + 1, h / 2, text="−", fill=fg,
                       font=(UI_FONT, FS_BODY, "bold"))
        cv.create_text(w - self._BTN / 2 - 1, h / 2, text="＋", fill=fg,
                       font=(UI_FONT, FS_BODY, "bold"))

    # ---------- state（兼容 ttk.Spinbox 的 configure(state=...)） ----------
    def _set_state(self, state):
        self._disabled = (state == "disabled")
        try:
            self._entry.configure(state="disabled" if self._disabled else "normal")
        except tk.TclError:
            pass
        self._redraw()

    def configure(self, cnf=None, **kw):
        state = kw.pop("state", None)
        if isinstance(cnf, dict) and "state" in cnf:
            state = cnf.pop("state")
        if state is not None:
            self._set_state(state)
        if cnf is None and not kw:
            return super().configure() if state is None else None
        return super().configure(cnf, **kw)

    config = configure

    def set_palette(self, palette=None):
        self._pal = palette or self._pal
        self._entry.configure(bg=self._pal["surface"], fg=self._pal["text"],
                              insertbackground=self._pal["text"])
        self._redraw()
