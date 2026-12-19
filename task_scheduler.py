#!/usr/bin/env python3
"""
WinTask - Windows 定时计划任务工具
基于 Python + tkinter 开发，可打包为单文件 EXE。
"""

import calendar as _cal
import copy
import ctypes
import json
import os
import platform
import re
import queue  # V1.0.58 修订 63：托盘回调跨线程通信（后台线程 put，主线程 after 轮询）
import shutil
import smtplib  # noqa: F401  (重导出供测试 ts.smtplib)
import socket
import ssl  # noqa: F401  (重导出供测试 ts.ssl)
import sys
import threading
import time
import traceback  # 修订 69：threading.excepthook 格式化后台线程异常堆栈
import tkinter as tk
import zlib

try:
    import winreg
except ImportError:
    winreg = None  # type: ignore[assignment]  # 非 Windows 无注册表，开机自启相关函数静默降级
from datetime import date, datetime, timedelta
from tkinter import filedialog, font, messagebox, simpledialog, ttk

# PIL 用于托盘图标与 GIF 头像动画
try:
    from PIL import Image, ImageDraw, ImageSequence, ImageTk
    HAS_PIL = True
except ImportError:
    HAS_PIL = False
    Image = ImageDraw = ImageTk = ImageSequence = None  # type: ignore[assignment]

# 尝试加载托盘图标；如果失败则最小化到任务栏
try:
    import pystray
    HAS_PYSTRAY = HAS_PIL
except ImportError:
    HAS_PYSTRAY = False

# ---------------------------------------------------------------------------
# 模块化拆分（V1.0.24）：将纯逻辑层从单文件巨模块中拆出，降低耦合与维护成本。
#   theme.py        界面主题/列布局常量 + 圆角矩形绘制
#   scheduler_core.py 纯调度内核（compute_next_scheduled / is_due_now / matches_on_date）
#   notifier.py     SMTP 邮件通知器 + 地址解析 + DPAPI 密码保护
#   widgets.py      自定义开关/胶囊组件
#   executor.py     后台调度执行线程
# 以下导入并「重导出」，保证既有测试 from task_scheduler import (...) 仍可用。
# ---------------------------------------------------------------------------
from executor import TaskExecutor
from notifier import (  # noqa: F401  (重导出供测试)
    EmailNotifier,
    _split_addresses,
    build_daily_report,
    build_host_info,
    explain_exit_code,
    format_exit_code,
    local_ip_for,
    protect_email_password,
    resolve_host_label,
    unprotect_email_password_safe,
)
from scheduler_core import (  # noqa: F401  (重导出供测试)
    _aligned_time,
    compute_next_scheduled,
    is_due_now,
    matches_on_date,
    validate_task,
    set_holiday_calendar,
    parse_holiday_calendar,
)
from theme import (  # noqa: F401  (重导出供测试)
    ACTION_STYLE,
    FS_BODY,
    FS_BRAND,
    FS_HINT,
    FS_KPI_INLINE,
    FS_METRIC,
    FS_SECTION,
    FS_TITLE,
    INTERVAL_LABEL_TO_KEY,
    INTERVAL_UNIT_LABELS,
    INTERVAL_UNITS,
    UI,
    UI_FONT,
    WEEKDAYS,
)
from widgets import (
    ACTION_ICON,
    BigClock,
    Dropdown,
    IconCanvas,
    MiniCalendar,
    RoundedButton,
    RoundedCard,
    RoundedChip,
    RoundedEntry,
    RoundedStepper,
    TimeField,
    ToggleSwitch,
    WeekdayChips,
)


def _default_time_str(now=None) -> str:
    """「时间」字段的默认值：严格晚于当前的下一个整点（整点 = HH:00）。

    构建修订 17 之前默认写死 `08:00`，当天较晚新建「仅一次」会被判定为已命中而立即执行。
    构建修订 17 改为「下一个 5 分钟刻度」，但仍可能落在几分钟内 → 用户什么都不填就保存、
    任务几分钟后真的触发（尤其关机/重启类不可逆动作）。改为「下一个整点」后：当前 13:24
    → 14:00，总落在未来且天然留出缓冲，不会再出现「刚建即跑」。

    取法：秒/微秒归零、分钟置 0 后加 1 小时；跨日（23:xx）则夹到当天最后一刻 23:59
    （与历史 23:59 夹取同源，属已知残余边界）。
    """
    base = now or datetime.now()
    nxt = base.replace(second=0, microsecond=0, minute=0) + timedelta(hours=1)
    if nxt.date() != base.date():
        return "23:59"
    return nxt.strftime("%H:%M")


# 危险动作：保存前须二次确认（关机/重启不可逆）。UI 已注释禁用新建入口，
# 此常量仅用于既有 关机/重启 任务编辑/保存时的兜底确认。
DANGEROUS_ACTIONS = ("关机", "重启")

APP_NAME = "WinTask"


def _get_base_dir() -> str:
    """获取程序根目录。打包为单文件 EXE 时取 EXE 同级目录；开发态取脚本目录。"""
    if getattr(sys, 'frozen', False):
        # PyInstaller 生成的 EXE
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _resource_path(filename: str) -> str:
    """获取打包资源路径。PyInstaller 单文件 EXE 时从临时目录取；否则取程序根目录。"""
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, filename)
    return os.path.join(BASE_DIR, filename)


def _set_window_icon(win) -> None:
    """设置窗口/任务栏图标（Windows 使用 .ico）。失败静默，绝不影响启动。

    修订 68（V1.0.62）：去掉 default=——它只设 Tk 默认图标、不向已建窗口发
    WM_SETICON，真机任务栏/标题栏可能拿到 0（显示默认羽毛图标）。改为直接
    iconbitmap(ico) 立即作用于当前窗口。
    """
    ico = _resource_path("WinTask.ico")
    if not os.path.exists(ico):
        return
    try:
        win.iconbitmap(ico)
    except Exception:
        pass


def _install_toplevel_icon_hook() -> None:
    """让之后创建的所有 Toplevel 弹窗自动设图标（修订 68）。

    原实现只有主窗调 _set_window_icon，设置/日志/编辑等对话框仍是 Tk 默认
    羽毛图标。这里幂等地 patch Toplevel.__init__，每个新弹窗创建后立即设
    同一 ico；失败静默。只在首次调用生效。
    """
    if getattr(_install_toplevel_icon_hook, "_done", False):
        return
    _install_toplevel_icon_hook._done = True
    try:
        ico = _resource_path("WinTask.ico")
        if not ico or not os.path.exists(ico):
            return
        _orig_init = tk.Toplevel.__init__

        def _patched_init(self, *args, **kwargs):
            _orig_init(self, *args, **kwargs)
            try:
                self.iconbitmap(ico)
            except Exception:
                pass

        tk.Toplevel.__init__ = _patched_init
    except Exception:
        pass


def _hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple:
    """'#RRGGBB' / '#RGB' -> (r, g, b, alpha)，供 Pillow 合成使用。

    V1.0.27 修订 4：从 _AnimatedGifLabel 提为模块级函数，侧栏 logo 合成复用。
    """
    hex_color = hex_color.lstrip("#")
    if len(hex_color) == 3:
        hex_color = "".join(c * 2 for c in hex_color)
    return tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4)) + (alpha,)


# 目录结构（V1.0.9 起）：
#   <根目录>/config/scheduler_config.json   配置文件
#   <根目录>/logs/YYMMDD.log                按天滚动的执行日志
BASE_DIR = _get_base_dir()
CONFIG_DIR = os.path.join(BASE_DIR, "config")
LOG_DIR = os.path.join(BASE_DIR, "logs")
CONFIG_FILE = os.path.join(CONFIG_DIR, "scheduler_config.json")
# V1.0.19：运行历史文件与保留策略（每任务最近 50 条、全局最多 3000 条）
HISTORY_FILE = os.path.join(CONFIG_DIR, "history.json")
HISTORY_PER_TASK = 50
HISTORY_MAX = 3000


def _ensure_base_dirs():
    """确保 config/ 与 logs/ 目录存在（首次运行时创建）。"""
    os.makedirs(CONFIG_DIR, exist_ok=True)
    os.makedirs(LOG_DIR, exist_ok=True)


def _migrate_legacy_files():
    """V1.0.9 之前的版本：配置文件在根目录 scheduler_config.json、日志在根目录
    execution_log.txt。升级时自动迁移到 config/ 与 logs/，避免旧数据丢失；
    旧日志保留为 logs/execution_log.txt（含旧格式名，不会被按天规则误删）。"""
    old_cfg = os.path.join(BASE_DIR, "scheduler_config.json")
    if os.path.exists(old_cfg) and not os.path.exists(CONFIG_FILE):
        _ensure_base_dirs()
        try:
            shutil.move(old_cfg, CONFIG_FILE)
        except OSError:
            pass
    # 更名迁移（V1.0.46）：项目由 WinScheduler 更名为 WinTask，运行时目录由
    # WinScheduler/ 变为 WinTask/。若新目录尚无配置，但同级/父级旧 WinScheduler*
    # 目录（含其内嵌的 onedir 包目录）存在配置，则一次性复制过来，避免用户的历史
    # 定时任务在升级后“消失”。仅复制，不删除旧配置（用户可自行清理旧目录）。
    if not os.path.exists(CONFIG_FILE):
        _parent = os.path.dirname(BASE_DIR)
        _candidates = []
        if os.path.isdir(_parent):
            for _name in os.listdir(_parent):
                _full = os.path.join(_parent, _name)
                if os.path.isdir(_full) and _name.lower().startswith("winscheduler"):
                    _candidates.append(_full)
                    _nested = os.path.join(_full, "WinScheduler")
                    if os.path.isdir(_nested):
                        _candidates.append(_nested)
        for _d in _candidates:
            for _rel in ("config/scheduler_config.json", "scheduler_config.json"):
                _src = os.path.join(_d, _rel)
                if os.path.exists(_src):
                    _ensure_base_dirs()
                    try:
                        shutil.copy2(_src, CONFIG_FILE)
                    except OSError:
                        pass
                    if os.path.exists(CONFIG_FILE):
                        break
            if os.path.exists(CONFIG_FILE):
                break
        # 运行历史一并迁移（若存在且新目录尚未有）
        if os.path.exists(CONFIG_FILE) and not os.path.exists(HISTORY_FILE):
            for _d in _candidates:
                _src = os.path.join(_d, "config", "history.json")
                if os.path.exists(_src):
                    try:
                        shutil.copy2(_src, HISTORY_FILE)
                    except OSError:
                        pass
                    break
    old_log = os.path.join(BASE_DIR, "execution_log.txt")
    if os.path.exists(old_log):
        _ensure_base_dirs()
        dest = os.path.join(LOG_DIR, "execution_log.txt")
        if not os.path.exists(dest):
            try:
                shutil.move(old_log, dest)
            except OSError:
                pass


# 版本号（V1.0.14 起集中定义；界面主题常量见 theme.py）
APP_VERSION = "V1.0.64"
# V1.0.51 修订 56：标题栏与「单实例寻窗」共用同一份标题串（单一来源，
# 避免两处硬编码分叉）。版本号由 APP_VERSION 推导，以后升版只改 APP_VERSION。
APP_VERSION_DISPLAY = APP_VERSION.replace("V", "v") if APP_VERSION.startswith("V") else APP_VERSION
MAIN_WINDOW_TITLE = f"{APP_NAME} {APP_VERSION_DISPLAY} - Windows 定时任务工具"
# 修订 56：页头版本徽标配色（暖灰底 / 暖灰字），浅暗各一套。
# 不进 theme.py 令牌表——只有这一处用，且避免动令牌守卫测试；主题切换时显式回写 bg+fg。
VERSION_BADGE_COLORS = {
    "light": ("#FAEEDA", "#854F0B"),
    "dark": ("#3B2A12", "#FAC775"),
}


def _default_daily_report() -> dict:
    """每日报告默认配置（V1.0.61 修订 67）。默认关闭，升级后行为不变。"""
    return {
        "enabled": False,
        "send_time": "17:00",
        "weekdays": [0, 1, 2, 3, 4],  # 0=周一 … 6=周日；默认工作日
        "only_on_error": False,
        "include_csv": True,
        "sections": {"tasks": True, "failures": True, "restarts": True,
                     "memory": False, "process": False},
    }


# ---------------------------------------------------------------------------
# 单实例互斥（V1.0.10）
# 通过 Win32 CreateMutex 命名互斥体保证同一时间只有一个实例运行；
# 第二实例尝试激活已运行窗口（含最小化到托盘 withdraw 的情况）后自动退出。
# 非 Windows 平台（如开发态跨平台调试）下自动放行，保证至少能启动。
# ---------------------------------------------------------------------------
# 命名互斥体：使用固定 GUID 风格名称，避免与其他程序冲突。
MUTEX_NAME = "Local\\WinTask_SingleInstance_7B2F9E1A-4C3D-4A8B-9E2F-1C5D6A7B8E90"
# 本地 IPC 端口：由互斥体名称派生的稳定高位端口，用于『显示窗口』信号，
# 覆盖主窗口被 withdraw 到托盘时 ShowWindow 无法直接唤出的场景。
IPC_PORT = 49152 + (zlib.crc32(MUTEX_NAME.encode("utf-8")) % 1024)

_mutex_handle = None  # 模块级保存，确保进程存活期间互斥体不被释放


def _platform_has_win32() -> bool:
    return sys.platform == "win32" and hasattr(ctypes, "windll")


# ---------- 开机自启（Windows 注册表 Run 键） ----------
AUTOSTART_REGKEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def set_autostart(enabled: bool) -> bool:
    """在 Windows 下写入/删除『开机自启』注册表项（HKCU\\...\\Run 的 APP_NAME）。

    非 Windows 或注册表不可用时静默返回 False。返回操作是否成功。
    """
    if winreg is None:
        return False
    cmd = f'"{sys.executable}"'
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, AUTOSTART_REGKEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError as e:
        _log_error(f"设置开机自启失败: {e}")
        return False


def get_autostart() -> bool:
    """当前是否已配置开机自启（Windows 注册表项存在且非空）。

    非 Windows 平台一律返回 False。
    """
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, AUTOSTART_REGKEY, 0, winreg.KEY_QUERY_VALUE
        ) as key:
            val, _ = winreg.QueryValueEx(key, APP_NAME)
        return bool(val)
    except (FileNotFoundError, OSError):
        return False


def create_single_instance_mutex():
    """创建命名互斥体。

    返回 (is_first, handle)：
      is_first=True  -> 本进程是首个实例，handle 由 release_single_instance_mutex 释放；
      is_first=False -> 已有实例在运行，第二实例应激活并退出；
    非 Windows 平台或创建失败一律返回 (True, None)，保证程序至少能启动。
    """
    global _mutex_handle
    if not _platform_has_win32():
        return True, None
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        return True, None
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return False, None
    _mutex_handle = handle
    return True, handle


def release_single_instance_mutex():
    global _mutex_handle
    if _mutex_handle:
        try:
            ctypes.windll.kernel32.CloseHandle(_mutex_handle)
        except Exception:
            pass
        _mutex_handle = None


def _find_main_window():
    """枚举顶层窗口，返回主窗口 HWND，找不到返回 0。

    修订 56：标题栏已带版本号（MAIN_WINDOW_TITLE），故由原来的「精确相等」
    改为 **startswith(MAIN_WINDOW_TITLE)** 前缀匹配——这样升版时标题串变化
    不会让单实例唤起 / 托盘恢复静默失效。前缀取完整标题（含「- Windows
    定时任务工具」），仍足够独特，不会误命中资源管理器里以 WinTask 开头的目录窗口。
    """
    if not _platform_has_win32():
        return 0
    user32 = ctypes.windll.user32
    target = MAIN_WINDOW_TITLE
    found = []

    def enum_proc(hwnd, lparam):
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        if buf.value.startswith(target):
            found.append(hwnd)
            return False  # 找到即停止枚举
        return True

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
    user32.EnumWindows(WNDENUMPROC(enum_proc), 0)
    return found[0] if found else 0


def _bring_window_to_front(hwnd):
    """恢复（若最小化）并置前；跨进程时用 AttachThreadInput 提高置前成功率。"""
    if not hwnd or not _platform_has_win32():
        return
    user32 = ctypes.windll.user32
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    try:
        fg = user32.GetForegroundWindow()
        if fg:
            cur_tid = user32.GetWindowThreadProcessId(hwnd, None)
            fg_tid = user32.GetWindowThreadProcessId(fg, None)
            if cur_tid and fg_tid and cur_tid != fg_tid:
                user32.AttachThreadInput(fg_tid, cur_tid, True)
                user32.SetForegroundWindow(hwnd)
                user32.AttachThreadInput(fg_tid, cur_tid, False)
                return
    except Exception:
        pass
    user32.SetForegroundWindow(hwnd)


def ipc_signal_show():
    """向已运行实例发送『显示窗口』信号（覆盖最小化到托盘 withdraw 的情况）。失败静默。"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1.0)
            s.connect(("127.0.0.1", IPC_PORT))
            s.sendall(b"SHOW\n")
    except Exception:
        pass


def activate_existing_instance():
    """第二实例：尝试让已运行实例显示并置前，随后由调用方退出。"""
    ipc_signal_show()  # 适用于托盘隐藏场景
    hwnd = _find_main_window()
    if hwnd:
        _bring_window_to_front(hwnd)


# ---------------------------------------------------------------------------
def _log_error(msg: str):
    """P0-1：把内部异常（历史/配置写盘失败等）落到 logs/errors.log 并输出到 stderr，
    避免被静默吞掉导致历史/配置悄悄丢失且无任何提示。

    自身写盘失败也绝不抛出，保证调用方不受影响。
    """
    try:
        line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n"
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(os.path.join(LOG_DIR, "errors.log"), "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass
    print(f"[WinTask 错误] {msg}", file=sys.stderr)


def _install_thread_excepthook() -> None:
    """安装全局后台线程异常钩子（修订 69 / V1.0.63）。

    onedir 的 --windowed 程序没有控制台，未捕获的子线程异常默认只往 stderr
    打、谁也看不见，表现为「IPC/托盘/执行器回调某功能突然不工作、日志里也没
    线索」。这里把异常类型/消息/堆栈写进 errors.log（复用 _log_error），供事后
    排查。幂等：重复安装不会叠加。
    """
    def _hook(args):
        try:
            name = getattr(getattr(args, "thread", None), "name", "?")
            tb = "".join(traceback.format_exception(
                args.exc_type, args.exc_value, args.exc_traceback))
            _log_error(f"后台线程未捕获异常 [{name}]: {tb.strip()}")
        except Exception:
            pass

    try:
        threading.excepthook = _hook
    except Exception:
        pass


# ---------- 专业日志器（V1.0.27 构建修订 12） ----------
class AppLogger:
    """线程安全、按天滚动的结构化日志器。

    日志按天写入 ``logs/YYMMDD.log``（与「执行日志查看器」共用，受保留期清理约束）。
    单行格式：``[YYYY-MM-DD HH:MM:SS.mmm] [LEVEL] [Component] 消息``。

    级别（数值越大越严重，低于 ``min_level`` 的行不落盘）：
      DEBUG(10) < INFO(20) < WARN(30) < ERROR(40)

    写盘失败绝不抛出：降级写入 ``logs/errors.log`` 并输出 stderr，避免影响主流程。
    """

    LEVELS = {"DEBUG": 10, "INFO": 20, "WARN": 30, "ERROR": 40}

    def __init__(self, log_dir: str, min_level: str = "INFO"):
        self.log_dir = log_dir
        try:
            self._min = self.LEVELS[str(min_level).upper()]
        except (KeyError, AttributeError):
            self._min = 20
        self._lock = threading.Lock()
        self._cache_date = ""
        self._cache_path = ""

    def _resolve_path(self, now: datetime) -> str:
        d = now.strftime("%y%m%d")
        if d != self._cache_date:
            self._cache_date = d
            self._cache_path = os.path.join(self.log_dir, d + ".log")
        return self._cache_path

    def _write(self, level: str, component: str, message: str,
               now: datetime | None = None):
        lvl = self.LEVELS.get(str(level).upper(), 20)
        if lvl < self._min:
            return
        now = now or datetime.now()
        ts = now.strftime("%Y-%m-%d %H:%M:%S") + f".{now.microsecond // 1000:03d}"
        line = f"[{ts}] [{level.upper()}] [{component}] {message}\n"
        try:
            with self._lock:
                os.makedirs(self.log_dir, exist_ok=True)
                with open(self._resolve_path(now), "a", encoding="utf-8") as f:
                    f.write(line)
        except Exception as e:  # 写盘失败：降级到 errors.log + stderr
            try:
                _log_error(f"日志写盘失败({component}/{level}): {e}")
            except Exception:
                pass

    def log(self, level: str, component: str, message: str):
        self._write(level, component, message)

    def debug(self, component: str, message: str):
        self._write("DEBUG", component, message)

    def info(self, component: str, message: str):
        self._write("INFO", component, message)

    def warning(self, component: str, message: str):
        self._write("WARN", component, message)

    def error(self, component: str, message: str):
        self._write("ERROR", component, message)

    def startup(self, **fields):
        info = " | ".join(f"{k}={v}" for k, v in fields.items())
        self._write("INFO", "App", f"WinTask 启动 | {info}")

    def shutdown(self, runtime: str | None = None, reason: str | None = None, **fields):
        """写退出日志。修订 70：新增 reason（退出方式），便于追溯"日志里为何没退出记录"。"""
        extra = " | ".join(f"{k}={v}" for k, v in fields.items())
        msg = "WinTask 退出"
        if runtime:
            msg += f" | 运行时长={runtime}"
        if reason:
            msg += f" | 退出方式={reason}"
        if extra:
            msg += f" | {extra}"
        self._write("INFO", "App", msg)


def _log_format_seconds(seconds: float) -> str:
    """把秒数格式化成人类可读的运行时长（如 1h02m05s / 45s）。"""
    try:
        s = int(seconds)
    except (TypeError, ValueError):
        return "未知"
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h}h{m:02d}m{sec:02d}s"
    if m:
        return f"{m}m{sec:02d}s"
    return f"{sec}s"


def _fmt_duration_min(seconds: float) -> str:
    """把秒数格式化为「天/时/分」粒度的人类可读时长（不含秒，呼应需求「不要到秒」）。"""
    try:
        s = int(round(seconds))
    except (TypeError, ValueError):
        return "未知"
    if s < 60:
        return "不到1分钟"
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    m, _ = divmod(rem, 60)
    parts = []
    if d:
        parts.append(f"{d}天")
    if h or d:
        parts.append(f"{h}时")
    if m or not (d or h):
        parts.append(f"{m}分")
    return "".join(parts) or "0分"


# 修订 53：Windows 开机时刻（GetTickCount64 不含睡眠，符合「已开机」标准语义）。
try:
    _GET_TICK = ctypes.windll.kernel32.GetTickCount64
except Exception:
    _GET_TICK = None


def _system_boot_time():
    """返回系统开机时刻（不含睡眠）；不可用则返回 None。"""
    if _GET_TICK is None:
        return None
    try:
        ms = _GET_TICK()
        return datetime.now() - timedelta(milliseconds=ms)
    except Exception:
        return None


def _atomic_write_json(path: str, payload: dict, backup_count: int = 3):
    """原子写 JSON 配置，并在写入前滚动备份现有文件。

    备份命名：path.bak（最新）、path.bak.1、path.bak.2（最旧），共 backup_count 份。
    写入失败时主文件保持原样，不会出现半截文件。
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    # P0-3：backup_count=0 时不产生任何备份（运行历史高频写盘用，避免每次 3 份拷贝）；
    # 仅配置落盘（backup_count=3）保留滚动备份以抗写盘中断。
    if os.path.exists(path) and backup_count > 0:
        for i in range(backup_count - 1, 0, -1):
            older = f"{path}.bak.{i}"
            newer = f"{path}.bak.{i - 1}" if i > 1 else f"{path}.bak"
            if os.path.exists(newer):
                if os.path.exists(older):
                    os.remove(older)
                os.replace(newer, older)
        if os.path.exists(f"{path}.bak"):
            os.remove(f"{path}.bak")
        shutil.copy2(path, f"{path}.bak")
    os.replace(tmp, path)


def _restore_config_from_backup(path: str):
    """主配置损坏时从备份恢复：按 .bak -> .bak.1 -> .bak.2 顺序，返回可用 payload 并回写主文件。

    备份也全部损坏时返回 None（由调用方提示错误）。
    """
    for suffix in ("", ".1", ".2"):
        bak = f"{path}.bak{suffix}"
        if not os.path.exists(bak):
            continue
        try:
            with open(bak, encoding="utf-8") as f:
                payload = json.load(f)
            if isinstance(payload, dict) and isinstance(payload.get("tasks", []), list):
                _atomic_write_json(path, payload, backup_count=3)
                return payload
        except Exception:
            continue
    return None


# ---------------------------------------------------------------
# 导出 / 导入配置：文件名与目录规则（V1.0.27 构建修订 10）
# ---------------------------------------------------------------
HOST_ID_ENV = "WINTASK_HOST_ID"   # 与「主机标识」设计的环境变量保持同名
HOST_ID_FALLBACK = "host"
HOST_ID_MAX_LEN = 24                   # 文件名中主机段的最大字符数
EXPORT_SUBDIR = "export"               # 程序运行目录下的默认导出子目录（V1.0.52 修订 57：由中文「导出」改名英文 export，便于脚本按路径抓取）

_ILLEGAL_FILENAME_CHARS = '\\/:*?"<>|'
_WIN_RESERVED_NAMES = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)

# 导出范围（三档，供导出对话框与 _export_config 共用）
EXPORT_SCOPE_TASKS = "tasks"          # 仅任务
EXPORT_SCOPE_SETTINGS = "settings"    # 任务 + 应用设置（不含邮件配置）
EXPORT_SCOPE_ALL = "all"              # 任务 + 应用设置 + 邮件配置

# 导出文件的结构版本。导入时若文件里的值大于本常量，说明文件来自更新版本的程序，
# 直接中止而不是半解析，避免把不认识的字段当成缺失值处理。
EXPORT_SCHEMA_VERSION = 1

# 导出时不写入、导入时也绝不覆盖的「机器属性」：它们是这台机器的属性而非这套
# 任务的配置。若被文件里的值覆盖，A 机配置分发到 B 机后 B 机就会变成 A 机的
# 名字，开机自启与目录记忆同理。
# 真正「仅本机」、永不随配置导出的键。注意 host_id/host_note 自构建修订 14 起
# 改为「随导出携带、导入默认不覆盖」（换机迁移场景需要），故不在此列。
MACHINE_LOCAL_SETTING_KEYS = ("autostart", "last_export_dir", "last_import_dir")

# 「不随配置走」的完整口径（导出 / 导入共用这一份，两边不再各写一张白名单）：
#   1) MACHINE_LOCAL_SETTING_KEYS —— 本机属性（开机自启 / 上次导出、导入目录）
#   2) "email"                   —— 邮件配置按导出范围（scope）与密码策略单独处理
#   3) "_" 前缀键                —— 内部运行态，不是用户设置
# 修订 54：此前导出端硬编码 4 项、导入端硬编码 2 项，于是节假日日历
# （settings["holidays"]）、调休工作日、回溯补跑天数、分组等设置
# 「导出文件里没有、导进来也不生效」——这就是本次报障的根因。
SETTINGS_NOT_TRAVELING_KEYS = ("email",) + MACHINE_LOCAL_SETTING_KEYS

# 导入端还需单独排除的两个键：主机标识有独立的「同时导入主机标识」勾选项
# （默认不勾 = 保留本机标识，避免 A 机配置分发到 B 机后两台同名），
# 因此不能混在「应用设置」的通吃合并里一起写进去。
SETTINGS_IMPORT_OPT_IN_KEYS = ("host_id", "host_note")


def settings_for_export(settings) -> dict:
    """挑出应随配置文件导出 / 导入的应用设置（口径见 SETTINGS_NOT_TRAVELING_KEYS）。

    这里刻意用「排除法」而不是白名单：以后新增设置项会自动随配置走，不会重演
    「加了设置、忘了加白名单」的漏项——修订 54 的节假日日历就是这么漏掉的。
    """
    out = {}
    if not isinstance(settings, dict):
        return out
    for key, value in settings.items():
        if not isinstance(key, str) or key.startswith("_"):
            continue
        if key in SETTINGS_NOT_TRAVELING_KEYS:
            continue
        out[key] = value
    return out


def _sanitize_filename_part(text, max_len: int = HOST_ID_MAX_LEN) -> str:
    """把任意文本清洗成可安全用作 Windows 文件名单段的字符串。

    主机标识是用户可填的自由文本，不洗会有两类后果：含 ``\\ / : * ? " < > |``
    时「另存为」直接报错；恰好等于 ``CON`` / ``NUL`` / ``COM1`` 等保留设备名时
    无法创建文件；以点或空格结尾同样会被 Windows 拒绝。
    """
    s = str(text or "").strip()
    out = []
    for ch in s:
        if ch in _ILLEGAL_FILENAME_CHARS or ord(ch) < 32 or ord(ch) == 127:
            out.append("-")
        else:
            out.append(ch)
    s = "".join(out)
    while "--" in s:
        s = s.replace("--", "-")
    # 连首尾的下划线一并去掉：文件名字段之间用下划线拼接，残留会看起来像空段
    s = s.strip(" .-_")
    if len(s) > max_len:
        s = s[:max_len].rstrip(" .-_")
    if s.upper() in _WIN_RESERVED_NAMES:
        s = f"{s}-{HOST_ID_FALLBACK}"
    return s or HOST_ID_FALLBACK


def _resolve_host_id(settings=None) -> str:
    """主机标识三级取值：环境变量 > 配置 host_id > 真实主机名 > 'host'。

    末级兜底保证文件名里永不出现空段（``WinTask_配置__2026-09-17_...``）。
    """
    try:
        env = os.environ.get(HOST_ID_ENV, "").strip()
    except Exception:
        env = ""
    if env:
        return env
    if isinstance(settings, dict):
        cfg = str(settings.get("host_id") or "").strip()
        if cfg:
            return cfg
    try:
        name = socket.gethostname().strip()
    except Exception:
        name = ""
    return name or HOST_ID_FALLBACK


def _export_filename_parts(settings=None, kind: str = "配置"):
    """返回 ``(完整文件名, [(文本, 语义键), ...])``。

    预览与实际写盘共用这一个函数，保证「界面上看到的文件名 == 保存下来的文件名」
    —— 分段解析字符串会在主机标识自身含下划线时切错段，所以直接按段构造再拼接。
    """
    host = _sanitize_filename_part(_resolve_host_id(settings))
    prefix = f"{APP_NAME}_{kind}_"
    stamp = "_" + datetime.now().strftime("%Y-%m-%d_%H%M%S")
    ext = ".json"
    full = f"{prefix}{host}{stamp}{ext}"
    return full, [(prefix, "text_sub"), (host, "accent2"), (stamp, "primary"), (ext, "text3")]


def _default_export_filename(settings=None, kind: str = "配置") -> str:
    """默认导出文件名：``{APP_NAME}_{类型}_{主机标识}_{YYYY-MM-DD}_{HHMMSS}.json``

    日期用连字符全格式而非日志那套 ``%y%m%d``：日志是程序内部文件、无人阅读，
    导出文件要发邮件给人看，可读性优先。时刻精确到秒，因为多机部署时同一分钟
    内会连导数台机器的配置，到分必然撞名，系统加 ``(1)`` 后无法判断新旧。
    """
    return _export_filename_parts(settings, kind)[0]


def _documents_dir() -> str:
    """「我的文档」目录；取不到时回落用户主目录，再取不到返回空串。"""
    try:
        home = os.path.expanduser("~")
        cand = os.path.join(home, "Documents")
        if os.path.isdir(cand):
            return cand
        if os.path.isdir(home):
            return home
    except Exception:
        pass
    return ""


def _export_default_dir() -> str:
    """导出 / 导入的默认目录：``<程序运行目录>/export``（不存在则创建）。

    为什么不直接用「我的文档」：这套程序要铺到多台服务器上，导出物是**给运维取走的**
    交接件，放在程序目录下的固定子目录里既好找、也能被脚本按路径直接抓取；
    而「我的文档」在不同账号/机器上位置各异，反而难定位。

    V1.0.52 修订 57：子目录名由中文「导出」改为英文 ``export``——跨机器/脚本按
    路径抓取时不用处理中文路径编码；老的「导出」文件夹不删、不影响历史文件。

    目录建不出来时（例如装在只读的 Program Files 下）逐级回落，绝不因此让导出失败。
    """
    cand = os.path.join(BASE_DIR, EXPORT_SUBDIR)
    try:
        os.makedirs(cand, exist_ok=True)
        if os.path.isdir(cand):
            return cand
    except Exception:
        pass
    if os.path.isdir(BASE_DIR):
        return BASE_DIR
    return _documents_dir() or BASE_DIR


def add_placeholder(entry, ui_fn, text, var=None):
    """给输入框加占位提示（灰色，聚焦清空，失焦空则恢复）。

    构建修订 19：重写为「变量安全」——占位期间把输入框的 textvariable 解绑到一个
    独立的占位变量，业务 textvariable 全程保持为空（直到用户真正输入），彻底消除
    此前直接 insert 提示语导致弹窗把提示语当成任务名存盘的污染隐患。搜索框
    （无 textvariable）沿用 ``_ph_on`` 标记供空态识别。

    提取为模块级函数，供主窗口（SchedulerApp）与所有对话框（ThemedDialog 子类）
    共用；ui_fn 是主题取色器（self._ui），var 是业务 textvariable 对象（显式传入
    才能拿到对象引用——``cget("textvariable")`` 只返回 Tcl 变量名字符串，无法 .get()，
    故绑定了变量的输入框必须显式传 var）。聚焦事件绑到真正接收焦点的内嵌 Entry
    （RoundedEntry 是 Frame 子类，Frame 自身的 bind 捕获不到子控件焦点）。
    """
    real_var = var
    if real_var is None:
        # 无显式 var：主窗口搜索框这类纯 Entry（无 textvariable）走此分支，
        # 新建占位变量承载显示；搜索框始终从空态进入，不会命中「已有值」分支。
        name = entry.cget("textvariable")
        if not name:
            real_var = tk.StringVar()
            entry.configure(textvariable=real_var)
        else:
            # 极端兜底：绑定了变量却没传 var，用 entry.get() 读当前值判断。
            real_var = tk.StringVar(value=entry.get())
            if real_var.get():
                entry.config(fg=ui_fn("text"))
                entry._ph_on = False
                return
            entry.configure(textvariable=real_var)
    if real_var.get():
        # 已有值（编辑任务载入）：不显示占位，直接绑定业务变量显示真实值
        entry.configure(textvariable=real_var)
        entry.config(fg=ui_fn("text"))
        entry._ph_on = False
        return
    ph_var = tk.StringVar(value=text)
    entry.configure(textvariable=ph_var)
    entry.config(fg=ui_fn("text3"))
    entry._ph_text = text
    entry._ph_on = True

    def on_in(_e):
        if entry._ph_on:
            entry.configure(textvariable=real_var)
            real_var.set("")
            entry.config(fg=ui_fn("text"))
            entry._ph_on = False
            try:
                entry.icursor(0)
            except tk.TclError:
                pass

    def on_out(_e):
        if real_var.get() == "":
            entry.configure(textvariable=ph_var)
            entry.config(fg=ui_fn("text3"))
            entry._ph_on = True

    bind_target = getattr(entry, "_entry", entry)
    bind_target.bind("<FocusIn>", on_in)
    bind_target.bind("<FocusOut>", on_out)


def attach_tooltip(owner, widget, text: str):
    """给任意 widget 绑定轻量 tooltip（顶层无边框窗口，悬停显示）。

    修订 52 修复：原先 `_set_tooltip` 只定义在 `SchedulerApp` 上，编辑弹窗
    `TaskEditDialog`（继承 `ThemedDialog`）里调用它会抛 `AttributeError`，导致
    `_build_ui` 中途中断、弹窗只渲染出前几段（「显示不完整」）。
    改为模块级实现，由 `ThemedDialog`（所有弹窗）与 `SchedulerApp` 共同委托，
    从此不再出现「方法只在一处定义、另一处调用即崩」的错配。
    `owner` 需提供 `_ui(key)` 取色方法。
    """
    tw = [None]

    def on_enter(_e):
        if tw[0] is not None:
            return
        try:
            x = widget.winfo_rootx() + 16
            y = widget.winfo_rooty() + widget.winfo_height() + 4
        except tk.TclError:
            return
        tip = tk.Toplevel(widget)
        tip.wm_overrideredirect(True)
        tip.wm_geometry(f"+{x}+{y}")
        tk.Label(tip, text=text, bg=owner._ui("text"), fg=owner._ui("surface"),
                 font=(UI_FONT, FS_BODY), justify="left", padx=8, pady=5,
                 wraplength=340).pack()
        tw[0] = tip

    def on_leave(_e):
        if tw[0] is not None:
            try:
                tw[0].destroy()
            except tk.TclError:
                pass
            tw[0] = None

    widget.bind("<Enter>", on_enter)
    widget.bind("<Leave>", on_leave)


class ThemedDialog(tk.Toplevel):
    """对话框基类：提供 _ui(key) 以跟随主程序主题（V1.0.25 暗色主题）。

    构造时由主程序传入当前调色板；子类在其方法内一律用 self._ui("x") 取色，
    从而在浅色/暗色下都能正确着色（弹窗为按需新建，始终匹配当前主题）。

    V1.0.27 构建修订 10：把「遮罩层 / Esc 关闭 / 居中对齐」三个能力从
    TaskEditDialog 上提到本基类，供导出、导入对话框共用（原先只写了一份，
    新对话框若各抄一遍必然走样）。
    """

    SCRIM_ALPHA = 0.45          # 遮罩不透明度（构建修订 18：0.35 → 0.45，层次更清楚）

    def _ui(self, key: str) -> str:
        pal = getattr(self, "_ui_pal", None) or UI
        return pal.get(key, UI[key])

    def _add_placeholder(self, entry, text, var=None):
        """占位提示（模块级 add_placeholder 的委托，供所有对话框共用）。"""
        return add_placeholder(entry, self._ui, text, var=var)

    def _set_tooltip(self, widget, text: str):
        """轻量 tooltip（委托模块级 attach_tooltip，供所有弹窗共用）。

        修订 52 修复：编辑弹窗此前调用本方法会 `AttributeError`（它只定义在
        `SchedulerApp` 上），导致弹窗构建中断。上提到基类后所有对话框均可用。
        """
        return attach_tooltip(self, widget, text)

    # ---------- 遮罩层 ----------
    def _build_scrim(self, parent):
        """在主窗口上方铺一层 35% 深色遮罩，把前景/背景层次分开。

        遮罩独立成一个无边框 Toplevel，尺寸贴合主窗口；关闭弹窗时一并销毁。
        失败（如极端 headless 环境）时静默降级，不影响弹窗本身可用。
        """
        try:
            parent.update_idletasks()
            w, h = parent.winfo_width(), parent.winfo_height()
            if w <= 1 or h <= 1 or not parent.winfo_viewable():
                # 主窗口未显示（headless / 测试环境）时不铺遮罩，避免副作用
                return
            sc = tk.Toplevel(parent)
            sc.overrideredirect(True)
            sc.configure(bg="#000000")
            sc.attributes("-alpha", self.SCRIM_ALPHA)
            x, y = parent.winfo_rootx(), parent.winfo_rooty()
            sc.geometry(f"{w}x{h}+{x}+{y}")
            sc.bind("<Button-1>", lambda e: self._request_close())
            self._scrim = sc
            # 焦点层级：主窗 < 遮罩 < 弹窗。
            # 注意：sc.lower(self) 会把遮罩一并压到主窗之下，导致遮罩压不暗父窗；
            # 实测 ImageGrab 抓主窗像素弹窗前后均为 (245,246,248) 即证。
            # 改为先把遮罩抬到主窗之上、再把弹窗抬到遮罩之上。
            try:
                sc.lift(parent)     # 遮罩置于主窗之上
                self.lift(sc)       # 弹窗置于遮罩之上
            except tk.TclError:
                pass
            # DWM 合成竞态：映射完成后再断言一次透明度，确保压暗稳定生效
            sc.update_idletasks()
            sc.update()
            parent.after(40, lambda: sc.attributes("-alpha", self.SCRIM_ALPHA))
        except Exception:
            self._scrim = None

    def _bind_dialog_dismiss(self, parent):
        """铺遮罩 + 绑定 Esc 与「点窗外关闭」。定位完成后调用。"""
        self._build_scrim(parent)
        self.bind("<Escape>", lambda e: self._request_close())
        self.bind("<Button-1>", self._on_global_click, add="+")

    def _on_global_click(self, event):
        """点击弹窗之外（遮罩区域）关闭。

        用屏幕绝对坐标判断，避免子控件 bindtags 冒泡时坐标被换算到子控件坐标系。
        """
        try:
            if not self.winfo_ismapped():
                return
            x, y = self.winfo_rootx(), self.winfo_rooty()
            w, h = self.winfo_width(), self.winfo_height()
            if w <= 1 or h <= 1:
                return
            inside = (x <= event.x_root <= x + w) and (y <= event.y_root <= y + h)
            if not inside:
                self._request_close()
        except Exception:
            pass

    def _request_close(self):
        """关闭弹窗（不保存）。"""
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()

    def destroy(self):
        # 遮罩需先于弹窗销毁，否则会在屏幕上留下一块深色残影
        sc = getattr(self, "_scrim", None)
        if sc is not None:
            self._scrim = None
            try:
                sc.destroy()
            except Exception:
                pass
        super().destroy()

    def _center_on_parent(self, parent):
        """居中于父窗口；若尺寸未就绪则跳过。"""
        try:
            parent.update_idletasks()
            self.update_idletasks()
            px = parent.winfo_rootx()
            py = parent.winfo_rooty()
            pw = parent.winfo_width()
            ph = parent.winfo_height()
            dw = self.winfo_width()
            dh = self.winfo_height()
            if dw <= 1 or pw <= 1:
                return
            x = px + (pw - dw) // 2
            y = py + (ph - dh) // 2
            self.geometry(f"+{max(0, x)}+{max(0, y)}")
        except Exception:
            pass

    # ---------- 自绘指示器（单选 / 复选，不依赖 PIL） ----------
    def _indicator(self, parent, size=13):
        """建一个小 Canvas 当单选/复选指示器（原生控件的观感与设计稿差距较大）。

        自绘缺点要记住：**它不会自动回写任何变量**，点击回调必须显式
        `var.set(...)`，否则会出现「界面变了、值没变」的静默不一致
        （参见 tkinter-layout-pitfalls 铁律八）。
        """
        c = tk.Canvas(parent, width=size, height=size, highlightthickness=0, bd=0,
                      bg=parent.cget("bg"))
        c._size = size          # type: ignore[attr-defined]
        c._kind = "radio"       # type: ignore[attr-defined]
        return c

    def _paint_indicator(self, canvas, selected):
        """按选中状态重绘指示器（radio=圆点，check=方框勾）。"""
        size = getattr(canvas, "_size", 13)
        canvas.delete("all")
        if getattr(canvas, "_kind", "radio") == "check":
            if selected:
                canvas.create_rectangle(0.5, 0.5, size - 0.5, size - 0.5,
                                        fill=self._ui("primary"), outline=self._ui("primary"))
                canvas.create_line(size * 0.25, size * 0.53, size * 0.44, size * 0.72,
                                   size * 0.77, size * 0.29, fill=self._ui("primary_fg"),
                                   width=2, capstyle="round", joinstyle="round")
            else:
                canvas.create_rectangle(0.5, 0.5, size - 0.5, size - 0.5,
                                        fill=self._ui("surface"), outline=self._ui("text3"))
        else:
            if selected:
                canvas.create_oval(0.5, 0.5, size - 0.5, size - 0.5,
                                   fill=self._ui("primary"), outline=self._ui("primary"))
                canvas.create_oval(size * 0.32, size * 0.32, size * 0.68, size * 0.68,
                                   fill=self._ui("primary_fg"), outline="")
            else:
                canvas.create_oval(0.5, 0.5, size - 0.5, size - 0.5,
                                   fill=self._ui("surface"), outline=self._ui("text3"))

    def _bind_all(self, widget, handler):
        """把同一个点击回调绑到容器及其所有子控件（自绘行的可点区域需整行生效）。"""
        widget.bind("<Button-1>", handler)
        for child in widget.winfo_children():
            child.bind("<Button-1>", handler)
            self._bind_all(child, handler)


class _PaddedEntry(tk.Entry):
    """带默认内边距的输入框。

    `-ipady` 是 pack/grid 的选项而非 Entry 的构造选项，直接传给 Entry 会抛
    `unknown option "-ipady"`；这里在布局调用时统一补上，保证每个输入框
    高度约 32px（与下拉框、按钮对齐），且调用点无需重复书写。
    """

    def grid(self, **kw):
        kw.setdefault("ipady", 5)
        return super().grid(**kw)

    def pack(self, **kw):
        kw.setdefault("ipady", 5)
        return super().pack(**kw)


class _FlowChips(tk.Frame):
    """占位符芯片自动换行容器（设计修订：替代固定 2×3 网格，窗口加宽也不溢出）。

    用 place 绝对定位实现流式换行；容器高度按换行结果自算并写回，确保计入弹窗总高。
    """

    def __init__(self, master, palette, command=None, chip_w=96, chip_h=26, gap=6,
                 padx=0, pady=4, **kw):
        super().__init__(master, bg=palette.get("surface", "#FFFFFF"), **kw)
        self._palette = palette
        self._command = command
        self._chip_w = chip_w
        self._chip_h = chip_h
        self._gap = gap
        self._padx = padx
        self._pady = pady
        self._tokens = ()
        self._last_w = None
        self._last_tokens = None
        self.bind("<Configure>", lambda e: self._relayout())

    def set_tokens(self, tokens):
        self._tokens = tuple(tokens)
        self._relayout()

    def _relayout(self, event=None):
        w = self.winfo_width()
        if self._last_w == w and self._last_tokens == self._tokens:
            return
        self._last_w = w
        self._last_tokens = self._tokens
        for c in list(self.children.values()):
            c.destroy()
        if not self._tokens:
            self.config(height=self._chip_h + self._pady)
            return
        avail = max(120, w - self._padx * 2)
        x = 0
        y = 0
        for tok in self._tokens:
            if x > 0 and x + self._chip_w > avail:
                x = 0
                y += self._chip_h + self._gap
            btn = RoundedButton(self, text=tok, width=self._chip_w, height=self._chip_h,
                                palette=self._palette,
                                command=(lambda t=tok: self._command(t)) if self._command else None)
            btn.place(x=x, y=y)
            x += self._chip_w + self._gap
        self.config(height=y + self._chip_h + self._pady)


class TaskEditDialog(ThemedDialog):
    """添加/编辑任务对话框。

    V1.0.27 构建修订 8：按设计稿重做——主窗口加 35% 遮罩、头尾固定中间滚动、
    表单改「96px 标签列 + 1fr 控件列」单列栅格、开关项改行式列表、高级选项改带
    计数的折叠行、执行日期加「今天 / 明天 / 自定义」快捷键。
    """

    # 危险动作（关机/重启）不可逆：暂未提供，以注释禁用，便于按需取消注释恢复。
    # 若需恢复提供：取消下方注释，并同步在 scheduler_core.VALID_ACTIONS、executor 运行时分支、
    # theme.ACTION_STYLE、widgets.ACTION_ICONS 中恢复对应条目。
    ACTIONS = [
        "启动", "停止", "终止进程",
        # "关机", "重启",  # 危险动作：暂未提供（注释即禁用）
        "显示提醒",
    ]

    def __init__(self, parent, task: dict | None = None, palette=None, on_delete=None,
                 groups=None, on_create_group=None):
        super().__init__(parent)
        self._ui_pal = palette if palette is not None else dict(UI)
        self._on_delete = on_delete
        self._groups = list(groups) if groups else []   # P0：用户分组名列表
        self._on_create_group = on_create_group          # P0：新建分组回调(app)
        self._parent = parent
        self._scrim = None
        self.title("编辑定时任务" if task else "新建定时任务")
        self.transient(parent)
        try:
            self.grab_set()
        except tk.TclError:
            # 同进程内另有 Tk 解释器持锁时（例如测试里连续创建多个 Tk 根）
            # grab 会失败；此时降级为非模态，仍可用 Esc / 关闭按钮退出。
            pass
        self.resizable(False, True)
        self.minsize(660, 440)
        self.maxsize(760, self.winfo_screenheight() - 80)

        self.result: dict | None = None
        self.task = task or {}
        # 构建修订 17：时间字段默认「略晚于当前」，一次算好供整个弹窗复用
        self._default_time = _default_time_str()

        self._build_scrollable()
        self._build_ui()
        self._load_task()
        self._fit_window()

        self.update_idletasks()
        # V1.0.20 微调：居中于父窗口，避免与主列表视觉重叠
        self._center_on_parent(parent)
        self.update_idletasks()
        # 遮罩在弹窗定位完成后再铺，避免尺寸未定时闪一下；
        # Esc 关闭与「点弹窗外关闭」由基类统一绑定（构建修订 10 上提）
        self._bind_dialog_dismiss(parent)
        self.focus_set()

    def _build_scrollable(self):
        """容器骨架（V 重设计：单滚动表单，去掉页签栏）。

        结构：固定头(row0) / 单滚动内容区(row1，占满剩余高度) / 固定底(row2)。
        整窗只有一个可滚动 Canvas 承载全部段（基本信息/执行计划/提醒与通知/高级选项），
        彻底消除「4 页签切换」以及旧版「短页被 minsize 撑出留白」「页内假滚动条」两个 bug。
        """
        self.container = tk.Frame(self, bg=self._ui("surface"))
        self.container.pack(fill="both", expand=True)
        self.container.columnconfigure(0, weight=1)
        self.container.rowconfigure(1, weight=1)   # 仅内容区伸缩

        # 行 0：固定头部（内容由 _build_header 填充）
        self.header = tk.Frame(self.container, bg=self._ui("surface"))
        self.header.grid(row=0, column=0, sticky="ew")

        # 行 1：单滚动内容区（一个 Canvas 承载全部段，按需出现滚动条）
        self.content_canvas = tk.Canvas(self.container, highlightthickness=0,
                                        bg=self._ui("surface"))
        self.content_canvas.grid(row=1, column=0, sticky="nsew")
        self.content_scroll = ttk.Scrollbar(self.container, orient="vertical",
                                            command=self.content_canvas.yview)
        self.content_scroll.grid(row=1, column=1, sticky="ns")
        self.content_canvas.configure(yscrollcommand=self.content_scroll.set)
        self.content = tk.Frame(self.content_canvas, bg=self._ui("surface"))
        self._content_win = self.content_canvas.create_window(
            (0, 0), window=self.content, anchor="nw")
        self.content_canvas.bind(
            "<Configure>",
            lambda e: self.content_canvas.itemconfig(self._content_win, width=e.width))
        self.content.bind("<Configure>", lambda e: self._update_content_scroll())
        # 鼠标滚轮滚动内容区
        self.content_canvas.bind(
            "<MouseWheel>",
            lambda e: self.content_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

    def _fit_window(self):
        """按整窗内容高度自适应窗口高度（头/尾固定，内容区可滚）。

        内容少 → 窗口刚好包住内容（不再被 minsize 撑出留白）；
        内容多 → 窗口顶到屏幕上限，内容区出现滚动条兜底。
        """
        self.update_idletasks()
        screen_h = self.winfo_screenheight()
        head_h = self.header.winfo_reqheight() if hasattr(self, "header") else 0
        footer_h = self.footer.winfo_reqheight() if hasattr(self, "footer") else 0
        max_h = max(480, screen_h - 96)
        chrome = head_h + footer_h + 24
        try:
            self.content.update_idletasks()
            content_h = self.content.winfo_reqheight()
        except tk.TclError:
            content_h = 0
        if content_h + chrome <= max_h:
            height = content_h + chrome
        else:
            height = max_h   # 触顶，由内容区滚动条兜底
        self.geometry(f"760x{height}")
        self.update_idletasks()
        # 页内流式芯片需在尺寸确定后重新排版
        self._relayout_flows()
        # 内容区是否需要滚动条
        self._update_content_scroll()

    # ---------- 固定头部（V1.0.27 构建修订 8） ----------
    def _build_header(self, parent):
        """弹窗固定头部：铅笔图标 + 标题 + ID 副标题 + 启用开关 + 关闭。"""
        inner = tk.Frame(parent, bg=self._ui("surface"))
        inner.pack(fill="x", padx=24, pady=(14, 12))

        IconCanvas(inner, "pencil", size=20, color=self._ui("primary")).pack(side="left")

        tbox = tk.Frame(inner, bg=self._ui("surface"))
        tbox.pack(side="left", padx=(10, 0))
        # D2（构建修订 25）：标题去重 + 新建态 ID 泄漏修复。
        # 系统标题栏(self.title)已是窗口唯一标题，自定义头部不再重复大标题，
        # 改为动作导向副标题；新建态(task 为空)不渲染「ID ——」。
        if self.task:
            _sub = f"ID {self.task.get('id', '—')} · 配置自动保存"
        else:
            _sub = "配置一个定时执行的动作 · 配置自动保存"
        tk.Label(tbox, text=_sub, bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_BODY)).pack(anchor="w", pady=(2, 0))

        right = tk.Frame(inner, bg=self._ui("surface"))
        right.pack(side="right")
        tk.Label(right, text="启用", bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_BODY)).pack(side="left", padx=(0, 8))
        self.enabled_var = tk.BooleanVar(value=True)
        self.enabled_toggle = ToggleSwitch(right, self.enabled_var, palette=self._ui_pal,
                                           command=self._update_next_execution)
        self.enabled_toggle.pack(side="left", padx=(0, 14))
        self.close_ic = IconCanvas(right, "close", size=16, color=self._ui("text_sub"))
        self.close_ic.pack(side="left")
        self.close_ic.bind("<Button-1>", lambda e: self._request_close())
        self.close_ic.bind("<Enter>", lambda e: self.close_ic.set_color(self._ui("text")))
        self.close_ic.bind("<Leave>", lambda e: self.close_ic.set_color(self._ui("text_sub")))

        # 头部与滚动区之间的分隔线（整宽）
        tk.Frame(parent, height=1, bg=self._ui("border")).pack(side="bottom", fill="x")

    # ---------- 栅格辅助：左标签 96px + 控件 1fr ----------
    def _form_row(self, parent, pady=(0, 12)):
        """一行表单：第 0 列固定 96px 放标签，第 1/2 列放控件（同列定义全局一致）。"""
        r = tk.Frame(parent, bg=self._ui("surface"))
        r.pack(fill="x", pady=pady)
        r.columnconfigure(0, minsize=96, weight=0)
        r.columnconfigure(1, weight=1)
        r.columnconfigure(2, weight=1)
        return r

    def _row_label(self, parent, text, row=0):
        """行内标签（左对齐、垂直居中、灰字常规字重）。

        wraplength 限死 96px：标签过长时换行而不是把第 0 列撑宽，
        否则各行控件左边缘会跟着错位（双列瀑布的后遗症之一）。
        """
        lbl = tk.Label(parent, text=text, bg=self._ui("surface"), fg=self._ui("text_sub"),
                       font=(UI_FONT, FS_BODY), anchor="w", justify="left", wraplength=96)
        lbl.grid(row=row, column=0, sticky="w", padx=(0, 12))
        return lbl

    def _entry(self, parent, textvariable, width=None):
        """统一样式输入框（圆角底 + 内嵌 Entry，高度约 32px）。

        构建修订 19：从直角描边 ``_PaddedEntry`` 改为圆角 ``RoundedEntry``，
        圆角语言与卡片统一（RC_WIDGET=6）。
        """
        kw = {"width": width} if width else {}
        return RoundedEntry(parent, textvariable=textvariable, palette=self._ui_pal,
                            disabledbackground=self._ui("subtle"),
                            disabledforeground=self._ui("muted"),
                            font=(UI_FONT, FS_BODY), **kw)

    def _dd_cell(self, parent, make_dd, column=1, columnspan=2, padx=0, width=None):
        """把自定义 Dropdown 放进定高容器（显式给高度，避免高度塌缩）。

        `make_dd(cell)` 接收容器并返回 Dropdown —— 控件 master 必须是容器本身：
        tkinter 控件在构造时就绑定 master，若先按行建控件再往新容器里 pack，
        会因该行已由 grid 排布而抛「geometry manager 冲突」。

        构建修订 18：新增 `width`。此前容器一律 `sticky="ew"` 填满整列，于是只有
        3 个选项的「仅一次」被拉成约 330px 的**满宽空盒**。给了 width 就改为定宽 +
        `sticky="w"`，不再随列宽拉伸；高度仍显式给 32，避免「只给宽度」把高度塌成 1px。
        """
        extra = {"width": width} if width else {}
        w = tk.Frame(parent, height=32, bg=self._ui("surface"), **extra)
        w.grid(row=0, column=column, columnspan=columnspan,
               sticky=("w" if width else "ew"), padx=padx)
        w.pack_propagate(False)
        dd = make_dd(w)
        dd.pack(fill="both", expand=True)
        return dd

    def _sub_cell(self, parent, column=1, columnspan=2, sticky="w"):
        """取一行的控件单元格（自行往里 pack 内容）。"""
        w = tk.Frame(parent, bg=self._ui("surface"))
        w.grid(row=0, column=column, columnspan=columnspan, sticky=sticky)
        return w

    def _row_divider(self, parent):
        """行式列表项之间的细分隔线。"""
        tk.Frame(parent, height=1, bg=self._ui("border")).pack(fill="x")

    def _switch_row(self, parent, title, sub, var, command=None):
        """开关行：左侧标题 + 说明两行，右侧开关（替代原来的描边卡片）。

        设计修订：行高统一 56px（pady 14 → 8）。说明文字较长时在 760 宽内自动折行，
        不再像旧版那样被挤成 80px 的超高行；wraplength 限制保证折行稳定。
        """
        r = tk.Frame(parent, bg=self._ui("surface"))
        r.pack(fill="x")
        txt = tk.Frame(r, bg=self._ui("surface"))
        txt.pack(side="left", fill="x", expand=True, pady=8)
        tk.Label(txt, text=title, bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY, "bold"), anchor="w").pack(anchor="w", fill="x")
        tk.Label(txt, text=sub, bg=self._ui("surface"), fg=self._ui("text3"),
                 font=(UI_FONT, FS_HINT), anchor="w", wraplength=600).pack(anchor="w", fill="x", pady=(2, 0))
        sw = ToggleSwitch(r, var, command=command, palette=self._ui_pal)
        sw.pack(side="right", pady=8)
        return sw

    def _build_ui(self):
        # ---------- 固定头部 ----------
        self._build_header(self.header)

        # ---------- 单滚动内容区：4 段直接构建进 self.content（彻底去掉页签机制） ----------
        self._build_basic_section(self.content)
        self._build_schedule_section(self.content)
        self._build_remind_section(self.content)
        self._build_advanced_section(self.content)

        # ---------- 底部固定栏 ----------
        self._build_footer(self.container)

    # ---------- 页签机制已移除（V 重设计：单滚动表单替代 4 页签） ----------

    def _update_content_scroll(self):
        """内容区超出可视高度才显示滚动条（默认态不触发，保证不滚动）。"""
        try:
            self.content.update_idletasks()
            content_h = self.content.winfo_reqheight()
            avail = self.content_canvas.winfo_height()
        except tk.TclError:
            return
        if content_h <= avail or avail <= 1:
            self.content_canvas.configure(
                scrollregion=(0, 0, self.content_canvas.winfo_width(), max(content_h, 1)))
            self.content_scroll.grid_remove()
        else:
            self.content_canvas.configure(
                scrollregion=(0, 0, self.content_canvas.winfo_width(), content_h))
            self.content_scroll.grid(row=1, column=1, sticky="ns")

    def _relayout_flows(self):
        """页签页内流式芯片在窗口尺寸确定后重新排版（确保高度计入 _fit_window）。"""
        flow = getattr(self, "_tpl_flow", None)
        if flow is not None:
            try:
                flow._relayout()
            except Exception:
                pass

    def _toggle_tpl(self):
        """邮件模板折叠 / 展开。"""
        if getattr(self, "_tpl_expanded", False):
            self._tpl_expanded = False
            self._tpl_chev.config(text="▸")
            self.tpl_block.pack_forget()
        else:
            self._tpl_expanded = True
            self._tpl_chev.config(text="▾")
            self.tpl_block.pack(fill="x")
        self._fit_window()

    def _section_header(self, parent, icon, text):
        """分区标题带（单表单模式下始终显示段标题），返回其下的表单容器。

        V 重设计：4 页签 → 单滚动表单的 3 段（+「高级选项」折叠），故每段都需要可见标题。
        标题用「左侧 accent 竖条 + 加粗文字」呈现；其下 body 沿用 24px 左内边距，
        保证与头部/表单对齐。
        """
        band = tk.Frame(parent, bg=self._ui("surface"))
        band.pack(fill="x", padx=24, pady=(16, 0))
        tk.Frame(band, width=3, height=14, bg=self._ui("primary")).pack(side="left", padx=(0, 8))
        tk.Label(band, text=text, bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY, "bold")).pack(side="left")
        body = tk.Frame(parent, bg=self._ui("surface"))
        body.pack(fill="x", padx=24, pady=(8, 2))
        return body

    def _build_basic_section(self, parent):
        body = self._section_header(parent, "file", "基本")

        # 任务名称
        r = self._form_row(body)
        self._row_label(r, "任务名称")
        self.name_var = tk.StringVar()
        self.name_entry = self._entry(r, self.name_var)
        self.name_entry.grid(row=0, column=1, columnspan=2, sticky="ew")

        # 分组 + 动作类型 合并一行（左：分组；右：动作类型），省出一行约 41px 高度。
        r = tk.Frame(body, bg=self._ui("surface"))
        r.pack(fill="x", pady=(0, 12))
        r.columnconfigure(0, weight=1)
        r.columnconfigure(1, weight=1)
        # 左：分组
        _gl = tk.Frame(r, bg=self._ui("surface"))
        _gl.grid(row=0, column=0, sticky="ew", padx=(0, 16))
        _gl.columnconfigure(0, minsize=96, weight=0)
        _gl.columnconfigure(1, weight=1)
        self._row_label(_gl, "分组")
        self.group_var = tk.StringVar(value="未分组")
        _gopts = ["未分组"] + self._groups + ["＋新建分组…"]
        # D3（构建修订 25）：分组改用自定义 Dropdown，与动作类型下拉统一控件语言。
        self.group_dropdown = self._dd_cell(_gl, lambda cell: Dropdown(
            cell, options=_gopts, value="未分组",
            on_select=self._on_group_select,
            palette=self._ui_pal, font_size=FS_BODY), column=1, columnspan=1)
        # 右：动作类型
        _al = tk.Frame(r, bg=self._ui("surface"))
        _al.grid(row=0, column=1, sticky="ew")
        _al.columnconfigure(0, minsize=96, weight=0)
        _al.columnconfigure(1, weight=1)
        self._row_label(_al, "动作类型")
        self.action_var = tk.StringVar(value="启动")
        self.action_var.trace_add("write", self._on_action_change)
        self.action_dropdown = self._dd_cell(_al, lambda cell: Dropdown(
            cell, options=self.ACTIONS, value="启动",
            icon_for=lambda a: ACTION_ICON.get(a, "play"),
            on_select=lambda v: self.action_var.set(v),
            palette=self._ui_pal, font_size=FS_BODY), column=1, columnspan=1)

        # 程序路径（输入框 + 浏览按钮 + 随动作联动的说明行）
        r = self._form_row(body)
        self.path_row = r
        self.path_label = self._row_label(r, "程序路径")
        path_wrap = self._sub_cell(r, sticky="ew")
        path_wrap.columnconfigure(0, weight=1)
        self.path_var = tk.StringVar()
        self.path_entry = self._entry(path_wrap, self.path_var)
        self.path_entry.grid(row=0, column=0, sticky="ew")
        self.browse_btn = RoundedButton(path_wrap, "浏览…", variant="ghost", width=78, height=32,
                                        font_size=FS_BODY, palette=self._ui_pal, command=self._browse)
        self.browse_btn.grid(row=0, column=1, padx=(8, 0))
        # 说明行：把「本动作不需要路径」这类解释从标签里挪出来，
        # 保证标签列宽恒定 96px（对齐），同时不丢信息。空文本时整行收起。
        self.path_hint = tk.Label(path_wrap, text="", bg=self._ui("surface"),
                                  fg=self._ui("text3"), font=(UI_FONT, FS_HINT), anchor="w")
        self.path_hint.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.path_hint.grid_remove()

        # 命令参数 / 提醒内容（标签与占位随动作联动）
        r = self._form_row(body)
        self.args_row = r
        self.args_label = self._row_label(r, "命令参数 可选")
        self.args_var = tk.StringVar()
        self.args_entry = self._entry(r, self.args_var)
        self.args_entry.grid(row=0, column=1, columnspan=2, sticky="ew")

        # 工作目录（构建修订 13）：修复「批处理里 .\xxx 相对路径写进本程序目录」。
        # 留空 = 被启动程序自身所在目录（等价于手动双击该脚本）。
        r = self._form_row(body, pady=(0, 2))
        self.workdir_row = r
        self.workdir_label = self._row_label(r, "工作目录 可选")
        wd_wrap = self._sub_cell(r, sticky="ew")
        wd_wrap.columnconfigure(0, weight=1)
        self.workdir_var = tk.StringVar()
        self.workdir_entry = self._entry(wd_wrap, self.workdir_var)
        self.workdir_entry.grid(row=0, column=0, sticky="ew")
        self.workdir_browse_btn = RoundedButton(wd_wrap, "浏览…", variant="ghost", width=78, height=32,
                                                font_size=FS_BODY, palette=self._ui_pal,
                                                command=self._browse_workdir)
        self.workdir_browse_btn.grid(row=0, column=1, padx=(8, 0))
        self.workdir_hint = tk.Label(wd_wrap, text="留空 = 程序自身所在目录（推荐）",
                                     bg=self._ui("surface"), fg=self._ui("text3"),
                                     font=(UI_FONT, FS_HINT), anchor="w")
        self.workdir_hint.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        # 实时校验提示：目录存在 -> 正常色；不存在 -> 警示色（不阻塞保存）
        self.workdir_var.trace_add("write", lambda *a: self._update_workdir_hint())

    def _on_group_select(self, val):
        """分组下拉：选择「＋新建分组…」时弹窗建组并刷新选项（P0→P1 改用 Dropdown）。

        构建修订 25：原 ttk.Combobox 的 <<ComboboxSelected>> 事件改为 Dropdown 的
        on_select 回调（直接拿到选中值）。新建分组后通过 Dropdown.set_options 刷新
        选项、set_value 回写显示，不再依赖 Combobox 的 values= 赋值。
        """
        self.group_var.set(val)
        if val != "＋新建分组…":
            return
        name = simpledialog.askstring("新建分组", "请输入分组名称：", parent=self)
        fallback = self.task.get("group", "未分组") if self.task else "未分组"
        if not name:
            self.group_var.set(fallback)
            self.group_dropdown.set_value(fallback)
            return
        name = name.strip()
        if not name or name == "未分组":
            messagebox.showwarning("新建分组", "分组名不能为空，也不能与内置「未分组」重名。")
            self.group_var.set(fallback)
            self.group_dropdown.set_value(fallback)
            return
        # 回调让 app 把新分组写入配置；返回最终名（可能已存在而原样返回）
        if self._on_create_group:
            try:
                final = self._on_create_group(name)
            except Exception:
                final = name
            if final:
                name = final
        if name not in self._groups:
            self._groups.append(name)
        _opts = ["未分组"] + self._groups + ["＋新建分组…"]
        self.group_dropdown.set_options(_opts)
        self.group_var.set(name)
        self.group_dropdown.set_value(name)

    def _build_schedule_section(self, parent):
        body = self._section_header(parent, "clock", "计划")

        # 时间 + 周期（同一行：左侧 HH:MM，右侧周期下拉）
        r = self._form_row(body)
        self._row_label(r, "时间")
        time_inner = self._sub_cell(r)
        _dh, _dm = self._default_time.split(":")
        self.hour_var = tk.StringVar(value=_dh)
        self.minute_var = tk.StringVar(value=_dm)
        # 构建修订 17：时间由「两个只读下拉（24 / 60 项）」改为可键入的 TimeField。
        # 原下拉的浮层只给位置不给尺寸 → 24 项已高 890px、60 项达 2222px，而宽度只有
        # 38px（比控件 54px 还窄）；溢出的浮层底色与表单同为白色，界面上只看到「一列
        # 孤零零的数字」向下延伸盖住其它控件（用户描述为「时间显示不完整」）。改为键入后
        # 本字段不再依赖浮层，问题从源头消失。
        # hour_dd / minute_dd 是 TimeField 内部两个段的别名（段实现 get / set_value），
        # 因此 _time_from_ui() 等既有调用点无需改动。
        self.time_field = TimeField(time_inner, self.hour_var, self.minute_var,
                                    palette=self._ui_pal, font_size=FS_BODY)
        self.time_field.pack(side="left")
        self.hour_dd = self.time_field.hour_dd
        self.minute_dd = self.time_field.minute_dd
        # V1.0.27 构建修订 9：时间变动要刷新「下次执行」预览。
        # 此前只有 repeat_var 注册了 trace，改完时间预览不跟着变（同属时间字段未联动）。
        self.hour_var.trace_add("write", lambda *args: self._update_next_execution())
        self.minute_var.trace_add("write", lambda *args: self._update_next_execution())

        self.repeat_var = tk.StringVar(value="仅一次")
        self.repeat_dd = self._dd_cell(
            r, lambda cell: Dropdown(cell, options=["仅一次", "每 N 单位", "按星期重复"],
                                     value="仅一次", palette=self._ui_pal, font_size=FS_BODY,
                                     on_select=lambda v: self.repeat_var.set(v)),
            column=2, columnspan=1, padx=(24, 0), width=118)
        self.repeat_var.trace_add("write", lambda *args: self._update_repeat_ui())

        # 动态子面板容器（按周期模式切换）
        self.schedule_panels = tk.Frame(body, bg=self._ui("surface"))
        self.schedule_panels.pack(fill="x")

        # ---------- 「选项」行（段级常驻：跳过周末 / 跳过节假日 / 对齐整点）----------
        # 修订 52：把「选项」行从 interval_frame 内提升到段级，使「跳过节假日」对三种周期
        # 类型都可见；「跳过周末」「对齐整点」仅 interval 模式显示（其余模式由
        # _update_repeat_ui 隐藏），「跳过节假日」恒显。
        self.options_frame = self._form_row(body, pady=(12, 0))
        self._row_label(self.options_frame, "选项")
        opt_cell = self._sub_cell(self.options_frame)

        # ① 跳过周末（修订 52 由「排除周末」改名）
        self.opt_exclude_weekend = tk.Frame(opt_cell, bg=self._ui("surface"))
        self.exclude_weekends_var = tk.BooleanVar(value=False)
        self.exclude_weekends_chk = ToggleSwitch(self.opt_exclude_weekend, self.exclude_weekends_var,
                                                 palette=self._ui_pal)
        self.exclude_weekends_chk.pack(side="left", padx=(0, 4))
        tk.Label(self.opt_exclude_weekend, text="跳过周末", bg=self._ui("surface"),
                 fg=self._ui("text_sub"), font=(UI_FONT, FS_BODY)).pack(side="left", padx=(0, 18))

        # ② 跳过节假日（中段，对所有周期生效，说明挂 hover 提示）
        self.opt_skip_holiday = tk.Frame(opt_cell, bg=self._ui("surface"))
        self.skip_holidays_var = tk.BooleanVar(value=False)
        self.skip_holidays_chk = ToggleSwitch(self.opt_skip_holiday, self.skip_holidays_var,
                                              palette=self._ui_pal)
        self.skip_holidays_chk.pack(side="left", padx=(0, 4))
        self._skip_holiday_lbl = tk.Label(self.opt_skip_holiday, text="跳过节假日",
                                          bg=self._ui("surface"), fg=self._ui("text_sub"),
                                          font=(UI_FONT, FS_BODY))
        self._skip_holiday_lbl.pack(side="left", padx=(0, 18))
        self._set_tooltip(self._skip_holiday_lbl,
                          "在全局节假日日历中的日期不执行（文件 → 节假日设置）")

        # ③ 对齐整点（仅分钟/小时单位有效）
        self.opt_align = tk.Frame(opt_cell, bg=self._ui("surface"))
        self.align_var = tk.BooleanVar(value=False)
        self.align_chk = ToggleSwitch(self.opt_align, self.align_var,
                                      command=self._update_next_execution,
                                      palette=self._ui_pal)
        self.align_chk.pack(side="left", padx=(0, 4))
        tk.Label(self.opt_align, text="对齐整点", bg=self._ui("surface"),
                 fg=self._ui("text_sub"), font=(UI_FONT, FS_BODY)).pack(side="left")

        # 默认全显（_update_repeat_ui 会按当前模式再调整显隐，保证 ① ② ③ 顺序）
        self.opt_exclude_weekend.pack(side="left")
        self.opt_skip_holiday.pack(side="left")
        self.opt_align.pack(side="left")

        # ---------- 仅一次：执行日期 + 快捷按钮 ----------
        self.once_frame = tk.Frame(self.schedule_panels, bg=self._ui("surface"))
        r = self._form_row(self.once_frame, pady=(0, 0))
        self._row_label(r, "执行日期")
        date_wrap = self._sub_cell(r)
        self.once_date_var = tk.StringVar()
        # 修复 D5：执行日期输入框塌成 1px。
        # RoundedEntry 的 Frame 仅给 height、width 只传给内嵌 Entry，裸 pack(side="left")
        # 无 fill 时 Frame 宽度塌为 0（实测 reqwidth=1）。改为显式定宽容器 + pack_propagate(False)
        # + 内部 fill，沿用 _dd_cell 的成熟写法。
        ew = tk.Frame(date_wrap, width=140, height=32, bg=self._ui("surface"))
        ew.pack(side="left")
        ew.pack_propagate(False)
        self.once_date_entry = self._entry(ew, self.once_date_var, width=13)
        self.once_date_entry.pack(fill="both", expand=True)
        self.today_btn = RoundedButton(date_wrap, "今天", variant="soft", width=60, height=32,
                                      font_size=FS_BODY, palette=self._ui_pal,
                                      command=lambda: self._quick_date(0))
        self.today_btn.pack(side="left", padx=(8, 0))
        RoundedButton(date_wrap, "明天", variant="ghost", width=60, height=32, font_size=FS_BODY,
                      palette=self._ui_pal, command=lambda: self._quick_date(1)).pack(side="left", padx=(6, 0))
        RoundedButton(date_wrap, "自定义…", variant="ghost", width=84, height=32, font_size=FS_BODY,
                      palette=self._ui_pal, command=self._pick_date).pack(side="left", padx=(6, 0))
        tk.Label(date_wrap, text="YYYY-MM-DD", bg=self._ui("surface"), fg=self._ui("text3"),
                 font=(UI_FONT, FS_HINT)).pack(side="left", padx=(10, 0))

        # ---------- 按星期重复 ----------
        self.weekly_frame = tk.Frame(self.schedule_panels, bg=self._ui("surface"))
        r = self._form_row(self.weekly_frame, pady=(0, 8))
        self._row_label(r, "重复日期")
        days_row = self._sub_cell(r)
        self.day_vars = []
        self.day_pills = []
        for i, day in enumerate(["一", "二", "三", "四", "五", "六", "日"]):
            var = tk.BooleanVar(value=False)
            chip = RoundedChip(days_row, day, command=lambda v=var: self._toggle_day_pill(v),
                               selected=False, padx=9, palette=self._ui_pal)
            chip.pack(side="left", padx=(0, 6))
            self.day_vars.append(var)
            self.day_pills.append(chip)

        r = self._form_row(self.weekly_frame, pady=(0, 0))
        self._row_label(r, "快捷")
        quick_row = self._sub_cell(r)
        for text, days in [("工作日", [0, 1, 2, 3, 4]), ("每天", [0, 1, 2, 3, 4, 5, 6]),
                           ("周末", [5, 6]), ("全不选", [])]:
            chip = RoundedChip(quick_row, text, command=lambda d=days: self._set_days(d),
                               selected=False, padx=10, palette=self._ui_pal)
            chip.pack(side="left", padx=(0, 8))

        # ---------- 每 N 单位 ----------
        self.interval_frame = tk.Frame(self.schedule_panels, bg=self._ui("surface"))
        r = self._form_row(self.interval_frame, pady=(0, 8))
        self._row_label(r, "间隔")
        interval_row = self._sub_cell(r)
        tk.Label(interval_row, text="每", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY)).pack(side="left")
        self.every_n_var = tk.IntVar(value=1)
        # 构建修订 27 / D6：原生 ttk.Spinbox → 自定义 RoundedStepper（统一圆角控件语言）
        RoundedStepper(interval_row, variable=self.every_n_var, min_=1, max_=9999, step=1,
                       width=96, palette=self._ui_pal, font_size=FS_BODY).pack(side="left", padx=6)
        uw = tk.Frame(interval_row, width=92, height=32, bg=self._ui("surface"))
        uw.pack(side="left", padx=(0, 6))
        uw.pack_propagate(False)
        self.every_unit_var = tk.StringVar(value=INTERVAL_UNIT_LABELS["days"])
        self.every_unit_dd = Dropdown(uw, options=[label for _, label in INTERVAL_UNITS],
                                      value=self.every_unit_var.get(),
                                      palette=self._ui_pal, font_size=FS_BODY,
                                      on_select=lambda v: (self.every_unit_var.set(v),
                                                           self._on_unit_change()))
        self.every_unit_dd.pack(fill="both", expand=True)

        # 修订 52：「选项」行（跳过周末 / 跳过节假日 / 对齐整点）已上移至段级
        # self.options_frame，interval_frame 不再承载该控件。

        r = self._form_row(self.interval_frame, pady=(8, 0))
        self._row_label(r, "")
        self.interval_hint = tk.Label(r, text="", bg=self._ui("surface"), fg=self._ui("text3"),
                                      font=(UI_FONT, FS_HINT), anchor="w", justify="left", wraplength=470)
        self.interval_hint.grid(row=0, column=1, columnspan=2, sticky="w")

        # 下次运行实时预览（V 重设计：从底栏上移到计划段底部，紧贴计划字段）
        self.next_var = tk.StringVar(value="-")
        self.next_band = tk.Frame(body, bg=self._ui("primary_soft"))
        self.next_band.pack(fill="x", pady=(14, 0))
        tk.Label(self.next_band, text="下次运行", bg=self._ui("primary_soft"),
                 fg=self._ui("text_sub"), font=(UI_FONT, FS_HINT)).pack(side="left", padx=(12, 8), pady=9)
        tk.Label(self.next_band, textvariable=self.next_var, bg=self._ui("primary_soft"),
                 fg=self._ui("primary"), font=(UI_FONT, FS_BODY, "bold")).pack(side="left", pady=9)

    def _build_remind_section(self, parent):
        body = self._section_header(parent, "bell", "通知")

        # [已禁用] 隐藏窗口运行功能 —— V1.0.41 起暂用不上，UI 入口关闭、逻辑注释。
        # 如需恢复：取消下面三行注释，并同步恢复 executor.py 中 startupinfo 隐藏实现。
        # self.hidden_var = tk.BooleanVar(value=False)
        # self.hidden_chk = self._switch_row(body, "隐藏窗口运行", "仅「启动」动作可用",
        #                                    self.hidden_var)
        # self._row_divider(body)

        # 执行前提醒（开启后展开「提前 N 秒」子行）
        self.warning_var = tk.BooleanVar(value=True)
        self.warning_sw = self._switch_row(body, "执行前提醒", "到点前弹出系统通知",
                                           self.warning_var, command=self._toggle_warn_lead)
        self._warn_lead_row = tk.Frame(body, bg=self._ui("surface"))
        lead = tk.Frame(self._warn_lead_row, bg=self._ui("surface"))
        lead.pack(anchor="w", padx=(20, 0), pady=(0, 11))
        tk.Label(lead, text="提前", bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_BODY)).pack(side="left")
        self.warn_lead_var = tk.IntVar(value=60)
        # 构建修订 27 / D6：原生 ttk.Spinbox → 自定义 RoundedStepper
        self.warn_lead_spin = RoundedStepper(lead, variable=self.warn_lead_var, min_=0, max_=3600,
                                             step=30, width=96, palette=self._ui_pal,
                                             font_size=FS_BODY)
        self.warn_lead_spin.pack(side="left", padx=6)
        tk.Label(lead, text="秒 · 通知内容沿用任务名称", bg=self._ui("surface"),
                 fg=self._ui("text3"), font=(UI_FONT, FS_HINT)).pack(side="left")
        self._row_divider(body)

        # 执行后邮件通知（开启后展开收件人与子选项）
        self.notify_email_var = tk.BooleanVar(value=False)
        self.notify_sw = self._switch_row(body, "执行后邮件通知", "开启后展开收件人与子选项",
                                          self.notify_email_var, command=self._toggle_notify)
        self.email_opts_frame = tk.Frame(body, bg=self._ui("surface"))
        self.notify_opts_frame = tk.Frame(self.email_opts_frame, bg=self._ui("surface"))
        self.notify_opts_frame.pack(anchor="w", padx=(20, 0), pady=(0, 8))
        self.notify_on_start_var = tk.BooleanVar(value=True)
        tk.Label(self.notify_opts_frame, text="执行开始时通知", bg=self._ui("surface"),
                 fg=self._ui("text"), font=(UI_FONT, FS_BODY)).pack(side="left", padx=(0, 4))
        ToggleSwitch(self.notify_opts_frame, self.notify_on_start_var,
                     palette=self._ui_pal).pack(side="left", padx=(0, 16))
        self.notify_on_complete_var = tk.BooleanVar(value=True)
        tk.Label(self.notify_opts_frame, text="执行完成后通知", bg=self._ui("surface"),
                 fg=self._ui("text"), font=(UI_FONT, FS_BODY)).pack(side="left", padx=(0, 4))
        ToggleSwitch(self.notify_opts_frame, self.notify_on_complete_var,
                     palette=self._ui_pal).pack(side="left")

        rec_row = tk.Frame(self.email_opts_frame, bg=self._ui("surface"))
        rec_row.pack(fill="x", padx=(20, 0), pady=(0, 10))
        tk.Label(rec_row, text="收件人:", bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_BODY)).pack(side="left", padx=(0, 6))
        self.email_recipients_var = tk.StringVar()
        self.email_recipients_entry = self._entry(rec_row, self.email_recipients_var)
        self.email_recipients_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        tk.Label(rec_row, text="留空用设置中的默认收件人", bg=self._ui("surface"),
                 fg=self._ui("text3"), font=(UI_FONT, FS_HINT)).pack(side="left")

        # ---------- 完成通知设置（构建修订 33 / 方案A：批处理运行结束时通知） ----------
        # 设计修订：第三层 LabelFrame 降为浅底子卡（破三层嵌套，去掉带描边的 ttk.LabelFrame）。
        self._row_divider(self.email_opts_frame)
        complete_band = tk.Frame(self.email_opts_frame, bg=self._ui("subtle"), bd=0, relief="flat")
        complete_band.pack(fill="x", padx=(20, 0), pady=(4, 10))
        cb_title = tk.Frame(complete_band, bg=self._ui("subtle"))
        cb_title.pack(fill="x", padx=12, pady=(10, 6))
        IconCanvas(cb_title, "mail", size=14, color=self._ui("primary")).pack(side="left")
        tk.Label(cb_title, text="完成通知设置（批处理运行结束时）", bg=self._ui("subtle"),
                 fg=self._ui("text"), font=(UI_FONT, FS_BODY, "bold")).pack(side="left", padx=(7, 0))

        # 核心开关：等待程序运行结束再通知
        self.wait_for_exit_var = tk.BooleanVar(value=True)  # 新任务默认开启（方案A 语义）
        self._switch_row(
            complete_band, "等待程序运行结束再通知",
            "开启：子进程退出后才发完成通知（含退出码/耗时/输出）；关闭：沿用旧行为（启动即视作完成）",
            self.wait_for_exit_var, command=self._toggle_wait_exit)

        # 防卡死超时（V1.0.42）：子进程超时未退出则按失败发信，0 = 不限（一直等）
        wt_row = tk.Frame(complete_band, bg=self._ui("surface"))
        wt_row.pack(fill="x", padx=8, pady=(2, 6))
        tk.Label(wt_row, text="防卡死超时", bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_BODY)).pack(side="left", padx=(0, 6))
        self.wait_timeout_var = tk.IntVar(value=0)
        RoundedStepper(wt_row, variable=self.wait_timeout_var, min_=0, max_=86400,
                       step=300, width=110, palette=self._ui_pal, font_size=FS_BODY).pack(
            side="left", padx=4)
        tk.Label(wt_row, text="秒（0 = 不限，一直等；建议比正常耗时长，如 10800）",
                 bg=self._ui("surface"), fg=self._ui("text3"), font=(UI_FONT, FS_HINT)).pack(side="left")

        # 触发条件
        trig_row = tk.Frame(complete_band, bg=self._ui("surface"))
        trig_row.pack(fill="x", padx=8, pady=(2, 6))
        tk.Label(trig_row, text="触发条件:", bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_BODY)).pack(side="left", padx=(0, 6))
        self.notify_trigger_var = tk.StringVar(value="总是")
        # 构建修订 34：pack_propagate(False) 的容器**必须同时给宽和高**——原先只写了
        # height=32，宽度于是塌成 1px，整个下拉在界面上不可见（本项目反复踩的
        # 「定宽/定高容器少给一个维度即塌成 1px」）。
        trig_cell = tk.Frame(trig_row, width=200, height=32, bg=self._ui("surface"))
        trig_cell.pack_propagate(False)
        trig_cell.pack(side="left")
        TRIGGER_OPTIONS = ["总是", "仅成功(退出码0)", "仅失败(退出码≠0)"]
        self.trigger_dd = Dropdown(
            trig_cell, options=TRIGGER_OPTIONS, value="总是",
            on_select=lambda v: self.notify_trigger_var.set(v),
            palette=self._ui_pal, width=200, font_size=FS_BODY)
        self.trigger_dd.pack(fill="both", expand=True)

        # 视为成功的退出码（方案A，V1.0.42）：白名单，逗号分隔；默认 0
        sc_row = tk.Frame(complete_band, bg=self._ui("surface"))
        sc_row.pack(fill="x", padx=8, pady=(2, 6))
        tk.Label(sc_row, text="视为成功的退出码", bg=self._ui("surface"),
                 fg=self._ui("text_sub"), font=(UI_FONT, FS_BODY)).pack(side="left", padx=(0, 6))
        self.success_codes_var = tk.StringVar(value="0")
        self._entry(sc_row, self.success_codes_var).pack(side="left", fill="x", expand=True, padx=(0, 6))
        tk.Label(sc_row, text="逗号分隔；例 0,255 = 255 也视为正常（批处理末行 ssh/robocopy 常见）",
                 bg=self._ui("surface"), fg=self._ui("text3"), font=(UI_FONT, FS_HINT)).pack(side="left")

        # 捕获输出
        cap_row = tk.Frame(complete_band, bg=self._ui("surface"))
        cap_row.pack(fill="x", padx=8, pady=(2, 6))
        self.capture_output_var = tk.BooleanVar(value=False)
        ToggleSwitch(cap_row, self.capture_output_var, palette=self._ui_pal).pack(
            side="left", padx=(0, 8))
        tk.Label(cap_row, text="捕获标准输出", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY)).pack(side="left", padx=(0, 6))
        tk.Label(cap_row, text="末尾", bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_BODY)).pack(side="left")
        self.stdout_tail_var = tk.IntVar(value=200)
        RoundedStepper(cap_row, variable=self.stdout_tail_var, min_=10, max_=5000,
                       step=10, width=90, palette=self._ui_pal, font_size=FS_BODY).pack(
            side="left", padx=4)
        tk.Label(cap_row, text="行", bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_BODY)).pack(side="left")
        tk.Label(cap_row, text="另存日志:", bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_BODY)).pack(side="left", padx=(10, 4))
        self.stdout_log_var = tk.StringVar()
        self._entry(cap_row, self.stdout_log_var).pack(side="left", fill="x", expand=True, padx=(0, 4))

        # 邮件模板（主题 + 正文）—— 设计修订：默认折叠，点击「邮件模板」展开。
        # 占位符提示改为简短文案；9 枚占位符芯片走自动换行（_FlowChips），窗口加宽不溢出。
        tpl_band = tk.Frame(complete_band, bg=self._ui("surface"), cursor="hand2")
        tpl_band.pack(fill="x", padx=8, pady=(6, 2))
        self._tpl_chev = tk.Label(tpl_band, text="▸", bg=self._ui("surface"),
                                  fg=self._ui("text_sub"), font=(UI_FONT, FS_BODY))
        self._tpl_chev.pack(side="left")
        tk.Label(tpl_band, text="邮件模板（主题 / 正文，可插入占位符）",
                 bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY, "bold")).pack(side="left", padx=(6, 0))
        for w in (tpl_band, self._tpl_chev):
            w.bind("<Button-1>", lambda e: self._toggle_tpl())
        self._tpl_expanded = False

        self.tpl_block = tk.Frame(complete_band, bg=self._ui("surface"))
        self.tpl_block.pack_forget()   # 默认折叠

        TP_TOKENS = ("{name}", "{id}", "{action}", "{time}", "{exit_code}", "{duration}",
                     "{status}", "{detail}", "{stdout}", "{host}")
        self.tpl_hint_lbl = tk.Label(
            self.tpl_block,
            text="邮件模板（留空用默认）。填写后若主题/正文里没有任务名，"
                 "程序会自动补上任务标识与状态，保证退出邮件看得出是哪个任务、"
                 "成功还是失败——模板只能加内容，不能让邮件失去任务标识。",
            bg=self._ui("surface"), fg=self._ui("text3"), font=(UI_FONT, FS_HINT),
            anchor="w", justify="left", wraplength=620)
        self.tpl_hint_lbl.pack(anchor="w", padx=8, pady=(4, 2), fill="x")

        sj_row = tk.Frame(self.tpl_block, bg=self._ui("surface"))
        sj_row.pack(fill="x", padx=8, pady=(0, 4))
        tk.Label(sj_row, text="主题:", bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_BODY)).pack(side="left", padx=(0, 6))
        self.notify_complete_subject_var = tk.StringVar()
        self._entry(sj_row, self.notify_complete_subject_var).pack(side="left", fill="x", expand=True)

        bd_row = tk.Frame(self.tpl_block, bg=self._ui("surface"))
        bd_row.pack(fill="x", padx=8, pady=(0, 6))
        tk.Label(bd_row, text="正文:", bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_BODY)).pack(side="left", padx=(0, 6))
        self.notify_complete_body_text = tk.Text(
            bd_row, height=3, width=40, bg=self._ui("surface"), fg=self._ui("text"),
            font=(UI_FONT, FS_BODY), wrap="word", relief="solid", bd=1,
            insertbackground=self._ui("text"))
        self.notify_complete_body_text.pack(side="left", fill="x", expand=True)

        # 占位符快捷插入（点击插入到正文）—— 设计修订：自动换行（9 枚，_FlowChips 流式布局）
        chip_flow = _FlowChips(self.tpl_block, palette=self._ui_pal,
                              command=lambda t: self._insert_tpl(t))
        chip_flow.set_tokens(TP_TOKENS)
        chip_flow.pack(anchor="w", fill="x", padx=8, pady=(2, 6))
        self._tpl_flow = chip_flow

    def _insert_tpl(self, token: str):
        """占位符快捷插入：写入完成通知正文（多行）当前光标处。"""
        try:
            self.notify_complete_body_text.insert("insert", token)
        except tk.TclError:
            pass

    def _toggle_wait_exit(self):
        """『等待运行结束』开关变化时重算窗口尺寸。

        触发条件 / 捕获输出 / 模板仅在开启时由运行时生效；关闭时这些控件保持可编辑
        （仅不参与发送判定），故此处无需置灰，避免自定义控件状态接口差异导致的异常。
        """
        self._fit_window()

    def _build_advanced_section(self, parent):
        self._advanced_expanded = False
        band_bg = self._ui("subtle")

        # ---------- 折叠行（整宽浅色带 + 右箭头 + 计数徽章） ----------
        self._advanced_row = tk.Frame(parent, bg=band_bg, cursor="hand2")
        self._advanced_row.pack(fill="x", pady=(12, 0))
        row = tk.Frame(self._advanced_row, bg=band_bg)
        row.pack(fill="x", padx=24, pady=9)
        self._advanced_chev = tk.Label(row, text="▸", bg=band_bg, fg=self._ui("text_sub"),
                                       font=(UI_FONT, FS_BODY))
        self._advanced_chev.pack(side="left")
        tk.Label(row, text="高级选项", bg=band_bg, fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY, "bold")).pack(side="left", padx=(6, 0))
        # 已配置项计数（0 项时不显示）
        self.advanced_badge = tk.Label(row, text="", bg=self._ui("primary_soft"),
                                       fg=self._ui("primary"), font=(UI_FONT, FS_HINT), padx=7, pady=1)
        self.advanced_toggle = tk.Label(row, text="展开 ▼", bg=band_bg, fg=self._ui("text_sub"),
                                        font=(UI_FONT, FS_BODY), cursor="hand2")
        self.advanced_toggle.pack(side="right")
        for w in (self._advanced_row, row, self._advanced_chev, self.advanced_toggle):
            w.bind("<Button-1>", lambda e: self._toggle_advanced())
        self.advanced_toggle.bind("<Enter>",
                                  lambda e: self.advanced_toggle.config(fg=self._ui("primary")))
        self.advanced_toggle.bind("<Leave>",
                                  lambda e: self.advanced_toggle.config(fg=self._ui("text_sub")))

        self.advanced_frame = tk.Frame(parent, bg=self._ui("surface"))

        # ---------- 结束日期 ----------
        r = self._form_row(self.advanced_frame)
        self._row_label(r, "结束日期")
        until_wrap = self._sub_cell(r)
        self.until_var = tk.StringVar()
        self._entry(until_wrap, self.until_var, width=13).pack(side="left")
        tk.Label(until_wrap, text="留空表示永久有效", bg=self._ui("surface"), fg=self._ui("text3"),
                 font=(UI_FONT, FS_HINT)).pack(side="left", padx=(10, 0))

        self._row_divider(self.advanced_frame)

        # ---------- 排除时间段（开关行 + 起止时间子行） ----------
        self.exclude_enabled_var = tk.BooleanVar(value=False)
        self._switch_row(self.advanced_frame, "启用排除时间段", "目标时间落在该窗口内则当天跳过",
                         self.exclude_enabled_var)
        exc_wrap = tk.Frame(self.advanced_frame, bg=self._ui("surface"))
        exc_wrap.pack(anchor="w", padx=(20, 0), pady=(0, 12))
        self.exclude_start_h = tk.StringVar(value="22")
        self.exclude_start_m = tk.StringVar(value="00")
        self.exclude_end_h = tk.StringVar(value="06")
        self.exclude_end_m = tk.StringVar(value="00")

        # 构建修订 17：原 `_time_dd()` 会造 4 个下拉（24/60/24/60 项），与「时间」字段
        # 同源缺陷（浮层溢出屏幕）。现收敛为 2 个 TimeField；原 *_dd 变量名保留为两个段
        # 的别名，_sync_dropdowns / 校验读取等调用点无需改动。
        tk.Label(exc_wrap, text="从", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY)).pack(side="left")
        self.exclude_start_tf = TimeField(exc_wrap, self.exclude_start_h,
                                          self.exclude_start_m, palette=self._ui_pal,
                                          width=86, font_size=FS_BODY)
        self.exclude_start_tf.pack(side="left", padx=(6, 0))
        tk.Label(exc_wrap, text="至", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY)).pack(side="left", padx=(10, 6))
        self.exclude_end_tf = TimeField(exc_wrap, self.exclude_end_h,
                                        self.exclude_end_m, palette=self._ui_pal,
                                        width=86, font_size=FS_BODY)
        self.exclude_end_tf.pack(side="left")
        self.exclude_start_h_dd = self.exclude_start_tf.hour_dd
        self.exclude_start_m_dd = self.exclude_start_tf.minute_dd
        self.exclude_end_h_dd = self.exclude_end_tf.hour_dd
        self.exclude_end_m_dd = self.exclude_end_tf.minute_dd
        tk.Label(exc_wrap, text="支持跨午夜", bg=self._ui("surface"), fg=self._ui("text3"),
                 font=(UI_FONT, FS_HINT)).pack(side="left", padx=(10, 0))

        # 修订 52：「跳过节假日」开关已上移至「计划 → 选项」行（self.options_frame），
        # 此处不再承载，避免折叠区与段级出现两份入口。

        # 高级配置的变更都需刷新计数徽章（仅结束日期 / 排除时间段两类）
        self.until_var.trace_add("write", self._update_advanced_badge)
        self.exclude_enabled_var.trace_add("write", self._update_advanced_badge)
        self._update_advanced_badge()

        # V 重设计：单表单模式下「高级选项」作为底部折叠行，默认收起。
        # 展开内容由 _toggle_advanced 以 padx=24 内边距挂到折叠行之后，与其它段左对齐。

    def _update_advanced_badge(self, *args):
        """刷新「N 项已配置」计数徽章；0 项时隐藏。"""
        lbl = getattr(self, "advanced_badge", None)
        if lbl is None:
            return
        n = 0
        uv = getattr(self, "until_var", None)
        if uv is not None and uv.get().strip():
            n += 1
        ev = getattr(self, "exclude_enabled_var", None)
        if ev is not None and ev.get():
            n += 1
        # 修订 52：skip_holidays 已移出高级选项，不再计入此处徽章（否则会出现
        # 「徽章说 1 项、展开却是空」的显示/实际不同源）。
        try:
            if n:
                lbl.config(text=f"{n} 项已配置")
                lbl.pack(side="left", padx=(8, 0))
            else:
                lbl.pack_forget()
        except tk.TclError:
            pass

    def _build_footer(self, parent):
        """底部固定操作条（不随滚动区滚动）：删除任务 / 取消 / 保存。

        「下次运行」预览已上移至计划段，底栏不再重复展示。
        """
        footer = tk.Frame(parent, bg=self._ui("bg"))
        footer.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.footer = footer
        # 与滚动区之间的分隔线（整宽）
        tk.Frame(footer, height=1, bg=self._ui("border")).pack(fill="x", side="top")

        # 左：删除（仅编辑已有任务时显示）
        if self.task:
            RoundedButton(footer, "删除任务", variant="danger", width=88, height=32, font_size=FS_BODY,
                          palette=self._ui_pal, command=self._request_delete
                          ).pack(side="left", padx=(24, 0), pady=13)

        btn_frame = tk.Frame(footer, bg=self._ui("bg"))
        btn_frame.pack(side="right", padx=24, pady=13)
        RoundedButton(btn_frame, "取消", variant="ghost", width=84, height=32, font_size=FS_BODY,
                      palette=self._ui_pal, command=self._request_close
                      ).pack(side="left", padx=(0, 10))
        self.save_btn = RoundedButton(btn_frame, "保存", variant="primary", width=104, height=32,
                                      font_size=FS_BODY, palette=self._ui_pal, command=self._ok)
        self.save_btn.pack(side="left")

    def _request_delete(self):
        """请求删除当前任务（由主程序传入的 on_delete 回调处理）。"""
        if self._on_delete is not None:
            try:
                self._on_delete(self.task)
            except Exception:
                pass
        self.destroy()

    def _toggle_day_pill(self, var):
        var.set(not var.get())
        self._update_day_pills()
        self._update_next_execution()

    def _update_day_pills(self):
        for var, chip in zip(self.day_vars, self.day_pills):
            chip.set_selected(var.get())

    def _toggle_email_opts(self):
        self._email_opts_expanded = not getattr(self, "_email_opts_expanded", False)
        if self._email_opts_expanded:
            self.email_opts_frame.pack(fill="x", pady=(0, 4))
        else:
            self.email_opts_frame.pack_forget()
        self._fit_window()

    def _toggle_advanced(self):
        self._advanced_expanded = not self._advanced_expanded
        if self._advanced_expanded:
            self.advanced_frame.pack(fill="x", padx=24, pady=(12, 4), after=self._advanced_row)
            self.advanced_toggle.config(text="收起 ▲")
            self._advanced_chev.config(text="▾")
        else:
            self.advanced_frame.pack_forget()
            self.advanced_toggle.config(text="展开 ▼")
            self._advanced_chev.config(text="▸")
        self._fit_window()

    def _time_from_ui(self) -> str:
        """「时间」字段的当前值（`HH:MM`）。

        以**界面上实际显示的下拉值**为准，并回写 `hour_var`/`minute_var`。
        构建修订 9 的线上缺陷：小时/分钟下拉漏传 `on_select`，用户在界面上选 15:30、
        变量却仍是默认 08:00，保存后任务成了 08:00（当天该时刻已过 → 建完立即执行）。
        此处以 UI 为单一真值来源作双保险，避免同类「漏绑」再次静默吞掉用户改动。
        """
        try:
            h = self.hour_dd.get() or self.hour_var.get()
            m = self.minute_dd.get() or self.minute_var.get()
        except (AttributeError, tk.TclError):
            h, m = self.hour_var.get(), self.minute_var.get()
        if h != self.hour_var.get():
            self.hour_var.set(h)
        if m != self.minute_var.get():
            self.minute_var.set(m)
        return f"{h}:{m}"

    def _update_next_execution(self, *args):
        try:
            mode_map = {"仅一次": "once", "每 N 单位": "interval", "按星期重复": "weekly"}
            repeat = mode_map.get(self.repeat_var.get(), "once")
            days = [i for i, var in enumerate(self.day_vars) if var.get()] if repeat == "weekly" else []
            every_unit = INTERVAL_LABEL_TO_KEY.get(self.every_unit_var.get(), "days")
            once_date = self.once_date_var.get().strip()
            until = self.until_var.get().strip()
            exclude_start = ""
            exclude_end = ""
            if self.exclude_enabled_var.get():
                exclude_start = f"{self.exclude_start_h.get()}:{self.exclude_start_m.get()}"
                exclude_end = f"{self.exclude_end_h.get()}:{self.exclude_end_m.get()}"
            tmp = {
                "enabled": self.enabled_var.get(),
                "time": f"{self.hour_var.get()}:{self.minute_var.get()}",
                "repeat": repeat,
                "days": days,
                "every_n": int(self.every_n_var.get()),
                "every_unit": every_unit,
                "once_date": once_date,
                "until": until,
                "exclude_start": exclude_start,
                "exclude_end": exclude_end,
                "start_date": self.task.get("start_date", datetime.now().strftime("%Y-%m-%d")),
                "skip_holidays": self.skip_holidays_var.get(),
                "exclude_weekends": (self.exclude_weekends_var.get()
                                     if repeat == "interval" and every_unit == "days" else False),
                "align": (self.align_var.get()
                          if repeat == "interval" and every_unit in ("minutes", "hours") else False),
            }
            nxt = compute_next_scheduled(tmp, datetime.now())
            if nxt:
                rel = SchedulerApp._fmt_relative(nxt, datetime.now())
                self.next_var.set(f"{nxt.strftime('%m-%d %H:%M')}（{rel}）")
            else:
                self.next_var.set("-")
        except Exception:
            self.next_var.set("-")


    def _load_task(self):
        self.name_var.set(self.task.get("name", ""))
        self.group_var.set(self.task.get("group", "未分组") if self.task else "未分组")
        self.enabled_var.set(self.task.get("enabled", True))
        self.action_var.set(self.task.get("action", "启动"))
        self.path_var.set(self.task.get("path", ""))
        self.args_var.set(self.task.get("args", ""))
        self.workdir_var.set(self.task.get("workdir", "") or "")
        # [已禁用] self.hidden_var.set(self.task.get("hidden", False))  # 隐藏窗口运行功能已禁用
        self.warning_var.set(self.task.get("warning", True))
        self.warn_lead_var.set(self.task.get("warn_lead", 60))
        self._toggle_warn_lead()

        # 构建修订 17：新建任务（self.task 为空）改用「略晚于当前」的默认时刻，
        # 不再写死 08:00——当天较晚时 08:00 已过去，保存后会被判定为「到点」而立即执行。
        time_str = self.task.get("time") or self._default_time
        if ":" in time_str:
            h, m = time_str.split(":")
            self.hour_var.set(h)
            self.minute_var.set(m)

        # 周期（V1.0.12 起默认「仅一次」）
        repeat = self.task.get("repeat", "once")
        repeat_label_map = {"once": "仅一次", "interval": "每 N 单位", "weekly": "按星期重复"}
        self.repeat_var.set(repeat_label_map.get(repeat, "仅一次"))
        if repeat == "interval":
            self.every_n_var.set(self.task.get("every_n", 1))
            self.exclude_weekends_var.set(self.task.get("exclude_weekends", False))
            self.align_var.set(self.task.get("align", False))
            unit = (self.task.get("every_unit") or "days").lower()
            self.every_unit_var.set(INTERVAL_UNIT_LABELS.get(unit, INTERVAL_UNIT_LABELS["days"]))
        elif repeat == "once":
            od = (self.task.get("once_date") or "").strip()
            self.once_date_var.set(od or datetime.now().strftime("%Y-%m-%d"))
        else:
            days = self.task.get("days", [])
            for i, var in enumerate(self.day_vars):
                var.set(str(i) in [str(d) for d in days])

        self.until_var.set(self.task.get("until", ""))

        ex_s = self.task.get("exclude_start", "")
        ex_e = self.task.get("exclude_end", "")
        self.exclude_enabled_var.set(bool(ex_s and ex_e))
        if ":" in ex_s:
            self.exclude_start_h.set(ex_s.split(":")[0])
            self.exclude_start_m.set(ex_s.split(":")[1])
        if ":" in ex_e:
            self.exclude_end_h.set(ex_e.split(":")[0])
            self.exclude_end_m.set(ex_e.split(":")[1])

        # V1.0.43：跳过节假日开关（对所有周期类型生效，默认关 = 升级无感）
        self.skip_holidays_var.set(self.task.get("skip_holidays", False))

        # 邮件通知字段
        self.notify_email_var.set(self.task.get("notify_email", False))
        self.notify_on_start_var.set(self.task.get("notify_on_start", True))
        self.notify_on_complete_var.set(self.task.get("notify_on_complete", True))
        self.email_recipients_var.set(self.task.get("email_recipients", ""))
        # 完成通知设置（构建修订 33 / 方案A）
        # 旧任务无该字段 -> 默认 False（沿用启动即完成的旧行为，避免升级后静默改变发送时机）
        self.wait_for_exit_var.set(self.task.get("wait_for_exit", False))
        self.notify_trigger_var.set(self.task.get("notify_trigger", "总是"))
        # V1.0.42：视为成功的退出码白名单 / 防卡死超时
        self.success_codes_var.set(self.task.get("success_codes", "0") or "0")
        self.wait_timeout_var.set(int(self.task.get("wait_timeout", 0) or 0))
        self.capture_output_var.set(self.task.get("capture_output", False))
        self.stdout_tail_var.set(int(self.task.get("stdout_tail", 200) or 200))
        self.stdout_log_var.set(self.task.get("stdout_log", "") or "")
        self.notify_complete_subject_var.set(self.task.get("notify_complete_subject", "") or "")
        body = self.task.get("notify_complete_body", "") or ""
        self.notify_complete_body_text.delete("1.0", "end")
        self.notify_complete_body_text.insert("1.0", body)

        self._update_repeat_ui()
        self._sync_dropdowns()
        self._on_action_change()
        self._toggle_notify()
        self._update_day_pills()
        self._update_next_execution()
        # 构建修订 19：变量安全占位（编辑已载入值时不占位；新建空态显示提示）
        self._add_placeholder(self.name_entry, "给这个任务起个名字", self.name_var)
        self._add_placeholder(self.path_entry, "选择要执行的程序…", self.path_var)
        self._add_placeholder(self.args_entry, "可选，传给程序的参数", self.args_var)

    def _toggle_notify(self):
        """根据『执行后邮件通知』复选框展开/收起邮件选项（V1.0.16）。"""
        if self.notify_email_var.get():
            # 紧跟通知开关行之后插入，保证与「执行后邮件通知」相邻
            self.email_opts_frame.pack(fill="x", after=self.notify_sw.master)
        else:
            self.email_opts_frame.pack_forget()
        self._fit_window()

    def _browse(self):
        file_path = filedialog.askopenfilename(
            title="选择程序",
            filetypes=[("可执行文件", "*.exe"), ("所有文件", "*.*")]
        )
        if file_path:
            self.path_var.set(file_path)

    def _browse_workdir(self):
        """选择工作目录（构建修订 13）。"""
        d = filedialog.askdirectory(title="选择工作目录")
        if d:
            self.workdir_var.set(os.path.normpath(d))

    def _update_workdir_hint(self):
        """工作目录行提示：留空=程序所在目录；填了不存在的目录时给警示色提示。"""
        wd = self.workdir_var.get().strip().strip('"')
        try:
            if not wd:
                self.workdir_hint.config(text="留空 = 程序自身所在目录（推荐）",
                                         fg=self._ui("text3"))
            elif os.path.isdir(wd):
                self.workdir_hint.config(text="该目录存在", fg=self._ui("text3"))
            else:
                self.workdir_hint.config(text="该目录不存在，运行时会回退为程序自身所在目录",
                                         fg=self._ui("warn"))
        except tk.TclError:
            pass

    def _set_days(self, days: list[int]):
        for i, var in enumerate(self.day_vars):
            var.set(i in days)
        self._update_day_pills()
        self._update_next_execution()

    def _toggle_warn_lead(self):
        """执行前提醒开关：展开/收起「提前 N 秒」子行，并同步输入框可用态。"""
        on = self.warning_var.get()
        if on:
            row = getattr(self, "_warn_lead_row", None)
            if row is not None:
                row.pack(fill="x", after=self.warning_sw.master)
        else:
            row = getattr(self, "_warn_lead_row", None)
            if row is not None:
                row.pack_forget()
        self.warn_lead_spin.configure(state="normal" if on else "disabled")
        self._fit_window()

    # ---------- 执行日期快捷按钮（V1.0.27 构建修订 8） ----------
    def _quick_date(self, offset_days):
        """把执行日期设为今天 / 今天的 N 天后。"""
        target = (datetime.now().date() + timedelta(days=offset_days)).strftime("%Y-%m-%d")
        self.once_date_var.set(target)
        self._update_next_execution()

    def _pick_date(self):
        """弹出日历选择执行日期（tkinter 无原生日期选择器，这里用简化输入框兜底）。"""
        cur = self.once_date_var.get().strip() or datetime.now().strftime("%Y-%m-%d")
        win = tk.Toplevel(self)
        win.title("选择执行日期")
        win.transient(self)
        win.resizable(False, False)
        win.configure(bg=self._ui("surface"))
        tk.Label(win, text="执行日期（YYYY-MM-DD）", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY)).pack(padx=18, pady=(16, 6), anchor="w")
        var = tk.StringVar(value=cur)
        ent = self._entry(win, var, width=16)
        ent.pack(padx=18, fill="x")
        ent.focus_set()
        ent.selection_range(0, "end")
        tip = tk.Label(win, text="", bg=self._ui("surface"), fg=self._ui("danger"),
                       font=(UI_FONT, FS_HINT), height=1)
        tip.pack(padx=18, pady=(4, 0), anchor="w")

        def _apply(*_a):
            val = var.get().strip()
            try:
                datetime.strptime(val, "%Y-%m-%d")
            except ValueError:
                tip.config(text="格式应为 YYYY-MM-DD")
                return
            self.once_date_var.set(val)
            win.destroy()
            self._update_next_execution()

        btns = tk.Frame(win, bg=self._ui("surface"))
        btns.pack(padx=18, pady=(10, 16), fill="x")
        RoundedButton(btns, "取消", variant="ghost", width=72, height=30, font_size=FS_BODY,
                      palette=self._ui_pal, command=win.destroy).pack(side="right")
        RoundedButton(btns, "确定", variant="primary", width=72, height=30, font_size=FS_BODY,
                      palette=self._ui_pal, command=_apply).pack(side="right", padx=(0, 8))
        win.bind("<Return>", _apply)
        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        try:
            x = self.winfo_rootx() + (self.winfo_width() - win.winfo_width()) // 2
            y = self.winfo_rooty() + (self.winfo_height() - win.winfo_height()) // 2
            win.geometry(f"+{max(0, x)}+{max(0, y)}")
        except Exception:
            pass
        try:
            win.grab_set()
        except tk.TclError:
            pass

    def _update_repeat_ui(self):
        """根据周期模式显示对应子面板（V1.0.16 下拉框为中文）。"""
        self.weekly_frame.pack_forget()
        self.interval_frame.pack_forget()
        self.once_frame.pack_forget()
        mode_map = {"仅一次": "once", "每 N 单位": "interval", "按星期重复": "weekly"}
        panels = [("once", self.once_frame),
                  ("interval", self.interval_frame),
                  ("weekly", self.weekly_frame)]
        mode = mode_map.get(self.repeat_var.get(), "once")
        for m, frm in panels:
            if m == mode:
                frm.pack(fill="x", pady=(4, 0))
        # 修订 52：选项行显隐——② 跳过节假日恒显；① 跳过周末 / ③ 对齐整点 仅 interval 模式。
        # 用 before/after 保证重排后顺序恒为 ① ② ③。
        if mode == "interval":
            self.opt_exclude_weekend.pack(side="left", before=self.opt_skip_holiday)
            self.opt_align.pack(side="left", after=self.opt_skip_holiday)
        else:
            self.opt_exclude_weekend.pack_forget()
            self.opt_align.pack_forget()
        if mode == "interval":
            self._on_unit_change()
        dd = getattr(self, "repeat_dd", None)
        if dd is not None:
            dd._value = self.repeat_var.get()
            dd._label.configure(text=self.repeat_var.get())
        self._update_next_execution()

    def _sync_dropdowns(self):
        """把各 StringVar 的当前值同步到自定义下拉框显示（加载任务后调用）。"""
        for dd, var in ((getattr(self, "action_dropdown", None), self.action_var),
                       (getattr(self, "repeat_dd", None), self.repeat_var),
                       (getattr(self, "every_unit_dd", None), self.every_unit_var),
                       (getattr(self, "hour_dd", None), self.hour_var),
                       (getattr(self, "minute_dd", None), self.minute_var),
                       (getattr(self, "exclude_start_h_dd", None), self.exclude_start_h),
                       (getattr(self, "exclude_start_m_dd", None), self.exclude_start_m),
                       (getattr(self, "exclude_end_h_dd", None), self.exclude_end_h),
                       (getattr(self, "exclude_end_m_dd", None), self.exclude_end_m),
                       # 构建修订 34：完成通知的「触发条件」下拉此前未纳入同步 —— 加载一个
                       # 「仅失败」的任务时，下拉仍显示「总是」，属于本项目已栽过多次的
                       # 「显示值与实际值不同源」缺陷。
                       (getattr(self, "trigger_dd", None),
                        getattr(self, "notify_trigger_var", None)),
                       (getattr(self, "group_dropdown", None), self.group_var)):
            if dd is None or var is None:
                continue
            # 构建修订 17：统一走 set_value（Dropdown 与本时间控件的两个段都实现），
            # 不再伸手改 _value / _label；Dropdown 的图标刷新已并入其 set_value。
            dd.set_value(var.get())

    def _on_unit_change(self):
        """切换间隔单位时：仅『天』可用排除周末；仅『分钟/小时』可用对齐整点；更新提示文案。"""
        unit = INTERVAL_LABEL_TO_KEY.get(self.every_unit_var.get(), "days")
        if unit == "days":
            self.exclude_weekends_chk.set_state("normal")
        else:
            self.exclude_weekends_var.set(False)
            self.exclude_weekends_chk.set_state("disabled")
        if unit in ("minutes", "hours"):
            self.align_chk.set_state("normal")
        else:
            self.align_var.set(False)
            self.align_chk.set_state("disabled")
        hints = {
            "minutes": "（当天每 N 分钟重复；勾选『对齐整点』则从 :00 对齐，如每 30 分 -> 00:00/00:30...）",
            "hours": "（当天每 N 小时重复；勾选『对齐整点』则从整点对齐，如每 2 小时 -> 00:00/02:00...）",
            "days": "（从起始日按『时间』每 N 天）",
            "weeks": "（从起始日同一星期每 N 周）",
            "months": "（从起始日同一号数每 N 月）",
        }
        self.interval_hint.configure(text=hints.get(unit, ""))
        dd = getattr(self, "every_unit_dd", None)
        if dd is not None:
            dd._value = self.every_unit_var.get()
            dd._label.configure(text=self.every_unit_var.get())
        self._update_next_execution()

    def _update_action_chip(self):
        """按当前动作刷新下拉框的图标与文字（V1.0.26）。"""
        act = self.action_var.get()
        dd = getattr(self, "action_dropdown", None)
        if dd is None:
            return
        dd._value = act
        dd._label.configure(text=act)
        if dd._icon_for:
            iname = dd._icon_for(act)
            if iname and dd._icon:
                dd._icon._name = iname
                dd._icon._draw()

    def _on_action_change(self, *args):
        """根据所选动作联动字段：路径 label/输入框、参数 label（隐藏窗口已在 V1.0.41 注释禁用）。"""
        action = self.action_var.get()
        self._update_action_chip()
        hint = ""
        if action == "显示提醒":
            self.path_label.config(text="程序路径")
            self.path_entry.config(state="disabled")
            self.browse_btn.set_state("disabled")
            self.args_label.config(text="提醒内容")
            hint = "显示提醒无需路径，参数行填写提醒内容"
        elif action in DANGEROUS_ACTIONS:
            self.path_label.config(text="程序路径")
            self.path_entry.config(state="disabled")
            self.browse_btn.set_state("disabled")
            self.args_label.config(text="备注（可选）")
            hint = "本动作无需路径"
        else:
            self.path_label.config(text="进程名" if action == "终止进程" else "程序路径")
            self.path_entry.config(state="normal")
            self.browse_btn.set_state("normal")
            self.args_label.config(text="命令参数 可选")
        # 说明行按需展开（空文本时收起，避免占高度）
        try:
            if hint:
                self.path_hint.config(text=hint)
                self.path_hint.grid()
            else:
                self.path_hint.config(text="")
                self.path_hint.grid_remove()
        except tk.TclError:
            pass
        # [已禁用] 隐藏窗口运行功能（V1.0.41 注释禁用，控件不再创建）
        # self.hidden_chk.set_state("normal" if action == "启动" else "disabled")
        # 工作目录仅「启动」可用（构建修订 13）：启动子进程时才需要定 cwd。
        # 用 getattr 兜底，避免本方法在控件建成前被 trace 提前触发。
        try:
            wd_entry = getattr(self, "workdir_entry", None)
            wd_btn = getattr(self, "workdir_browse_btn", None)
            if wd_entry is not None:
                wd_entry.config(state="normal" if action == "启动" else "disabled")
            if wd_btn is not None:
                wd_btn.set_state("normal" if action == "启动" else "disabled")
        except tk.TclError:
            pass
        # 单表单模式：选「显示提醒」时路径/工作目录与主动作无关，直接隐藏整行；
        # 用 before/after 维持 路径→参数→工作目录 的稳定顺序，避免重新 pack 错位。
        try:
            if action == "显示提醒":
                self.path_row.pack_forget()
                self.workdir_row.pack_forget()
            else:
                if not self.path_row.winfo_ismapped():
                    self.path_row.pack(fill="x", pady=(0, 12), before=self.args_row)
                if not self.workdir_row.winfo_ismapped():
                    self.workdir_row.pack(fill="x", pady=(0, 2), after=self.args_row)
        except (tk.TclError, AttributeError):
            pass
        self._update_next_execution()

    def _ok(self):
        name = self.name_var.get().strip()
        if not name:
            messagebox.showwarning("输入错误", "请输入任务名称。")
            return

        action = self.action_var.get()
        # 危险动作（关机/重启）不可逆：保存前二次确认，避免误建即触发
        if action in DANGEROUS_ACTIONS:
            if not messagebox.askyesno(
                "危险动作确认",
                f"任务动作「{action}」不可逆，确定要保存吗？\n"
                f"（保存并已启用后，到点将真正{action}本机）",
            ):
                return
        path = self.path_var.get().strip()
        needs_path = action in ("启动", "停止", "终止进程")
        if needs_path and not path:
            messagebox.showwarning("输入错误", "请选择程序/进程路径。")
            return
        # 工作目录（构建修订 13）：留空 = 程序自身所在目录；填了不存在的目录时
        # 不阻塞保存（运行时自动回退到程序所在目录，且不会写进本程序目录）。
        workdir = self.workdir_var.get().strip().strip('"')
        if action != "启动":
            workdir = ""

        repeat_map = {"仅一次": "once", "每 N 单位": "interval", "按星期重复": "weekly"}
        repeat = repeat_map.get(self.repeat_var.get(), "once")
        days = []
        every_n = 1
        every_unit = "days"
        if repeat == "weekly":
            days = [i for i, var in enumerate(self.day_vars) if var.get()]
            if not days:
                messagebox.showwarning("输入错误", "请至少选择一个星期。")
                return
        elif repeat == "interval":
            try:
                every_n = max(1, int(self.every_n_var.get()))
            except (ValueError, TypeError):
                messagebox.showwarning("输入错误", "间隔数必须为正整数。")
                return
            every_unit = INTERVAL_LABEL_TO_KEY.get(self.every_unit_var.get(), "days")
        elif repeat == "once":
            once_date = self.once_date_var.get().strip()
            if not once_date:
                once_date = datetime.now().strftime("%Y-%m-%d")
                self.once_date_var.set(once_date)
            try:
                datetime.strptime(once_date, "%Y-%m-%d")
            except ValueError:
                messagebox.showwarning("输入错误", "执行日期格式应为 YYYY-MM-DD。")
                return

        try:
            warn_lead = max(0, int(self.warn_lead_var.get()))
        except (ValueError, TypeError):
            messagebox.showwarning("输入错误", "提前量必须为非负整数（秒）。")
            return
        if self.warning_var.get() and warn_lead <= 0:
            messagebox.showwarning("输入错误", "已开启执行前警告，请设置大于 0 的提前量（秒）。")
            return

        until = self.until_var.get().strip()
        if until:
            try:
                datetime.strptime(until, "%Y-%m-%d")
            except ValueError:
                messagebox.showwarning("输入错误", "结束日期格式应为 YYYY-MM-DD。")
                return

        # 排除时间段：启用时校验两个时间点，拼成 HH:MM 字符串
        exclude_start = ""
        exclude_end = ""
        if self.exclude_enabled_var.get():
            sh, sm = self.exclude_start_h.get(), self.exclude_start_m.get()
            eh, em = self.exclude_end_h.get(), self.exclude_end_m.get()
            if not (TaskExecutor._parse_time(f"{sh}:{sm}") and TaskExecutor._parse_time(f"{eh}:{em}")):
                messagebox.showwarning("输入错误", "排除时间段的时分格式无效。")
                return
            if sh == eh and sm == em:
                messagebox.showwarning("输入错误", "排除时间段的起止时间不能相同。")
                return
            exclude_start = f"{sh}:{sm}"
            exclude_end = f"{eh}:{em}"

        self.result = {
            "id": self.task.get("id") or int(time.time() * 1000),
            "enabled": self.enabled_var.get(),
            "name": name,
            "group": self.group_var.get() or "未分组",   # P0：分组
            "action": action,
            "path": path,
            "args": self.args_var.get().strip(),
            "workdir": workdir,
            "hidden": False,  # [已禁用] 隐藏窗口运行功能（V1.0.41 注释禁用）, 不再写入配置
            "warning": self.warning_var.get(),
            "warn_lead": warn_lead,
            "time": self._time_from_ui(),
            "repeat": repeat,
            "days": days if repeat == "weekly" else [],
            "every_n": every_n if repeat == "interval" else 1,
            "every_unit": every_unit if repeat == "interval" else "days",
            "exclude_weekends": (self.exclude_weekends_var.get()
                                 if repeat == "interval" and every_unit == "days" else False),
            "align": (self.align_var.get()
                      if repeat == "interval" and every_unit in ("minutes", "hours") else False),
            "once_date": self.once_date_var.get().strip() if repeat == "once" else "",
            "until": until,
            "exclude_start": exclude_start,
            "exclude_end": exclude_end,
            "start_date": self.task.get("start_date", datetime.now().strftime("%Y-%m-%d")),
            "skip_holidays": self.skip_holidays_var.get(),
            "notify_email": self.notify_email_var.get(),
            "notify_on_start": self.notify_on_start_var.get(),
            "notify_on_complete": self.notify_on_complete_var.get(),
            "email_recipients": self.email_recipients_var.get().strip(),
            # 完成通知设置（构建修订 33 / 方案A）
            "wait_for_exit": self.wait_for_exit_var.get(),
            "notify_trigger": self.notify_trigger_var.get(),
            # V1.0.42：视为成功的退出码白名单 / 防卡死超时（秒，0 = 不限）
            "success_codes": self.success_codes_var.get().strip() or "0",
            "wait_timeout": int(self.wait_timeout_var.get() or 0),
            "capture_output": self.capture_output_var.get(),
            "stdout_tail": int(self.stdout_tail_var.get() or 200),
            "stdout_log": self.stdout_log_var.get().strip(),
            "notify_complete_subject": self.notify_complete_subject_var.get().strip(),
            "notify_complete_body": self.notify_complete_body_text.get("1.0", "end").strip(),
        }
        self.destroy()


class ExportConfigDialog(ThemedDialog):
    """导出配置对话框（V1.0.27 构建修订 10）。

    取代「直接弹系统另存为」的做法：让用户在写盘前看见**文件名、目标目录、
    导出范围**，以及是否把 SMTP 密码以明文外带。
    result 为 None 表示取消，否则为
    ``{"scope", "include_password", "filename", "directory"}``。

    修订 55（V1.0.50）：按用户现场诉求把两项默认值调成**最省事的整机搬迁口径**——
    导出范围默认「全部（含邮件配置）」、SMTP 密码默认**开启**；密码开关仍只在
    「全部」档可用、离开该档自动关闭，且两项均不写回配置（下次打开仍是这个默认）。
    """

    def __init__(self, parent, settings, task_count, initial_dir="", palette=None,
                 default_scope=EXPORT_SCOPE_ALL, remembered=False):
        super().__init__(parent)
        self._ui_pal = palette if palette is not None else dict(UI)
        self._parent = parent
        self._scrim = None
        self.settings = settings if isinstance(settings, dict) else {}
        self.task_count = task_count
        self.remembered = bool(remembered)
        self.result = None

        # 预览与实际写盘共用同一份取值，打开对话框即定稿
        self.filename, self.fn_parts = _export_filename_parts(self.settings)
        self.host_id = _resolve_host_id(self.settings)

        self.scope_var = tk.StringVar(value=default_scope)
        # 修订 55：默认开启（整机搬迁口径）。初值跟随范围——只有「全部」档才开，
        # 否则会重演「开关开着却无效」的静默不一致（本项目的复发坑）。
        # 本项仍不写回配置，每次打开都是同一默认值。
        self.password_var = tk.BooleanVar(value=(default_scope == EXPORT_SCOPE_ALL))
        self.dir_var = tk.StringVar(value=initial_dir or _documents_dir() or BASE_DIR)

        self.title("导出配置")
        self.transient(parent)
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.resizable(False, False)

        self._scope_rows = []
        self._build()
        self._refresh_scopes()
        self._sync_password_row()
        self.scope_var.trace_add("write", self._on_scope_change)
        self.password_var.trace_add("write", lambda *a: self._sync_password_row())
        self.update_idletasks()
        self._center_on_parent(parent)
        self.update_idletasks()
        self._bind_dialog_dismiss(parent)
        self.focus_set()

    # ---------- 骨架 ----------
    def _build(self):
        self.container = tk.Frame(self, bg=self._ui("surface"))
        self.container.pack(fill="both", expand=True)

        self.header = tk.Frame(self.container, bg=self._ui("surface"))
        self.header.pack(fill="x", side="top")
        self._build_header()

        self.footer = tk.Frame(self.container, bg=self._ui("bg"))
        self.footer.pack(fill="x", side="bottom")
        tk.Frame(self.footer, height=1, bg=self._ui("border")).pack(fill="x", side="top")
        self._build_footer()

        body = tk.Frame(self.container, bg=self._ui("surface"))
        body.pack(fill="both", expand=True, padx=24, pady=(0, 6))
        self._build_body(body)

    def _build_header(self):
        inner = tk.Frame(self.header, bg=self._ui("surface"))
        inner.pack(fill="x", padx=24, pady=(14, 12))
        IconCanvas(inner, "file", size=20, color=self._ui("primary")).pack(side="left")
        tbox = tk.Frame(inner, bg=self._ui("surface"))
        tbox.pack(side="left", padx=(10, 0))
        tk.Label(tbox, text="导出配置", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_TITLE, "bold")).pack(anchor="w")
        tk.Label(tbox, text=f"将 {self.task_count} 个任务导出为 JSON 文件",
                 bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_HINT)).pack(anchor="w", pady=(2, 0))
        close_ic = IconCanvas(inner, "close", size=16, color=self._ui("text_sub"))
        close_ic.pack(side="right")
        close_ic.bind("<Button-1>", lambda e: self._request_close())
        close_ic.bind("<Enter>", lambda e: close_ic.set_color(self._ui("text")))
        close_ic.bind("<Leave>", lambda e: close_ic.set_color(self._ui("text_sub")))
        tk.Frame(self.header, height=1, bg=self._ui("border")).pack(side="bottom", fill="x")

    def _build_footer(self):
        self.size_lbl = tk.Label(self.footer, text="", bg=self._ui("bg"),
                                 fg=self._ui("text3"), font=(UI_FONT, FS_HINT))
        self.size_lbl.pack(side="left", padx=24, pady=13)
        btns = tk.Frame(self.footer, bg=self._ui("bg"))
        btns.pack(side="right", padx=24, pady=13)
        RoundedButton(btns, "取消", variant="ghost", width=84, height=32, font_size=FS_BODY,
                      palette=self._ui_pal, command=self._request_close).pack(side="left", padx=(0, 10))
        self.ok_btn = RoundedButton(btns, "导出", variant="primary", width=104, height=32,
                                    font_size=FS_BODY, palette=self._ui_pal, command=self._ok)
        self.ok_btn.pack(side="left")

    # ---------- 分节 ----------
    def _band(self, parent, label, hint=""):
        """整宽浅色带的分节标题（与编辑弹窗同一套语言）。"""
        b = tk.Frame(parent, bg=self._ui("subtle"))
        b.pack(fill="x", pady=(14, 8))
        tk.Label(b, text=label, bg=self._ui("subtle"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY, "bold")).pack(side="left", padx=10, pady=6)
        if hint:
            tk.Label(b, text=hint, bg=self._ui("subtle"), fg=self._ui("text3"),
                     font=(UI_FONT, FS_HINT)).pack(side="right", padx=10)
        return b

    def _build_body(self, parent):
        # ---- 保存位置 ----
        self._band(parent, "保存位置",
                   "已记住上次导出目录" if self.remembered
                   else f"默认位置：程序目录下的 {EXPORT_SUBDIR} 文件夹")
        row = tk.Frame(parent, bg=self._ui("surface"))
        row.pack(fill="x")
        box = tk.Frame(row, bg=self._ui("surface"), highlightbackground=self._ui("border"),
                       highlightthickness=1)
        box.pack(side="left", fill="x", expand=True)
        IconCanvas(box, "file", size=12, color=self._ui("text3")).pack(side="left",
                                                                      padx=(8, 6), pady=7)
        # 固定字符宽度：长路径只截断显示，不让对话框被撑宽
        self.dir_lbl = tk.Label(box, textvariable=self.dir_var, bg=self._ui("surface"),
                                fg=self._ui("text"), font=("Consolas", 9), anchor="w",
                                width=56, justify="left")
        self.dir_lbl.pack(side="left", fill="x", expand=True, pady=7)
        RoundedButton(row, "浏览…", variant="ghost", width=78, height=32, font_size=FS_BODY,
                      palette=self._ui_pal, command=self._pick_dir).pack(side="left", padx=(8, 0))

        # ---- 文件名 ----
        self._band(parent, "文件名", "预览即最终文件名")
        fn_box = tk.Frame(parent, bg=self._ui("primary_soft"),
                          highlightbackground=self._ui("primary_line"),
                          highlightthickness=1)
        fn_box.pack(fill="x")
        seg_row = tk.Frame(fn_box, bg=self._ui("primary_soft"))
        seg_row.pack(fill="x", padx=10, pady=7)
        for text, key in self.fn_parts:
            tk.Label(seg_row, text=text, bg=self._ui("primary_soft"), fg=self._ui(key),
                     font=("Consolas", 9)).pack(side="left")
        legend = tk.Frame(parent, bg=self._ui("surface"))
        legend.pack(fill="x", pady=(6, 0))
        for color_key, text in (("text_sub", "固定前缀"), ("accent2", "主机标识"),
                                ("primary", "日期_时分秒"), ("text3", "扩展名")):
            chip = tk.Canvas(legend, width=8, height=8, highlightthickness=0,
                             bg=self._ui("surface"))
            chip.pack(side="left", padx=(0, 4))
            chip.create_rectangle(0, 0, 7, 7, fill=self._ui(color_key), outline="")
            tk.Label(legend, text=text, bg=self._ui("surface"), fg=self._ui("text_sub"),
                     font=(UI_FONT, FS_HINT)).pack(side="left", padx=(0, 12))

        # ---- 导出内容 ----
        self._band(parent, "导出内容", "导入端会自动跳过本机属性")
        specs = (
            (EXPORT_SCOPE_TASKS, "仅任务",
             f"{self.task_count} 个任务 · 不含任何设置"),
            (EXPORT_SCOPE_SETTINGS, "任务 + 应用设置",
             "含节假日日历、日志保留天数、回溯补跑天数、分组、主题；不含邮件配置"),
            (EXPORT_SCOPE_ALL, "全部（含邮件配置）",
             "再加 SMTP 服务器、端口、账号、收件人"),
        )
        for value, title, sub in specs:
            self._scope_rows.append(self._scope_row(parent, value, title, sub))

        # ---- SMTP 密码 ----
        self.password_row = tk.Frame(parent, bg=self._ui("surface"),
                                     highlightbackground=self._ui("border"),
                                     highlightthickness=1)
        self.password_row.pack(fill="x", pady=(14, 0))
        pw_inner = tk.Frame(self.password_row, bg=self._ui("surface"))
        pw_inner.pack(fill="x", padx=10, pady=8)
        pw_txt = tk.Frame(pw_inner, bg=self._ui("surface"))
        pw_txt.pack(side="left", fill="x", expand=True)
        tk.Label(pw_txt, text="同时导出 SMTP 密码", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY, "bold"), anchor="w").pack(anchor="w", fill="x")
        self.pw_sub = tk.Label(pw_txt, text="", bg=self._ui("surface"), fg=self._ui("text3"),
                               font=(UI_FONT, FS_HINT), anchor="w", justify="left", wraplength=380)
        self.pw_sub.pack(anchor="w", fill="x", pady=(2, 0))
        self.password_sw = ToggleSwitch(pw_inner, self.password_var, palette=self._ui_pal)
        self.password_sw.pack(side="right")

        # 警示条（仅在真正会写入明文密码时出现）
        self.warn_banner = tk.Frame(parent, bg=self._ui("danger_bg"),
                                    highlightbackground=self._ui("danger"),
                                    highlightthickness=1)
        warn_inner = tk.Frame(self.warn_banner, bg=self._ui("danger_bg"))
        warn_inner.pack(fill="x", padx=10, pady=7)
        IconCanvas(warn_inner, "warning", size=13, color=self._ui("danger")).pack(side="left")
        tk.Label(warn_inner, text="密码将以明文写入文件，任何拿到该文件的人都能读取。",
                 bg=self._ui("danger_bg"), fg=self._ui("danger"), font=(UI_FONT, FS_HINT),
                 anchor="w", justify="left", wraplength=440).pack(side="left", padx=(6, 0))

    def _scope_row(self, parent, value, title, sub):
        """单选项行（自绘圆点 + 标题/说明两行，选中整行浅蓝底）。"""
        row = tk.Frame(parent, bg=self._ui("surface"))
        row.pack(fill="x", pady=2)
        ind = self._indicator(row, 13)
        ind.pack(side="left", padx=(10, 9), pady=9)
        txt = tk.Frame(row, bg=self._ui("surface"))
        txt.pack(side="left", fill="x", expand=True, pady=8)
        t_lbl = tk.Label(txt, text=title, bg=self._ui("surface"), fg=self._ui("text"),
                         font=(UI_FONT, FS_BODY, "bold"), anchor="w")
        t_lbl.pack(anchor="w", fill="x")
        s_lbl = tk.Label(txt, text=sub, bg=self._ui("surface"), fg=self._ui("text_sub"),
                         font=(UI_FONT, FS_HINT), anchor="w", justify="left", wraplength=430)
        s_lbl.pack(anchor="w", fill="x", pady=(2, 0))
        self._bind_all(row, lambda e, v=value: self.scope_var.set(v))
        return (value, row, ind, t_lbl, s_lbl)

    # ---------- 联动 ----------
    def _on_scope_change(self, *_):
        # 离开「全部」档时自动关掉密码开关：留着「开着却无效」的开关，
        # 就是界面与实际生效值静默不一致（本项目的复发坑）。
        if self.scope_var.get() != EXPORT_SCOPE_ALL and self.password_var.get():
            self.password_var.set(False)
        self._refresh_scopes()
        self._sync_password_row()

    def _refresh_scopes(self):
        cur = self.scope_var.get()
        for value, row, ind, t_lbl, s_lbl in self._scope_rows:
            on = (value == cur)
            bg = self._ui("primary_soft") if on else self._ui("surface")
            for w in (row, ind, t_lbl, s_lbl):
                w.config(bg=bg)
            self._paint_indicator(ind, on)
        self._update_size_hint()

    def _sync_password_row(self):
        is_all = (self.scope_var.get() == EXPORT_SCOPE_ALL)
        try:
            self.password_sw.set_state("normal" if is_all else "disabled")
        except Exception:
            pass
        self.pw_sub.config(
            text=("开启后密码以明文写入文件；本项不会被记住（每次导出都默认开启，"
                  "不需要时请手动关闭）"
                  if is_all else "选择「全部（含邮件配置）」后才可开启"))
        if is_all and self.password_var.get():
            if not self.warn_banner.winfo_manager():
                self.warn_banner.pack(fill="x", pady=(8, 0))
        elif self.warn_banner.winfo_manager():
            self.warn_banner.pack_forget()
        self.update_idletasks()

    def _update_size_hint(self):
        """粗略估算导出体积，让「导出内容」的选择有量感。"""
        approx = 0.6 + self.task_count * 0.34
        if self.scope_var.get() != EXPORT_SCOPE_TASKS:
            approx += 0.6
        if self.scope_var.get() == EXPORT_SCOPE_ALL:
            approx += 0.3
        try:
            self.size_lbl.config(text=f"预计生成 1 个文件 · 约 {approx:.1f} KB")
        except Exception:
            pass

    def _pick_dir(self):
        cur = self.dir_var.get().strip()
        try:
            chosen = filedialog.askdirectory(title="选择导出目录",
                                             initialdir=cur if os.path.isdir(cur) else None)
        except Exception:
            chosen = None
        if chosen:
            self.dir_var.set(chosen)
            self.update_idletasks()

    def _ok(self):
        scope = self.scope_var.get()
        self.result = {
            "scope": scope,
            "include_password": bool(scope == EXPORT_SCOPE_ALL and self.password_var.get()),
            "filename": self.filename,
            "directory": self.dir_var.get().strip(),
        }
        self.destroy()


class ImportConfigDialog(ThemedDialog):
    """导入配置对话框（V1.0.27 构建修订 10）。

    导出既然带了应用设置，导入就必须让用户看清「这次会改哪些东西」——否则一次
    导入就把目标机的邮件配置覆盖掉，没人预料得到。同时显式列出**不会被覆盖**
    的本机属性。
    result 为 None 表示取消，否则为
    ``{"import_tasks", "import_settings", "import_email", "import_host_id"}``。
    """

    def __init__(self, parent, file_name, meta, has_settings, has_email,
                 task_count, current_count, local_host_id="", palette=None,
                 has_host_id=False):
        super().__init__(parent)
        self._ui_pal = palette if palette is not None else dict(UI)
        self._parent = parent
        self._scrim = None
        self.file_name = file_name
        self.meta = meta if isinstance(meta, dict) else {}
        self.has_settings = bool(has_settings)
        self.has_email = bool(has_email)
        self.task_count = task_count
        self.current_count = current_count
        self.local_host_id = local_host_id
        self.has_host_id = bool(has_host_id)
        self.result = None

        self.tasks_var = tk.BooleanVar(value=task_count > 0)
        self.settings_var = tk.BooleanVar(value=self.has_settings)
        self.email_var = tk.BooleanVar(value=False)   # 默认不勾：本机 SMTP 可能已配好
        # 主机标识：默认不勾——保留本机现有标识，避免 A 机配置分发到 B 机后两台同名
        self.host_id_var = tk.BooleanVar(value=False)

        self.title("导入配置")
        self.transient(parent)
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.resizable(False, False)

        self._check_rows = []
        self._build()
        self.update_idletasks()
        self._center_on_parent(parent)
        self.update_idletasks()
        self._bind_dialog_dismiss(parent)
        self.focus_set()

    def _build(self):
        self.container = tk.Frame(self, bg=self._ui("surface"))
        self.container.pack(fill="both", expand=True)

        self.header = tk.Frame(self.container, bg=self._ui("surface"))
        self.header.pack(fill="x", side="top")
        self._build_header()

        self.footer = tk.Frame(self.container, bg=self._ui("bg"))
        self.footer.pack(fill="x", side="bottom")
        tk.Frame(self.footer, height=1, bg=self._ui("border")).pack(fill="x", side="top")
        self._build_footer()

        body = tk.Frame(self.container, bg=self._ui("surface"))
        body.pack(fill="both", expand=True, padx=24, pady=(0, 6))
        self._build_body(body)

    def _build_header(self):
        inner = tk.Frame(self.header, bg=self._ui("surface"))
        inner.pack(fill="x", padx=24, pady=(14, 12))
        IconCanvas(inner, "check", size=20, color=self._ui("ok")).pack(side="left")
        tbox = tk.Frame(inner, bg=self._ui("surface"))
        tbox.pack(side="left", padx=(10, 0), fill="x", expand=True)
        tk.Label(tbox, text="导入配置", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_TITLE, "bold")).pack(anchor="w")
        tk.Label(tbox, text=self.file_name, bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=("Consolas", 8), anchor="w", justify="left",
                 wraplength=440).pack(anchor="w", pady=(2, 0))
        close_ic = IconCanvas(inner, "close", size=16, color=self._ui("text_sub"))
        close_ic.pack(side="right")
        close_ic.bind("<Button-1>", lambda e: self._request_close())
        close_ic.bind("<Enter>", lambda e: close_ic.set_color(self._ui("text")))
        close_ic.bind("<Leave>", lambda e: close_ic.set_color(self._ui("text_sub")))
        tk.Frame(self.header, height=1, bg=self._ui("border")).pack(side="bottom", fill="x")

    def _build_footer(self):
        tk.Label(self.footer, text="覆盖前自动生成 config 备份", bg=self._ui("bg"),
                 fg=self._ui("text3"), font=(UI_FONT, FS_HINT)).pack(side="left", padx=24, pady=13)
        btns = tk.Frame(self.footer, bg=self._ui("bg"))
        btns.pack(side="right", padx=24, pady=13)
        RoundedButton(btns, "取消", variant="ghost", width=84, height=32, font_size=FS_BODY,
                      palette=self._ui_pal, command=self._request_close).pack(side="left", padx=(0, 10))
        self.ok_btn = RoundedButton(btns, "导入", variant="primary", width=104, height=32,
                                    font_size=FS_BODY, palette=self._ui_pal, command=self._ok)
        self.ok_btn.pack(side="left")

    def _band(self, parent, label, hint=""):
        b = tk.Frame(parent, bg=self._ui("subtle"))
        b.pack(fill="x", pady=(14, 8))
        tk.Label(b, text=label, bg=self._ui("subtle"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY, "bold")).pack(side="left", padx=10, pady=6)
        if hint:
            tk.Label(b, text=hint, bg=self._ui("subtle"), fg=self._ui("text3"),
                     font=(UI_FONT, FS_HINT)).pack(side="right", padx=10)
        return b

    def _build_body(self, parent):
        # ---- 来源信息（来自文件 _meta；旧版文件缺失时显示 —）----
        self._band(parent, "来源信息", "读自文件 _meta")
        info = tk.Frame(parent, bg=self._ui("surface"))
        info.pack(fill="x")
        info.columnconfigure(0, minsize=96, weight=0)
        info.columnconfigure(1, weight=1)
        rows = (
            ("来源机器", str(self.meta.get("host_id") or "—")),
            ("导出时间", str(self.meta.get("exported_at") or "—")),
            ("程序版本", str(self.meta.get("app_version") or "—")),
            ("文件内容", self._content_summary()),
        )
        for i, (k, v) in enumerate(rows):
            tk.Label(info, text=k, bg=self._ui("surface"), fg=self._ui("text_sub"),
                     font=(UI_FONT, FS_BODY), anchor="w").grid(row=i, column=0, sticky="w", pady=3)
            tk.Label(info, text=v, bg=self._ui("surface"), fg=self._ui("text"),
                     font=("Consolas", 9), anchor="w", justify="left",
                     wraplength=440).grid(row=i, column=1, sticky="w", pady=3)

        # ---- 导入内容 ----
        self._band(parent, "导入内容", f"当前本机有 {self.current_count} 个任务")
        self._check_rows.append(self._check_row(
            parent, self.tasks_var, f"任务（{self.task_count} 条）",
            (f"将替换当前 {self.current_count} 个任务，覆盖前自动生成 config 备份"
             if self.current_count else "本机当前没有任务"),
            enabled=self.task_count > 0, danger=self.current_count > 0))
        self._check_rows.append(self._check_row(
            parent, self.settings_var, "应用设置",
            "节假日日历、日志保留天数、回溯补跑天数、分组、主题",
            enabled=self.has_settings,
            disabled_hint="此文件不含设置"))
        self._check_rows.append(self._check_row(
            parent, self.email_var, "邮件配置",
            "默认不勾：本机 SMTP 若已配好，覆盖后需重新验证连通性",
            enabled=self.has_email,
            disabled_hint="此文件不含邮件配置"))
        self._check_rows.append(self._check_row(
            parent, self.host_id_var, "同时导入主机标识",
            "默认不勾：保留本机现有标识，避免 A 机配置分发到 B 机后两台同名",
            enabled=self.has_host_id,
            disabled_hint="此文件不含主机标识"))

        # ---- 不会被覆盖的本机属性 ----
        keep = tk.Frame(parent, bg=self._ui("subtle"))
        keep.pack(fill="x", pady=(14, 0))
        k_inner = tk.Frame(keep, bg=self._ui("subtle"))
        k_inner.pack(fill="x", padx=10, pady=8)
        IconCanvas(k_inner, "info", size=13, color=self._ui("text_sub")).pack(side="left")
        host_now = self.local_host_id or "（未设置）"
        tk.Label(k_inner,
                 text=("以下本机属性默认不会被覆盖：主机标识（当前 " + host_now
                       + "） · 开机自启 · 上次导入/导出目录。\n"
                       "勾选上方「同时导入主机标识」后，来源机器的标识才会写入本机——"
                       "不勾则保留本机名称，避免 A 机配置分发到 B 机后两台同名。"),
                 bg=self._ui("subtle"), fg=self._ui("text_sub"), font=(UI_FONT, FS_HINT),
                 anchor="w", justify="left", wraplength=470).pack(side="left", padx=(6, 0))

    def _content_summary(self):
        bits = [f"{self.task_count} 个任务"]
        bits.append("含应用设置" if self.has_settings else "不含应用设置")
        bits.append("含邮件配置" if self.has_email else "不含邮件配置")
        pw = bool(self.meta.get("has_password"))
        bits.append("含 SMTP 密码（明文）" if pw else "不含 SMTP 密码")
        return " · ".join(bits)

    def _check_row(self, parent, var, title, sub, enabled=True, disabled_hint="",
                   danger=False):
        """复选行：自绘方框 + 标题/说明两行。``enabled=False`` 时置灰且不可点。"""
        row = tk.Frame(parent, bg=self._ui("surface"))
        row.pack(fill="x", pady=2)
        ind = self._indicator(row, 13)
        ind._kind = "check"        # type: ignore[attr-defined]
        ind.pack(side="left", padx=(10, 9), pady=9)
        txt = tk.Frame(row, bg=self._ui("surface"))
        txt.pack(side="left", fill="x", expand=True, pady=8)
        t_lbl = tk.Label(txt, text=title, bg=self._ui("surface"),
                         fg=self._ui("text") if enabled else self._ui("text3"),
                         font=(UI_FONT, FS_BODY, "bold"), anchor="w")
        t_lbl.pack(anchor="w", fill="x")
        sub_color = self._ui("text3") if not enabled else (
            self._ui("danger") if danger else self._ui("text_sub"))
        s_lbl = tk.Label(txt, text=(sub if enabled else disabled_hint), bg=self._ui("surface"),
                         fg=sub_color, font=(UI_FONT, FS_HINT), anchor="w", justify="left",
                         wraplength=430)
        s_lbl.pack(anchor="w", fill="x", pady=(2, 0))

        def _paint():
            on = bool(var.get()) and enabled
            self._paint_indicator(ind, on)
            if not enabled:
                ind.config(bg=self._ui("surface"))

        def _click(_e=None):
            if not enabled:
                return
            var.set(not var.get())
            _paint()

        if enabled:
            self._bind_all(row, _click)
        _paint()
        return (row, ind, t_lbl, s_lbl, _paint)

    def _ok(self):
        # 未勾选的分组一律不落地；勾了但文件里没有的分组也不可能出现（行被置灰）
        self.result = {
            "import_tasks": bool(self.tasks_var.get()),
            "import_settings": bool(self.settings_var.get() and self.has_settings),
            "import_email": bool(self.email_var.get() and self.has_email),
            # 主机标识默认不覆盖本机配置；仅当用户显式勾选且文件确实携带时才落地。
            "import_host_id": bool(self.host_id_var.get() and self.has_host_id),
        }
        # 构建修订 12：点击「导入」同样显式释放模态抓取，与「取消/Esc/点窗外」路径一致，
        # 避免主窗口残留 grab 导致底部按钮无法点击（表现为「按钮不见了/点了没反应」）。
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()


class HistoryDialog(ThemedDialog):
    """任务运行历史查看对话框（V1.0.19）。

    records: [{tid, ts, result(success/fail/skip), detail, source}]，最新在前。
    on_clear: 清空历史回调（由主程序负责持久化），可为 None。
    """
    RESULT_META = {
        "success": ("成功", "ok", "ok_bg"),
        "fail": ("失败", "danger", "danger_bg"),
        "skip": ("跳过", "muted", "muted_bg"),
    }
    SOURCE_META = {"schedule": "调度", "manual": "手动", "catchup": "补跑"}

    def __init__(self, parent, task: dict, records: list[dict], on_clear=None, palette=None):
        super().__init__(parent)
        self._ui_pal = palette if palette is not None else dict(UI)
        self.title(f"运行历史 - {task.get('name', '')}")
        self.transient(parent)
        self.resizable(True, True)
        self.geometry("720x430")
        self.minsize(600, 320)
        self.on_clear = on_clear
        self.records = list(records)

        c = tk.Frame(self, bg=self._ui("surface"))
        c.pack(fill="both", expand=True, padx=14, pady=14)

        top = tk.Frame(c, bg=self._ui("surface"))
        top.pack(fill="x", pady=(0, 8))
        tk.Label(top, text=f"任务: {task.get('name', '')}", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_SECTION, "bold")).pack(side="left")
        tk.Label(top, text=f"共 {len(self.records)} 条 · 每任务保留最近 {HISTORY_PER_TASK} 条",
                 bg=self._ui("surface"), fg=self._ui("text_sub"), font=(UI_FONT, FS_BODY)).pack(side="right")

        tree_frame = tk.Frame(c, bg=self._ui("surface"))
        tree_frame.pack(fill="both", expand=True)
        cols = ("time", "result", "source", "detail")
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings", height=14)
        tree.heading("time", text="时间")
        tree.heading("result", text="结果")
        tree.heading("source", text="来源")
        tree.heading("detail", text="详情")
        tree.column("time", width=150, anchor="w")
        tree.column("result", width=70, anchor="center")
        tree.column("source", width=70, anchor="center")
        tree.column("detail", width=380, anchor="w")
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="left", fill="y")
        tree.tag_configure("success", foreground=self._ui("ok"))
        tree.tag_configure("fail", foreground=self._ui("danger"))
        tree.tag_configure("skip", foreground=self._ui("muted"))
        self.tree = tree

        for rec in self.records:
            meta = self.RESULT_META.get(rec.get("result"), ("未知", self._ui("text"), self._ui("surface")))
            tree.insert("", "end", tags=(rec.get("result", "skip"),),
                        values=(rec.get("ts", ""), meta[0],
                                self.SOURCE_META.get(rec.get("source"), rec.get("source", "")),
                                rec.get("detail", "") or ""))

        btns = tk.Frame(c, bg=self._ui("surface"))
        btns.pack(fill="x", pady=(12, 0))
        self.clear_btn = tk.Button(btns, text="清空历史", width=10, command=self._clear,
                                   bg=self._ui("surface"), fg=self._ui("text"), relief="solid", bd=1)
        self.clear_btn.pack(side="left")
        tk.Button(btns, text="关闭", width=10, command=self.destroy,
                  bg=self._ui("primary"), fg=self._ui("primary_fg"), relief="flat", bd=0).pack(side="right")

    def _clear(self):
        if not self.records:
            return
        if not messagebox.askyesno("确认清空", f"确定清空该任务的全部 {len(self.records)} 条运行历史吗？"):
            return
        self.records = []
        for item in self.tree.get_children():
            self.tree.delete(item)
        if self.on_clear:
            self.on_clear()
        self.clear_btn.config(state="disabled")


class CatchUpDialog(ThemedDialog):
    """启动后发现『错过执行时间』的任务时弹出的补跑确认对话框。

    每个漏跑任务默认选『执行』；底部 60 秒倒计时，期间用户未操作则到点自动按
    当前选择（默认执行）处理。用户可逐个改为『跳过』后点确定，或点『全部跳过』。
    on_apply(task, execute) 由主程序实现，负责真正执行/跳过并写日志。
    """

    DEFAULT_WAIT = 60  # 默认等待秒数，超时自动按当前选择执行

    def __init__(self, parent, tasks: list[dict], on_apply, palette=None):
        super().__init__(parent)
        self._ui_pal = palette if palette is not None else dict(UI)
        self.title("错过执行时间的任务")
        self.transient(parent)
        self.grab_set()
        self.tasks = tasks
        self.on_apply = on_apply
        self.choices: dict = {}  # task id -> BooleanVar(True=执行, False=跳过)
        self._closed = False
        self._timer = None
        self._countdown = self.DEFAULT_WAIT
        self._build_ui()
        # 关闭窗口（X）视为超时默认：按当前选择（默认执行）处理
        self.protocol("WM_DELETE_WINDOW", self._timeout_apply)
        self._tick()

    def _build_ui(self):
        tk.Label(
            self,
            text="以下任务的上次执行时间已错过，是否现在执行？\n"
                 "（如 60 秒内未操作，系统将默认执行所选任务）",
            justify="left",
        ).pack(padx=14, pady=(12, 6))

        body = tk.Frame(self)
        body.pack(fill="x", padx=14)
        for t in self.tasks:
            var = tk.BooleanVar(value=True)
            self.choices[t.get("id")] = var
            row = tk.Frame(body)
            row.pack(fill="x", pady=3)
            # R1：显示『真实漏跑日期』，让用户看清是周几/哪天错过的
            md = t.get("_missed_date", "")
            date_part = f"  {self._date_label(md)}" if md else ""
            label = f"{t.get('name', '')}  ({t.get('time', '')}){date_part}"
            tk.Label(row, text=label, width=40, anchor="w").pack(side="left")
            tk.Radiobutton(row, text="执行", variable=var, value=True).pack(side="left", padx=8)
            tk.Radiobutton(row, text="跳过", variable=var, value=False).pack(side="left")

        self.count_var = tk.StringVar()
        tk.Label(self, textvariable=self.count_var, fg="#cf1322").pack(padx=14, pady=(4, 8))

        btn_frame = tk.Frame(self)
        btn_frame.pack(pady=(0, 12))
        tk.Button(btn_frame, text="确定", width=12, command=self._apply_now).pack(side="left", padx=8)
        tk.Button(btn_frame, text="全部跳过", width=12, command=self._skip_all).pack(side="left", padx=8)

    @staticmethod
    def _date_label(iso: str) -> str:
        """把 ISO 日期转成友好标签：今天 / 昨天 / 09-25 周五。"""
        try:
            d = datetime.strptime(iso, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            return iso
        today = datetime.now().date()
        delta = (today - d).days
        week = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][d.weekday()]
        if delta == 0:
            return f"今天({d.month:02d}-{d.day:02d} {week})"
        if delta == 1:
            return f"昨天({d.month:02d}-{d.day:02d} {week})"
        return f"{d.month:02d}-{d.day:02d} {week}"

    def _tick(self):
        if self._closed:
            return
        self.count_var.set(f"剩余 {self._countdown} 秒后系统将默认执行所选任务")
        if self._countdown <= 0:
            self._timeout_apply()
            return
        self._countdown -= 1
        self._timer = self.after(1000, self._tick)

    def _decisions(self) -> dict:
        return {tid: var.get() for tid, var in self.choices.items()}

    def _apply_now(self):
        # 用户主动点「确定」：按当前选择处理，defaulted=False 表示用户确认
        self._finish(self._decisions(), False)

    def _skip_all(self):
        # 用户主动点「全部跳过」：defaulted=False 表示用户确认
        self._finish({tid: False for tid in self.choices}, False)

    def _timeout_apply(self):
        # 超时或关闭窗口：系统按默认（执行）处理，defaulted=True 表示系统默认
        self._finish(self._decisions(), True)

    def _finish(self, decisions: dict, defaulted: bool):
        if self._closed:
            return
        self._closed = True
        if self._timer:
            self.after_cancel(self._timer)
        for t in self.tasks:
            self.on_apply(t, decisions.get(t.get("id"), True), defaulted)
        self.destroy()


class EmailSettingsDialog(ThemedDialog):
    """邮件通知设置对话框：配置全局 SMTP 与默认收件人，支持发送测试邮件。"""

    SECURITY_LABELS = ["SSL", "STARTTLS", "无加密"]
    SECURITY_VALUES = [EmailNotifier.SECURITY_SSL,
                       EmailNotifier.SECURITY_STARTTLS,
                       EmailNotifier.SECURITY_NONE]
    # 每种加密方式的推荐端口
    RECOMMENDED_PORT = {
        EmailNotifier.SECURITY_SSL: 465,
        EmailNotifier.SECURITY_STARTTLS: 587,
        EmailNotifier.SECURITY_NONE: 25,
    }

    def __init__(self, parent, settings: dict, notifier: EmailNotifier, palette=None):
        super().__init__(parent)
        self._ui_pal = palette if palette is not None else dict(UI)
        self.title("邮件通知设置")
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)
        self.settings = settings
        self.notifier = notifier
        cfg = settings.get("email") or {}
        if not isinstance(cfg, dict):
            cfg = {}

        pad = {"padx": 6, "pady": 3}

        self.enabled_var = tk.BooleanVar(value=bool(cfg.get("enabled", False)))
        tk.Checkbutton(self, text="启用邮件通知", variable=self.enabled_var,
                       command=self._toggle).pack(anchor="w", padx=14, pady=(12, 2))

        f = tk.Frame(self)
        f.pack(fill="x", padx=14, pady=4)

        tk.Label(f, text="SMTP 服务器:").grid(row=0, column=0, sticky="e", **pad)
        self.host_var = tk.StringVar(value=cfg.get("smtp_host", ""))
        tk.Entry(f, textvariable=self.host_var, width=26).grid(row=0, column=1, sticky="w", **pad)

        tk.Label(f, text="端口:").grid(row=1, column=0, sticky="e", **pad)
        self.port_var = tk.StringVar(value=str(cfg.get("port", 465)))
        self.port_entry = tk.Entry(f, textvariable=self.port_var, width=10)
        self.port_entry.grid(row=1, column=1, sticky="w", **pad)

        tk.Label(f, text="加密方式:").grid(row=2, column=0, sticky="e", **pad)
        self.security_var = tk.StringVar()
        sec = cfg.get("security", EmailNotifier.SECURITY_SSL)
        if sec not in self.SECURITY_VALUES:
            sec = EmailNotifier.SECURITY_SSL
        self.security_var.set(self.SECURITY_LABELS[self.SECURITY_VALUES.index(sec)])
        self.security_var.trace_add("write", self._on_security_change)
        ttk.Combobox(f, textvariable=self.security_var, values=self.SECURITY_LABELS,
                     state="readonly", width=12).grid(row=2, column=1, sticky="w", **pad)

        tk.Label(f, text="账号:").grid(row=3, column=0, sticky="e", **pad)
        self.user_var = tk.StringVar(value=cfg.get("username", ""))
        tk.Entry(f, textvariable=self.user_var, width=26).grid(row=3, column=1, sticky="w", **pad)

        tk.Label(f, text="密码:").grid(row=4, column=0, sticky="e", **pad)
        self.pass_var = tk.StringVar(value=cfg.get("password", ""))
        tk.Entry(f, textvariable=self.pass_var, show="*", width=26).grid(
            row=4, column=1, sticky="w", **pad)

        tk.Label(f, text="发件人:").grid(row=5, column=0, sticky="e", **pad)
        self.sender_var = tk.StringVar(value=cfg.get("sender", ""))
        tk.Entry(f, textvariable=self.sender_var, width=26).grid(row=5, column=1, sticky="w", **pad)

        tk.Label(f, text="默认收件人:").grid(row=6, column=0, sticky="e", **pad)
        self.default_rec_var = tk.StringVar(value=cfg.get("default_recipients", ""))
        tk.Entry(f, textvariable=self.default_rec_var, width=26).grid(
            row=6, column=1, sticky="w", **pad)
        tk.Label(f, text="(逗号分隔；任务未填收件人时使用)").grid(
            row=7, column=1, sticky="w", **pad)

        self._toggle()

        btn_frame = tk.Frame(self)
        btn_frame.pack(pady=(10, 14))
        self._test_btn = tk.Button(btn_frame, text="发送测试邮件", width=14, command=self._test)
        self._test_btn.pack(side="left", padx=6)
        tk.Button(btn_frame, text="确定", width=12, command=self._ok).pack(side="left", padx=6)
        tk.Button(btn_frame, text="取消", width=12, command=self.destroy).pack(side="left", padx=6)

    def _toggle(self):
        state = "normal" if self.enabled_var.get() else "disabled"
        for child in self.winfo_children():
            if isinstance(child, tk.Frame):
                for w in child.winfo_children():
                    try:
                        w.configure(state=state)
                    except Exception:
                        pass

    def _on_security_change(self, *args):
        """切换加密方式时把端口自动设为推荐值（用户可随后手动修改）。"""
        label = self.security_var.get()
        if label in self.SECURITY_LABELS:
            sec = self.SECURITY_VALUES[self.SECURITY_LABELS.index(label)]
            self.port_var.set(str(self.RECOMMENDED_PORT.get(sec, 465)))

    def _collect(self) -> dict:
        label = self.security_var.get()
        sec = self.SECURITY_VALUES[self.SECURITY_LABELS.index(label)] \
            if label in self.SECURITY_LABELS else EmailNotifier.SECURITY_SSL
        try:
            port = int(self.port_var.get())
        except (ValueError, TypeError):
            port = self.RECOMMENDED_PORT.get(sec, 465)
        return {
            "enabled": self.enabled_var.get(),
            "smtp_host": self.host_var.get().strip(),
            "port": port,
            "security": sec,
            "username": self.user_var.get().strip(),
            "password": self.pass_var.get(),
            "sender": self.sender_var.get().strip(),
            "default_recipients": self.default_rec_var.get().strip(),
        }

    def _ok(self):
        cfg = self._collect()
        self.settings["email"] = cfg
        self.destroy()

    def _test(self):
        cfg = self._collect()
        self.settings["email"] = cfg
        to = cfg.get("default_recipients", "").strip()
        if not to:
            messagebox.showwarning("发送测试邮件", "请先在『默认收件人』填写一个测试邮箱地址。")
            return
        # P0-2：改为后台线程发送，按钮转圈、完成后回显，避免最长 15s 假死。
        # on_result 在后台线程触发，必须用 self.after(0, ...) 回到主线程操作 Tk。
        btn = getattr(self, "_test_btn", None)
        if btn is not None and btn.winfo_exists():
            btn.config(state="disabled", text="发送中…")
        self.notifier.send_test(
            to, on_result=lambda m: self.after(0, lambda: self._on_test_result(m)))

    def _on_test_result(self, msg):
        # 由后台线程经 self.after(0, ...) 回到主线程调用
        btn = getattr(self, "_test_btn", None)
        if btn is not None and btn.winfo_exists():
            btn.config(state="normal", text="发送测试邮件")
        messagebox.showinfo("发送测试邮件", msg)


class DailyReportDialog(ThemedDialog):
    """每日报告设置（V1.0.61 修订 67）：开关/时间/星期/内容/CSV/测试发送。

    布局走 grid（左标签 108px 右对齐），与现有对话框令牌一致。
    P0 只启用任务运行相关项；内存/进程两项显示但标注"待 P1"，不参与构建。
    """

    SECTION_LABELS = [
        ("tasks", "各组任务运行状态", True),
        ("failures", "当日失败明细", True),
        ("restarts", "程序重启记录（仅 WinTask 自身）", True),
        ("memory", "内存超限（待 P1）", False),
        ("process", "进程消失（待 P1）", False),
    ]
    WEEK_LABELS = ["一", "二", "三", "四", "五", "六", "日"]

    def __init__(self, master, settings, notifier, palette=None):
        super().__init__(master)
        self.title("每日报告设置")
        self.transient(master)
        self.resizable(False, False)
        self._ui_pal = palette
        self.settings = settings
        self.notifier = notifier
        cfg = dict(_default_daily_report())
        cfg.update(settings.get("daily_report") or {})

        pad = {"padx": 12, "pady": 6}
        self.enabled_var = tk.BooleanVar(value=bool(cfg.get("enabled", False)))
        tk.Checkbutton(self, text="启用每日监控报告（定时汇总当天任务运行并发邮件）",
                       variable=self.enabled_var).grid(row=0, column=0, columnspan=2,
                                                       sticky="w", **pad)

        tk.Label(self, text="发送时间：").grid(row=1, column=0, sticky="e", **pad)
        self.time_var = tk.StringVar(value=str(cfg.get("send_time", "17:00")))
        tk.Entry(self, textvariable=self.time_var, width=10).grid(row=1, column=1, sticky="w", **pad)
        tk.Label(self, text="24 小时制 HH:MM", fg=self._ui("text_sub")).grid(
            row=1, column=2, sticky="w", **pad)

        tk.Label(self, text="发送星期：", anchor="ne").grid(row=2, column=0, sticky="ne", **pad)
        wf = tk.Frame(self); wf.grid(row=2, column=1, columnspan=2, sticky="w", **pad)
        wds = list(cfg.get("weekdays", [0, 1, 2, 3, 4]))
        self.week_vars = [tk.BooleanVar(value=i in wds) for i in range(7)]
        for i, lab in enumerate(self.WEEK_LABELS):
            tk.Checkbutton(wf, text=lab, variable=self.week_vars[i]).pack(side="left", padx=3)

        def _all_weekdays():
            for v in self.week_vars[:5]: v.set(True)
            for v in self.week_vars[5:]: v.set(False)

        def _all_days():
            for v in self.week_vars: v.set(True)

        qf = tk.Frame(self); qf.grid(row=3, column=1, columnspan=2, sticky="w", **pad)
        tk.Button(qf, text="工作日", width=8, command=_all_weekdays).pack(side="left", padx=3)
        tk.Button(qf, text="全选七天", width=9, command=_all_days).pack(side="left", padx=3)

        sec = cfg.get("sections", {})
        tk.Label(self, text="报告内容：", anchor="ne").grid(row=4, column=0, sticky="ne", **pad)
        sf = tk.Frame(self); sf.grid(row=4, column=1, columnspan=2, sticky="w", **pad)
        self.section_vars = {}
        for i, (key, label, default_on) in enumerate(self.SECTION_LABELS):
            self.section_vars[key] = tk.BooleanVar(value=bool(sec.get(key, default_on)))
            tk.Checkbutton(sf, text=label, variable=self.section_vars[key]).grid(
                row=i // 2, column=i % 2, sticky="w", padx=6, pady=2)

        self.only_err_var = tk.BooleanVar(value=bool(cfg.get("only_on_error", False)))
        self.csv_var = tk.BooleanVar(value=bool(cfg.get("include_csv", True)))
        tk.Checkbutton(self, text="仅当日有异常时才发送（不勾选则每天发送完整报告）",
                       variable=self.only_err_var).grid(row=5, column=0, columnspan=3,
                                                        sticky="w", **pad)
        tk.Checkbutton(self, text="将当天明细导出为 CSV 附件",
                       variable=self.csv_var).grid(row=6, column=0, columnspan=3,
                                                   sticky="w", **pad)

        bf = tk.Frame(self); bf.grid(row=7, column=0, columnspan=3, pady=12)
        tk.Button(bf, text="立即发送测试报告", width=18,
                  command=self._send_test).pack(side="left", padx=6)
        tk.Button(bf, text="取消", width=10, command=self.destroy).pack(side="left", padx=6)
        tk.Button(bf, text="保存", width=10, command=self._apply).pack(side="left", padx=6)

    def _collect(self):
        t = self.time_var.get().strip()
        try:
            hh, mm = [int(x) for x in t.split(":")]
            if not (0 <= hh <= 23 and 0 <= mm <= 59):
                raise ValueError
            t = f"{hh:02d}:{mm:02d}"
        except (ValueError, TypeError):
            t = "17:00"
        wds = [i for i, v in enumerate(self.week_vars) if v.get()]
        if not wds:
            wds = [0, 1, 2, 3, 4]
        return {
            "enabled": self.enabled_var.get(), "send_time": t, "weekdays": wds,
            "only_on_error": self.only_err_var.get(), "include_csv": self.csv_var.get(),
            "sections": {k: self.section_vars[k].get() for k in self.section_vars},
        }

    def _apply(self):
        new_cfg = self._collect()
        # 修订 69：保留去重日期（写入由 _check_daily_report 管理，不属于用户设置），
        # 否则用户一打开对话框保存就抹掉 last_sent_date，当天可能重发。
        old_last = (self.settings.get("daily_report") or {}).get("last_sent_date")
        if old_last:
            new_cfg["last_sent_date"] = old_last
        self.settings["daily_report"] = new_cfg
        self.destroy()

    def _send_test(self):
        """用当前（未保存）配置立即生成并发送一封报告，验证通道。"""
        cfg = self._collect()
        try:
            subject, body, csv_text, _ = build_daily_report(
                [], [], socket.gethostname() or "unknown",
                datetime.now().strftime("%Y-%m-%d"), 0, cfg["sections"])
        except Exception as e:
            messagebox.showerror("测试报告", f"生成报告失败: {e}")
            return
        att = (f"当日明细_{datetime.now().strftime('%Y%m%d')}.csv", csv_text) \
            if cfg["include_csv"] else None
        err = self.notifier.send_report(subject, body,
                                        _split_addresses(
                                            (self.settings.get("email") or {}).get("default_recipients", "")),
                                        attachment=att)
        if err:
            messagebox.showerror("测试报告", err)
        else:
            messagebox.showinfo("测试报告", "测试报告已发送成功。")


class HolidaySettingsDialog(ThemedDialog):
    """节假日日历设置（V1.0.43）：多行编辑，逐段日期；实时统计 + 错误标红。

    数据落在 settings["holidays"]（list[str]，每行一段，形如 2026-01-01~2026-01-03）。
    """

    def __init__(self, parent, settings: dict, palette=None):
        super().__init__(parent)
        self._ui_pal = palette if palette is not None else dict(UI)
        self.title("节假日设置")
        self.transient(parent)
        self.grab_set()
        self.resizable(True, True)
        self.settings = settings
        raw = settings.get("holidays", []) or []
        if not isinstance(raw, list):
            raw = []
        initial = "\n".join(str(r) for r in raw)

        tk.Label(self, text="节假日日历（每行一段，区间含端点）", anchor="w").pack(
            padx=14, pady=(12, 2), fill="x")
        tk.Label(
            self,
            text="支持 20260101、2026-01-01、区间 2026-01-01~2026-01-03 或 20260101,20260103；"
                 "单 token 即 1 天假期。多年可继续追加。",
            anchor="w", fg="#666666", font=("TkDefaultFont", 9),
        ).pack(padx=14, pady=(0, 6), fill="x")

        self.text = tk.Text(self, width=48, height=12, wrap="none")
        self.text.pack(padx=14, pady=4, fill="both", expand=True)
        self.text.insert("1.0", initial)
        self.text.tag_config("bad", foreground="#DC2626")
        self.text.bind("<KeyRelease>", self._on_text)

        self.stat_var = tk.StringVar(value="")
        tk.Label(self, textvariable=self.stat_var, anchor="w",
                 fg="#2563EB", font=("TkDefaultFont", 9)).pack(
            padx=14, pady=(0, 6), fill="x")

        btn_frame = tk.Frame(self)
        btn_frame.pack(pady=(6, 14))
        tk.Button(btn_frame, text="确定", width=12, command=self._ok).pack(side="left", padx=8)
        tk.Button(btn_frame, text="取消", width=12, command=self.destroy).pack(side="left", padx=8)

        self._on_text()

    def _current_lines(self):
        return [ln for ln in self.text.get("1.0", "end-1c").split("\n")]

    def _on_text(self, *args):
        self.text.tag_remove("bad", "1.0", "end")
        lines = self._current_lines()
        good, bad = parse_holiday_calendar(lines)
        for idx, _tok in bad:
            self.text.tag_add("bad", f"{idx + 1}.0", f"{idx + 1}.end")
        seg = len([ln for ln in lines if ln.strip()])
        tip = f" · {len(bad)} 行无法解析（已标红，将忽略）" if bad else ""
        self.stat_var.set(f"已识别 {seg} 段假期 · 共 {len(good)} 天{tip}")

    def _ok(self):
        lines = self._current_lines()
        good, bad = parse_holiday_calendar(lines)
        bad_idx = {i for i, _ in bad}
        # 仅保留能解析的有效行（保持书写顺序），忽略无法解析的行
        valid = [ln.strip() for i, ln in enumerate(lines) if ln.strip() and i not in bad_idx]
        self.settings["holidays"] = valid
        # 即时刷新内核日历（即便有坏行，也保存好的部分并生效）
        set_holiday_calendar(valid, self.settings.get("workdays_makeup", []))
        if bad:
            messagebox.showwarning(
                "部分行已忽略",
                f"有 {len(bad)} 行无法解析，已忽略；其余 {len(good)} 天假期已保存生效。\n"
                "已标红行：\n" + "\n".join(f"  第 {i + 1} 行: {t}" for i, t in bad),
            )
        self.destroy()


class _AnimatedGifLabel(tk.Label):
    """可播放 GIF 动画的 Label；加载失败时退化为静态首帧。V1.0.15 用于 Header 头像。"""

    def __init__(self, master, path, size=(36, 36), bg="#FFFFFF", delay=120):
        super().__init__(master, bg=bg, bd=0)
        self.frames = []
        self.delay = delay
        self._idx = 0
        self._after_id = None
        self._bg = bg
        self._load(path, size)
        self.bind("<Destroy>", lambda e: self._cancel())
        if self.frames:
            self.config(image=self.frames[0])
            self._animate()

    _hex_to_rgba = staticmethod(_hex_to_rgba)

    def _load(self, path, size):
        if not HAS_PIL or not os.path.exists(path):
            return
        try:
            with Image.open(path) as im:
                bg_rgba = self._hex_to_rgba(self._bg)
                for frame in ImageSequence.Iterator(im):
                    # 统一转 RGBA，按背景色合成，避免透明 GIF 出现黑/杂边
                    rgba = frame.convert("RGBA")
                    resized = rgba.resize(size, Image.LANCZOS)
                    bg = Image.new("RGBA", size, bg_rgba)
                    composited = Image.alpha_composite(bg, resized)
                    photo = ImageTk.PhotoImage(composited.convert("RGB"))
                    self.frames.append(photo)
        except Exception:
            # 加载失败：保持 frames 为空，调用方可回退到 emoji
            self.frames.clear()

    def _animate(self):
        if not self.frames:
            return
        self._idx = (self._idx + 1) % len(self.frames)
        self.config(image=self.frames[self._idx])
        self._after_id = self.after(self.delay, self._animate)

    def _cancel(self):
        if self._after_id is not None:
            self.after_cancel(self._after_id)
            self._after_id = None


class SchedulerApp:
    """主应用程序。"""

    def __init__(self):
        import time as _time
        _t0 = _time.perf_counter()
        self.root = tk.Tk()
        self.root.title(MAIN_WINDOW_TITLE)  # 修订 56：标题栏带版本，与寻窗共用单一来源
        self.root.geometry("1280x720")
        self.root.minsize(1100, 560)
        _set_window_icon(self.root)
        _install_toplevel_icon_hook()  # 修订 68：所有弹窗自动设同一图标
        _install_thread_excepthook()   # 修订 69：后台线程异常写日志（无控制台也不静默）

        self.tasks: list[dict] = []
        self.settings: dict = {"log_retention_days": 90, "autostart": get_autostart()}
        self.executor: TaskExecutor | None = None
        self.tray_icon = None
        self.suspended = False
        self._exit_logged = False  # 修订 70：_quit 写过 shutdown 后置位，供 main() 兜底去重
        self._log_lock = threading.Lock()
        self._cfg_lock = threading.Lock()  # P0-2：串行化配置写，杜绝并发写 scheduler_config.json
        # V1.0.19：运行历史（config/history.json），元素 {tid, ts, result, detail, source}
        self._history: list[dict] = []
        # P0-3：历史写盘去抖——内存累积，定时/退出时落盘，避免每分钟任务反复全量写盘
        self._history_dirty = False
        # V1.0.11：邮件通知器（实时读取 settings["email"]）
        self.email_notifier = EmailNotifier(
            settings_provider=lambda: self.settings, on_log=self._log_event)

        # V1.0.9：升级时迁移旧文件、确保目录存在
        _migrate_legacy_files()
        _ensure_base_dirs()

        # 构建修订 12：专业日志器（程序启动即就绪，后续所有操作均可记录）
        self.logger = AppLogger(LOG_DIR)
        self._start_time = datetime.now()
        _host_id = os.environ.get("WINTASK_HOST_ID") or socket.gethostname() or "unknown"
        self.logger.startup(
            version=APP_VERSION,
            pid=os.getpid(),
            os=platform.platform(),
            python=platform.python_version(),
            host_id=_host_id,
            theme=self.settings.get("theme", "light"),
            autostart=bool(self.settings.get("autostart")),
            config_file=CONFIG_FILE,
            log_dir=LOG_DIR,
        )

        self._build_menu()
        # 构建修订 16：首屏拆分——先让窗口框架就位并绘制，重活延后到事件循环首拍，
        # 配合 onedir 打包（去掉运行时解压）显著缩短「点击到可见」的启动耗时。
        try:
            self.root.update_idletasks()
        except Exception:
            pass
        self._t_start = _t0
        self.root.after(0, self._populate_app)

    def _populate_app(self):
        """构建修订 16：__init__ 延后的重活——UI 树 / 配置 / 历史 / 调度 / IPC。

        通过 root.after(0, ...) 在事件循环首拍执行，使空窗口先绘制、再填充内容，
        提升启动观感；其中日志清理进一步推迟到首屏后 2s，避免每次启动扫整目录阻塞。
        """
        import time as _time
        try:
            self._build_ui()
            self._load_config()
            self._load_history()    # V1.0.19：加载运行历史（内部刷新列表以显示统计）
            # V1.0.61 修订 67：记录 WinTask 当日自身启动次数（供日报"重启汇总"）
            self._bump_restart_count()
            self._start_executor()
            # P0-3：每 15 秒把累积的历史刷盘一次（不再每次执行全量写盘）
            self.root.after(15000, self._periodic_history_flush)
            self.root.protocol("WM_DELETE_WINDOW", self._on_close)
            # V1.0.10：单实例激活的 IPC 监听（第二实例发来 SHOW 时唤出主窗口）
            self._ipc_stop = threading.Event()
            self._start_ipc_listener()
            # V1.0.58 修订 63：托盘回调跨线程队列 + 主线程轮询（单击显示/隐藏修复）
            self._tray_queue = queue.Queue()
            self._tray_poll_after = self.root.after(120, self._poll_tray_actions)
            # 构建修订 16：日志清理移到首屏后 2s，避免每次启动扫整目录阻塞首屏
            self.root.after(2000, self._purge_old_logs)
        except Exception as _e:
            try:
                self.logger.info("Startup", f"延迟初始化失败: {_e}")
            except Exception:
                pass
            raise
        try:
            _dt = _time.perf_counter() - self._t_start
            self.logger.info("Startup", f"完全就绪耗时 {_dt:.2f}s")
        except Exception:
            pass

    def _build_menu(self):
        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        self.file_menu = file_menu
        file_menu.add_command(label="保存配置", command=self._save_config)
        file_menu.add_command(label="导入配置", command=self._import_config)
        file_menu.add_command(label="导出配置", command=self._export_config)
        file_menu.add_command(label="设置", command=self._show_settings)
        file_menu.add_command(label="节假日设置...", command=self._show_holiday_settings)
        file_menu.add_separator()
        # 注意：add_command 返回 None，需用 index("end") 记录该项索引供后续改标签
        file_menu.add_command(label="暂停调度", command=self._toggle_suspend)
        self.suspend_menu_item = file_menu.index("end")
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self._quit)
        menubar.add_cascade(label="文件", menu=file_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(label="执行日志", command=self._show_log_viewer)
        menubar.add_cascade(label="查看", menu=view_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="使用说明", command=self._show_help)
        help_menu.add_command(label="关于", command=self._show_about)
        menubar.add_cascade(label="帮助", menu=help_menu)

        self.root.config(menu=menubar)

    def _build_ui(self):
        """V1.0.21：主窗口整体重设计——左侧深色侧栏 + 右侧主区域。"""
        self.root.configure(bg=self._ui("bg"))
        # 运行时状态
        self.selected_id = None          # 当前主选中任务 id（右键/编辑等操作目标）
        self.selected_ids: set = set()   # V1.0.19：多选集合（Ctrl/Shift 多选、批量操作）
        self.filter_mode = "all"         # all / enabled / disabled
        self.group_mode = "flat"         # flat / grouped（P0：分组视图切换）
        self._collapsed: dict = {}       # P0：分组折叠态（仅内存，P2 才写盘持久化）
        self.theme_mode = self.settings.get("theme", "light")  # V1.0.25：light / dark
        self.status_var = tk.StringVar(value="就绪")
        self.status_disp_var = tk.StringVar(value="")  # 构建修订 15：状态显示文本（中段省略后）
        self._row_frames = {}            # id -> {frame, chk, next_main, next_sub, bg}
        self._imported_name = ""         # Footer 显示的已导入文件名
        self._current_view = "tasks"     # V1.0.21：侧栏当前视图
        self._task_errors = {}           # id -> [错误说明]（P1-2 脏数据校验结果）
        self._email_password_invalid = False  # P2-7：DPAPI 解密失败（跨机/主密钥变更）
        # V1.0.27 方案A：顶部时间条 / KPI / 月历
        self.calendar_selected = None    # date | None：月历选中日（用于按日筛选任务）
        self.big_clock = None            # BigClock 引用（1 秒刷新）
        self.mini_cal = None             # MiniCalendar 引用
        self._kpi = {}                   # 4 张 KPI 卡片的文本引用
        self.cal_reset_btn = None        # 搜索栏内「清除日期筛选」控件

        self._build_sidebar()
        self._build_mainarea()
        self._build_context_menu()

    # ---------- 通用小部件 ----------

    def _ghost_button(self, parent, text, command):
        """次要按钮（白底描边）。"""
        b = tk.Button(parent, text=text, command=command,
                      font=(UI_FONT, FS_BODY), bg=self._ui("surface"), fg=self._ui("text"),
                      activebackground=self._ui("row_hover"), activeforeground=self._ui("text"),
                      relief="solid", bd=1, padx=11, pady=4, cursor="hand2",
                      highlightbackground=self._ui("border"))
        return b

    def _primary_button(self, parent, text, command):
        """主按钮（蓝底白字）。"""
        b = tk.Button(parent, text=text, command=command,
                      font=(UI_FONT, FS_BODY, "bold"), bg=self._ui("primary"), fg=self._ui("primary_fg"),
                      activebackground=self._ui("primary_dark"), activeforeground=self._ui("primary_fg"),
                      relief="flat", bd=0, padx=15, pady=6, cursor="hand2")
        return b

    def _tool_icon_button(self, parent, icon, tip, command):
        """工具栏图标按钮（构建修订 7）：30×30 描边方块 + 线性图标。

        同时设了 width 与 height，因此 `pack_propagate(False)` 是安全的
        （只设 width 时会把高度塌成 1px，见构建修订 5 的布局崩）。
        """
        box = tk.Frame(parent, bg=self._ui("surface"), width=30, height=30,
                       highlightbackground=self._ui("border"), highlightthickness=1,
                       cursor="hand2")
        box.pack_propagate(False)
        self._theme_main_widgets.append((box, "surface"))
        ic = IconCanvas(box, icon, size=15, color=self._ui("text_sub"))
        ic.place(relx=0.5, rely=0.5, anchor="center")
        self._theme_main_widgets.append((ic, "surface"))

        def _enter(_e=None):
            box.config(bg=self._ui("row_hover"))
            ic.set_color(self._ui("primary"), bg=self._ui("row_hover"))

        def _leave(_e=None):
            box.config(bg=self._ui("surface"))
            ic.set_color(self._ui("text_sub"), bg=self._ui("surface"))

        for w in (box, ic):
            w.bind("<Button-1>", lambda e: command())
            w.bind("<Enter>", _enter)
            w.bind("<Leave>", _leave)
        self._set_tooltip(box, tip)
        return box

    def _post_io_menu(self):
        """底栏「导入 / 导出」按钮的下拉菜单（构建修订 7：两个按钮收拢为一个）。"""
        m = tk.Menu(self.root, tearoff=0, font=(UI_FONT, FS_BODY))
        m.add_command(label="导入配置…", command=self._import_config)
        m.add_command(label="导出配置…", command=self._export_config)
        try:
            m.tk_popup(self.io_btn.winfo_rootx(),
                       self.io_btn.winfo_rooty() + self.io_btn.winfo_height())
        finally:
            m.grab_release()

    def _toggle_calendar(self):
        """显示 / 隐藏月历卡片，把横向空间让给任务表（工具栏日历按钮）。"""
        panel = getattr(self, "cal_panel", None)
        if panel is None:
            return
        if self._cal_visible:
            panel.pack_forget()
        else:
            panel.pack(side="left", fill="y", padx=(24, 12), pady=(0, 12),
                       before=self.list_container)
        self._cal_visible = not self._cal_visible

    def _refresh_next(self):
        """重算「下次执行」并刷新列表与 KPI（工具栏刷新按钮）。"""
        self._refresh_list()
        self._tick_next_column_once()
        self.status_var.set(f"已刷新 · {datetime.now().strftime('%H:%M:%S')}")

    def _tick_next_column_once(self):
        """只执行一次「下次执行」刷新（不递归注册 30 秒定时器）。"""
        now = datetime.now()
        for tid, info in list(self._row_frames.items()):
            task = next((t for t in self.tasks if t.get("id") == tid), None)
            if not task:
                continue
            nxt = compute_next_scheduled(task, now) if task.get("enabled", True) else None
            self._set_next_labels(info, nxt, now)
        # V1.0.27 方案A：顺带刷新 KPI（近7日失败等随时间变化）
        self._update_kpi()
        self._update_header_subtitle()
        self._update_sidebar_status()   # 左下角「下次执行」随时间走动

    def _next_scheduled_time(self) -> "datetime | None":
        """跨全部启用任务返回最近的『下次执行』datetime；无则 None（供页头副标题与侧栏互补信息复用）。"""
        now = datetime.now()
        nxt = None
        for t in self.tasks:
            if not t.get("enabled", True):
                continue
            n = compute_next_scheduled(t, now)
            if n and (nxt is None or n < nxt):
                nxt = n
        return nxt

    def _update_header_subtitle(self):
        """页头副标题：V1.0.54 修订 59 改为「当前筛选」提示。

        修订 59 前这里显示「共N个任务 · N个已启用 · 下次执行 HH:MM:SS」，
        与 KPI 卡（总数/启用）和页头倒计时（下次执行）双重重复。现在 KPI 是
        统计主位、页头倒计时是下次执行主位，副标题只回答「当前在看哪一批」。
        """
        frame = getattr(self, "subtitle_lbl", None)
        if frame is None:
            return
        stats = getattr(self, "_sub_stats", None)
        if stats is None:
            return
        labels = {"all": "全部", "enabled": "已启用", "disabled": "已禁用"}
        mode = getattr(self, "filter_mode", "all")
        shown = len(self._get_filtered_tasks())
        try:
            stats.config(text=f"当前筛选：{labels.get(mode, '全部')} · 共 {shown} 条")
        except tk.TclError:
            pass

    def _update_sidebar_status(self):
        """左下角：互补信息——进程在线 + 下次执行（构建修订 21 指示器重构）。

        调度开/关状态由页头「运行中/已暂停」胶囊**唯一权威**表达；此处只报
        「进程是否活着 + 下一个计划的执行时刻」，与页头互不重复、也不矛盾。
        进程活着时绿点常驻；下次执行取所有启用任务的最近一次（与副标题同源）。
        """
        lbl = getattr(self, "sidebar_status_lbl", None)
        if lbl is None:
            return
        nxt = self._next_scheduled_time()
        text = "进程在线 · 下次 " + nxt.strftime("%H:%M") if nxt else "进程在线 · 暂无待执行"
        try:
            lbl.config(text=text)
        except tk.TclError:
            pass

    def _format_plan_cell(self, task: dict) -> str:
        """计划列文案（构建修订 7）：把周几压缩成「周一至五」这类区间表述。"""
        repeat = task.get("repeat", "once")
        t = (task.get("time") or "").strip()
        if repeat == "weekly":
            days = sorted({d for d in task.get("days", []) if isinstance(d, int) and 0 <= d <= 6})
            if not days:
                base = "每周"
            elif len(days) == 7:
                base = "每天"
            elif days == [0, 1, 2, 3, 4]:
                base = "周一至五"
            elif days == [5, 6]:
                base = "周六日"
            else:
                base = "周" + "、".join(WEEKDAYS[d][1] for d in days)
        elif repeat == "interval":
            n = int(task.get("every_n", 1) or 1)
            unit = (task.get("every_unit") or "days").lower()
            base = f"每 {n} {INTERVAL_UNIT_LABELS.get(unit, '天')}"
        elif repeat == "daily":
            base = "每天"
        else:
            base = "仅一次"
        return f"{base}  {t}".strip() if t else base

    def _icon_button(self, parent, text, command, event_cb=False):
        """行内图标按钮（线性图标 + 悬停变色）。"""
        _imap = {"play": "play", "pencil": "pencil", "dots": "dots"}
        b = IconCanvas(parent, _imap.get(text, "dots"), size=16, color=self._ui("text_sub"))
        b.configure(bg=parent.cget("bg"))
        if event_cb:
            b.bind("<Button-1>", command)
        else:
            b.bind("<Button-1>", lambda e: command())
        b.bind("<Enter>", lambda e: b.set_color(self._ui("primary")))
        b.bind("<Leave>", lambda e: b.set_color(self._ui("text_sub")))
        return b

    # ---------- V1.0.25：主题访问器 ----------
    def _ui(self, key: str) -> str:
        """按当前主题返回 UI 调色板颜色（light=UI / dark=UI_DARK）。"""
        from theme import UI_DARK
        if getattr(self, "theme_mode", "light") == "dark":
            return UI_DARK.get(key, UI[key])
        return UI[key]

    def _sb(self, key: str) -> str:
        """按当前主题返回侧栏调色板颜色（light=类常量 / dark=SIDEBAR_DARK）。"""
        from theme import SIDEBAR_DARK
        if getattr(self, "theme_mode", "light") == "dark":
            return SIDEBAR_DARK.get(key, getattr(type(self), "SIDEBAR_" + key.upper()))
        return getattr(type(self), "SIDEBAR_" + key.upper())

    def _ui_palette(self) -> dict:
        """返回当前主题完整 UI 调色板（供对话框等独立 Toplevel 随主题着色）。"""
        from theme import UI_DARK
        return UI_DARK if getattr(self, "theme_mode", "light") == "dark" else UI


    # ---------- V1.0.21：左侧深色侧栏 + 主区域 ----------

    SIDEBAR_BG = "#111827"
    SIDEBAR_BG_SEL = "#1F2937"
    SIDEBAR_BG_HOVER = "#1F2937"
    SIDEBAR_FG = "#D1D5DB"
    SIDEBAR_FG_SEL = "#FFFFFF"
    SIDEBAR_FG_DIM = "#6B7280"
    SIDEBAR_PRIMARY = "#2563EB"
    SIDEBAR_CLOCK_BG = "#0B0F19"      # 翻页时钟方块背景（深色）
    SIDEBAR_CLOCK_FG = "#FFFFFF"      # 方块内大数字（白色）
    SIDEBAR_CLOCK_DIM = "#9CA3AF"     # 标签灰字
    SIDEBAR_CLOCK_GAP = "#1F2937"     # 翻页缝（暗灰线）
    SIDEBAR_OK = "#10B981"            # 运行中/进程在线（侧栏始终深色底，浅色主题用此绿）

    WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

    def _build_sidebar_clock(self):
        """V1.0.27 修订 26（M2）：侧栏底部原 84×84 logo 改为「下次执行」迷你列表。

        顶部大时钟（BigClock）仍保留，由 1 秒定时器刷新时间与倒计时；侧栏底部
        改展示接下来将要执行的任务（最多 3 条），与页头副标题同源、互不重复。
        """
        box = tk.Frame(self.sidebar, bg=self._sb("bg"))
        box.pack(side="bottom", fill="x", padx=14, pady=(0, 14))
        self.sidebar_clock = box  # 保留旧属性名，兼容既有引用

        # V1.0.35（修订 40）：原左下角品牌 logo（小红伞）已上移至左上角品牌区
        # （见 _build_sidebar），此处不再重复显示，仅保留「下次执行」迷你列表。
        hdr = tk.Label(box, text="下次执行", bg=self._sb("bg"), fg=self._sb("fg_dim"),
                       font=(UI_FONT, FS_HINT, "bold"))
        hdr.pack(anchor="w", pady=(0, 6))
        self._sidebar_upcoming_hdr = hdr

        rows = tk.Frame(box, bg=self._sb("bg"))
        rows.pack(fill="x")
        self._upcoming_rows_frame = rows
        self._update_sidebar_upcoming()

        # 1 秒定时器：刷新顶部大时钟；每 30 秒顺带刷新侧栏「下次执行」列表
        self._clock_tick_n = 0
        self._update_sidebar_clock()  # V1.0.44 修订 49：启动即显示系统时钟，无需等首跳
        self._clock_after_id = self.root.after(1000, self._clock_tick)

    def _render_sidebar_logo(self):
        """侧栏品牌 mark（小红伞）。V1.0.34 恢复；V1.0.35 上移至左上角品牌位并放大。

        logo.png（256×256 RGBA，藏蓝圆角方块 + 红白风车）按 64×64 渲染到左上角品牌
        Label（V1.0.35 起移除 logo 右侧品牌字样「Scheduler / Windows 定时任务」，仅保留
        放大后的 logo 作为唯一品牌 mark）；PIL 缺失或资源不可用时回退为「S」字标，
        绝不因图标问题导致启动失败。
        """
        lbl = getattr(self, "_sidebar_logo_lbl", None)
        if lbl is None or not lbl.winfo_exists():
            return
        try:
            if HAS_PIL and ImageTk is not None:
                p = _resource_path("logo.png")
                if os.path.exists(p):
                    im = Image.open(p).convert("RGBA").resize((64, 64), Image.LANCZOS)
                    self._sidebar_logo_img = ImageTk.PhotoImage(im)
                    lbl.configure(image=self._sidebar_logo_img, text="")
                    return
        except Exception:
            pass
        # 回退：纯文本字标，绝不抛异常影响启动
        try:
            lbl.configure(image="", text="S", font=(UI_FONT, FS_BRAND, "bold"),
                          fg=self._sb("primary"), bg=self._sb("bg"))
        except Exception:
            pass

    def _update_sidebar_upcoming(self):
        """重建侧栏「下次执行」迷你列表（最多 3 条启用任务，按下次执行升序）。

        M2：取代原 84×84 品牌 logo。无启用任务时显示占位文案；主题切换后由
        _apply_theme 重新调用本方法以按新主题重着色动态行。
        """
        frame = getattr(self, "_upcoming_rows_frame", None)
        if frame is None or not frame.winfo_exists():
            return
        for child in list(frame.winfo_children()):
            try:
                child.destroy()
            except tk.TclError:
                pass
        now = datetime.now()
        items = []
        for t in self.tasks:
            if not t.get("enabled", True):
                continue
            n = compute_next_scheduled(t, now)
            if n:
                items.append((n, t.get("name", "未命名任务")))
        items.sort(key=lambda x: x[0])
        if not items:
            ph = tk.Label(frame, text="暂无待执行任务", bg=self._sb("bg"),
                          fg=self._sb("fg_dim"), font=(UI_FONT, FS_BODY))
            ph.pack(anchor="w", pady=2)
            return
        for n, name in items[:3]:
            row = tk.Frame(frame, bg=self._sb("bg"))
            row.pack(fill="x", pady=1)
            disp = name if len(name) <= 7 else name[:7] + "…"
            nm = tk.Label(row, text=disp, bg=self._sb("bg"), fg=self._sb("fg"),
                          font=(UI_FONT, FS_BODY), anchor="w")
            nm.pack(side="left")
            tm = tk.Label(row, text=n.strftime("%m-%d %H:%M"), bg=self._sb("bg"),
                          fg=self._sb("fg_dim"), font=(UI_FONT, FS_HINT))
            tm.pack(side="right", padx=(8, 0))

    def _clock_tick(self):
        """V1.0.27 修订 4：1 秒定时器，仅刷新顶部大时钟与倒计时。"""
        if not self.root.winfo_exists():
            return
        self._update_sidebar_clock()
        self._check_daily_report()  # V1.0.61 修订 67：每秒比对发送时刻（当天只发一次）
        self._clock_tick_n = getattr(self, "_clock_tick_n", 0) + 1
        if self._clock_tick_n % 30 == 0:
            self._update_sidebar_upcoming()  # M2：侧栏「下次执行」列表每 30 秒刷新一次
        self._clock_after_id = self.root.after(1000, self._clock_tick)

    # ---- 每日报告（V1.0.61 修订 67）----

    def _bump_restart_count(self):
        """记录当日 WinTask 自身启动次数（轻量：只写一个 settings 计数器）。"""
        try:
            today = datetime.now().strftime("%Y-%m-%d")
            rec = self.settings.get("daily_report_restarts") or {}
            if rec.get("date") != today:
                rec = {"date": today, "count": 0}
            rec["count"] = int(rec.get("count", 0)) + 1
            self.settings["daily_report_restarts"] = rec
            self._save_config()
        except Exception:
            pass

    def _check_daily_report(self):
        """每秒比对：星期匹配 + 已过发送时刻 + 当天未发 → 触发日报。

        修订 69（V1.0.63）：修两处漏发/重发 bug——
          1) 原判定 `strftime("%H:%M") == send_time` 卡死在那一分钟，主线程被
             弹窗/耗时操作占住即永久漏发。改「已过发送时刻即触发」，17:00 之后
             启动的程序也会补发当天报告（语义：当天只发一次）。
          2) 去重日期原本只在内存 `_daily_report_sent_date`，重启清零会重发。
             改为同时写进 settings["daily_report"]["last_sent_date"] 并落盘，
             内存变量保留作快速路径。
        """
        try:
            cfg = self.settings.get("daily_report") or {}
            if not cfg.get("enabled", False):
                return
            now = datetime.now()
            if now.weekday() not in cfg.get("weekdays", [0, 1, 2, 3, 4]):
                return
            # 发送时刻解析（"HH:MM"，非法值回退 17:00）
            try:
                hh, mm = (str(cfg.get("send_time", "17:00")).split(":") + ["0", "0"])[:2]
                due = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
            except (ValueError, TypeError):
                due = now.replace(hour=17, minute=0, second=0, microsecond=0)
            if now < due:
                return  # 还没到点
            day = now.strftime("%Y-%m-%d")
            if cfg.get("last_sent_date") == day:
                self._daily_report_sent_date = day  # 同步内存快速路径
                return
            if getattr(self, "_daily_report_sent_date", None) == day:
                return
            self._daily_report_sent_date = day
            cfg["last_sent_date"] = day
            # 落盘去重日期：即使发送失败/进程重启也不重发（与发送前标记的旧语义一致）
            try:
                self._save_config()
            except Exception:
                pass
            self._send_daily_report(day, cfg)
        except Exception:
            pass

    def _send_daily_report(self, day: str, cfg: dict):
        """构建并后台发送日报；失败只写日志，不影响调度。"""
        def _work():
            try:
                rec = self.settings.get("daily_report_restarts") or {}
                rc = int(rec.get("count", 1)) if rec.get("date") == day else 1
                host = self.settings.get("host_id") or socket.gethostname() or "unknown"
                subject, body, csv_text, has_error = build_daily_report(
                    self.tasks, self._history, host, day, rc, cfg.get("sections", {}))
                if cfg.get("only_on_error", False) and not has_error:
                    return
                to = _split_addresses((self.settings.get("email") or {}).get("default_recipients", ""))
                if not to:
                    self._log_event({}, "失败", "每日报告未发送：未配置默认收件人")
                    return
                att = (f"当日明细_{day.replace('-','')}.csv", csv_text) if cfg.get("include_csv", True) else None
                err = self.email_notifier.send_report(subject, body, to, attachment=att)
                if err:
                    self._log_event({}, "失败", f"每日报告发送失败: {err}")
                else:
                    self._log_event({}, "执行", "每日报告已发送")
            except Exception as e:
                try:
                    self._log_event({}, "失败", f"每日报告生成异常: {e}")
                except Exception:
                    pass
        threading.Thread(target=_work, daemon=True).start()

    def _update_sidebar_clock(self):
        """每秒刷新：页头大时钟与倒计时 + 侧栏运行时长簇。

        V1.0.54 修订 59：删去侧栏系统时钟（与页头大时钟重复），本函数不再碰它。
        """
        now = datetime.now()
        # V1.0.27 方案A：刷新顶部大时钟与倒计时
        if getattr(self, "big_clock", None) is not None:
            self.big_clock.set_now(now)
            self.big_clock.set_countdown(self._next_task_countdown(now))
        # 修订 53：侧栏「运行时长」簇每秒刷新（程序时长粒度到分）
        self._update_sidebar_runtime()

    # ---------- 修订 53：侧栏「运行时长」簇 ----------
    def _build_sidebar_runtime(self, parent):
        """修订 53：侧栏底部「运行时长」簇——系统已开机(不含睡眠) + 程序已运行。

        数据全部复用既有状态：系统开机时刻由 _system_boot_time() 推算（GetTickCount64，
        不含睡眠，符合「已开机」标准语义）；程序启动时刻复用 self._start_time（与主窗口
        退出日志同源）；每秒由 _clock_tick → _update_sidebar_clock 刷新（无需新增定时器）。
        程序时长粒度到「分」（需求：不要到秒）。侧栏在浅/暗主题下均为深色，全部颜色经
        self._sb() 取用，并登记到 _theme_sidebar_widgets / _rt_fg_widgets 以支持主题切换。
        """
        box = tk.Frame(parent, bg=self._sb("bg"))
        box.pack(fill="x", pady=(8, 4))

        hdr = tk.Label(box, text="运行时长", bg=self._sb("bg"), fg=self._sb("fg_dim"),
                       font=(UI_FONT, FS_HINT, "bold"))
        hdr.pack(anchor="w", pady=(0, 4))

        # 系统已开机（不含睡眠）
        self._rt_up_name = tk.Label(box, text="系统已开机", bg=self._sb("bg"),
                                    fg=self._sb("fg_dim"), font=(UI_FONT, FS_HINT))
        self._rt_up_name.pack(anchor="w")
        self._rt_up_val = tk.Label(box, text="—", bg=self._sb("bg"),
                                   fg=self._sb("fg"), font=(UI_FONT, FS_BODY))
        self._rt_up_val.pack(anchor="w")
        self._rt_up_at = tk.Label(box, text="开机于 —", bg=self._sb("bg"),
                                  fg=self._sb("fg_dim"), font=(UI_FONT, FS_HINT))
        self._rt_up_at.pack(anchor="w", pady=(0, 4))

        # 程序已运行
        self._rt_run_name = tk.Label(box, text="程序已运行", bg=self._sb("bg"),
                                     fg=self._sb("fg_dim"), font=(UI_FONT, FS_HINT))
        self._rt_run_name.pack(anchor="w")
        self._rt_run_val = tk.Label(box, text="—", bg=self._sb("bg"),
                                    fg=self._sb("fg"), font=(UI_FONT, FS_BODY))
        self._rt_run_val.pack(anchor="w")
        self._rt_run_at = tk.Label(box, text="启动于 —", bg=self._sb("bg"),
                                   fg=self._sb("fg_dim"), font=(UI_FONT, FS_HINT))
        self._rt_run_at.pack(anchor="w")

        # 供主题切换重着色：通用循环只回写 bg，这里单独登记 fg 角色
        self._rt_widgets = [box, hdr, self._rt_up_name, self._rt_up_val,
                            self._rt_up_at, self._rt_run_name, self._rt_run_val,
                            self._rt_run_at]
        self._rt_fg_widgets = [
            (hdr, "hdr"), (self._rt_up_name, "name"), (self._rt_up_val, "val"),
            (self._rt_up_at, "at"), (self._rt_run_name, "name"),
            (self._rt_run_val, "val"), (self._rt_run_at, "at"),
        ]
        self._update_sidebar_runtime()

    def _update_sidebar_runtime(self):
        """修订 53：刷新侧栏「运行时长」簇。每秒由 _update_sidebar_clock 调用；
        程序时长粒度到「分」（需求：不要到秒）。"""
        if not hasattr(self, "_rt_up_val") or not self._rt_up_val.winfo_exists():
            return
        now = datetime.now()
        # 系统已开机（不含睡眠）
        boot = _system_boot_time()
        if boot is not None:
            self._rt_up_val.config(text=_fmt_duration_min((now - boot).total_seconds()))
            self._rt_up_at.config(text="开机于 " + boot.strftime("%m-%d %H:%M"))
        else:
            self._rt_up_val.config(text="不可用")
            self._rt_up_at.config(text="开机于 —")
        # 程序已运行
        start = getattr(self, "_start_time", None)
        if start is not None:
            self._rt_run_val.config(text=_fmt_duration_min((now - start).total_seconds()))
            self._rt_run_at.config(text="启动于 " + start.strftime("%m-%d %H:%M"))
        else:
            self._rt_run_val.config(text="—")
            self._rt_run_at.config(text="启动于 —")

    def _build_sidebar(self):
        """V1.0.21：左侧深色侧栏（logo + 5 菜单 + 底部状态/版本）。"""
        self.sidebar = tk.Frame(self.root, bg=self._sb("bg"), width=220)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        # 品牌区
        brand = tk.Frame(self.sidebar, bg=self._sb("bg"))
        brand.pack(fill="x", pady=(18, 24), padx=18)
        self._brand_frame = brand
        # V1.0.35（修订 40）：品牌 mark 统一为小红伞 logo（logo.png 32×32）。
        # 隐藏原蓝底「S」方块——它与左下角重复的第二个 logo 曾并存；现为唯一品牌 mark。
        self._sidebar_logo_lbl = tk.Label(brand, bg=self._sb("bg"), bd=0,
                                          highlightthickness=0)
        self._sidebar_logo_lbl.pack(side="left")
        self._render_sidebar_logo()
        # V1.0.35（修订 41）：移除 logo 右侧品牌字样「Scheduler / Windows 定时任务」，
        # 左上角仅保留放大后的小红伞 logo 作为唯一品牌 mark（详见 _render_sidebar_logo）。

        # 菜单
        self._sidebar_items = {}  # key -> {"frame":, "icon":, "text":, "badge":}
        menu = tk.Frame(self.sidebar, bg=self._sb("bg"))
        menu.pack(fill="x", padx=8, pady=(8, 0))

        # V1.0.35（修订 41）：移除侧栏「＋ 新建任务」主色按钮与动作区/页面区分隔线；
        # 新建任务改由右上角工具栏按钮（new_task_btn）承担，左上角仅保留品牌 logo。

        # 页面区标签
        self._sidebar_page_lbl = tk.Label(menu, text="概览", bg=self._sb("bg"),
                                          fg=self._sb("fg_dim"),
                                          font=(UI_FONT, FS_HINT, "bold"))
        self._sidebar_page_lbl.pack(anchor="w", padx=6, pady=(0, 4))

        for icon, text, key, badge, callback in [
            ("clock", "任务", "tasks", None, None),
            ("file", "日志", "exec_log", 0, self._show_log_viewer),
            ("settings", "设置", "settings", None, self._show_settings),
        ]:
            self._make_sidebar_item(menu, icon, text, key, badge, callback)

        # 底部翻页时钟（V1.0.22）+ 运行状态
        self._build_sidebar_clock()
        foot = tk.Frame(self.sidebar, bg=self._sb("bg"))
        foot.pack(side="bottom", fill="x", padx=18, pady=18)

        # V1.0.54 修订 59：删除侧栏大时钟——它与页头大时钟显示同一个
        # datetime.now()（每秒两处同步跳动），属完全冗余。时间统一由页头承担，
        # 侧栏改由下方「运行中 · 下次 HH:MM」一行表达状态语义。
        dot_frame = tk.Frame(foot, bg=self._sb("bg"))
        dot_frame.pack(anchor="w")
        self.sidebar_dot = tk.Label(dot_frame, text="●", font=(UI_FONT, FS_BODY),
                                    bg=self._sb("bg"), fg=self._sb("ok"))
        self.sidebar_dot.pack(side="left")
        self.sidebar_status_lbl = tk.Label(dot_frame, text="进程在线",
                                           bg=self._sb("bg"), fg=self._sb("ok"),
                                           font=(UI_FONT, FS_BODY))
        self.sidebar_status_lbl.pack(side="left", padx=(4, 0))
        # 修订 53：侧栏「运行时长」簇（系统已开机 / 程序已运行），插入「进程在线」与「版本」之间
        self._build_sidebar_runtime(foot)
        # 修订 56：版本号移出侧栏 → 标题栏 + 页头徽标；侧栏底部不再显示版本，
        # 腾出的空间留给主题切换按钮（上移一行）。
        # V1.0.25：主题切换按钮（线性图标 + 文字）
        _tm = self.theme_mode if hasattr(self, "theme_mode") else "light"
        th_frame = tk.Frame(foot, bg=self._sb("bg"), cursor="hand2")
        th_frame.pack(anchor="w", pady=(6, 0))
        self.theme_toggle_icon = IconCanvas(th_frame,
                                            "moon" if _tm == "light" else "sun", size=14,
                                            color=self._sb("fg_dim"))
        self.theme_toggle_icon.pack(side="left", padx=(0, 6))
        self.theme_toggle_lbl = tk.Label(th_frame,
                                         text="暗色主题" if _tm == "light" else "浅色主题",
                                         bg=self._sb("bg"), fg=self._sb("fg_dim"), font=(UI_FONT, FS_BODY))
        self.theme_toggle_lbl.pack(side="left")
        for _w in (th_frame, self.theme_toggle_icon, self.theme_toggle_lbl):
            _w.bind("<Button-1>", lambda e: self._toggle_theme())
        self.theme_toggle_btn = th_frame
        # V1.0.27 修订 3：容器 Frame 的底色不会随子控件自动变化，一并登记，
        # 否则暗色下品牌区/菜单区/时钟区仍沿用浅色主题的侧栏底色。
        self._theme_sidebar_widgets = (brand, menu,
                                       self.sidebar_clock, self._sidebar_logo_lbl,
                                       self._sidebar_upcoming_hdr,
                                       foot, dot_frame, self.sidebar_dot,
                                       self.sidebar_status_lbl,
                                       self.theme_toggle_btn,
                                       *self._rt_widgets)

        # 默认选中「定时任务」
        self._highlight_sidebar("tasks")
        self._refresh_sidebar_badge()

    def _make_sidebar_item(self, parent, icon, text, key, badge, callback):
        """V1.0.21：侧栏单项（图标 + 文字 + 可选数字徽章 + 选中蓝条）。

        V1.0.45 修订 50：本方法本身零改动，修的是它引用的 ``widgets._ICONS``
        ——「日志」用 ``file``、「设置」用 ``settings``。这两个手绘矢量原语的
        几何原本是坏的（详情见 widgets.py 里同名键上方注释），小尺寸渲染出来
        分别是「缺左边框的半张纸」和「一撮散点」，与设计稿不符。
        """
        # 构建修订 18：行高 40 → 42，配合 11px 文字的可读性
        item = tk.Frame(parent, bg=self._sb("bg"), cursor="hand2", height=42)
        item.pack(fill="x", pady=1)
        item.pack_propagate(False)
        # 左侧蓝条（选中时显示）
        bar = tk.Frame(item, bg=self._sb("bg"), width=3)
        bar.pack(side="left", fill="y")
        bar.pack_propagate(False)
        _sb_icon = {"new": "plus", "tasks": "clock", "exec_log": "file",
                    "settings": "settings"}.get(key, "dots")
        icon_c = IconCanvas(item, _sb_icon, size=18, color=self._sb("fg"))
        icon_c.pack(side="left", padx=(12, 8), pady=11)
        text_lbl = tk.Label(item, text=text, font=(UI_FONT, FS_BODY),
                            bg=self._sb("bg"), fg=self._sb("fg"), anchor="w")
        text_lbl.pack(side="left", pady=11)
        # 数字徽章
        badge_lbl = None
        if badge is not None or key == "exec_log":
            badge_lbl = tk.Label(item, text=str(badge) if badge else "",
                                 bg=self._sb("bg"), fg="#FFFFFF",
                                 font=(UI_FONT, FS_BODY, "bold"))
            badge_lbl.pack(side="right", padx=(0, 14), pady=11)

        widgets = (item, icon_c, text_lbl, bar, badge_lbl) if badge_lbl else (item, icon_c, text_lbl, bar)
        for w in widgets:
            w.bind("<Button-1>", lambda e, k=key, cb=callback: self._on_sidebar_click(k, cb))
            w.bind("<Enter>", lambda e, k=key: self._sidebar_hover(k, True))
            w.bind("<Leave>", lambda e, k=key: self._sidebar_hover(k, False))
        self._sidebar_items[key] = {"frame": item, "icon": icon_c, "text": text_lbl,
                                      "bar": bar, "badge": badge_lbl}

    def _on_sidebar_click(self, key, callback):
        if callback is not None:
            callback()
        else:
            self._highlight_sidebar(key)

    def _highlight_sidebar(self, key):
        self._current_view = key
        for k, parts in self._sidebar_items.items():
            selected = (k == key and k != "new")
            bg = self._sb("bg_sel") if selected else self._sb("bg")
            parts["frame"].configure(bg=bg)
            parts["icon"].configure(bg=bg)
            parts["icon"].set_color(self._sb("fg_sel") if selected else self._sb("fg"))
            parts["text"].configure(bg=bg, fg=self._sb("fg_sel") if selected else self._sb("fg"))
            parts["bar"].configure(bg=self._sb("primary") if selected else self._sb("bg"))
            if parts["badge"]:
                parts["badge"].configure(bg=bg, fg="#FFFFFF")
        # 「新建任务」不视为切换视图，保持原色
        if "new" in self._sidebar_items:
            np = self._sidebar_items["new"]
            np["bar"].configure(bg=self._sb("bg"))

    def _sidebar_hover(self, key, entering):
        if key == self._current_view and key != "new":
            return  # 选中项不覆盖高亮
        if key not in self._sidebar_items:
            return
        parts = self._sidebar_items[key]
        bg = self._sb("bg_hover") if entering else self._sb("bg")
        for w in (parts["frame"], parts["icon"], parts["text"]):
            w.configure(bg=bg)

    def _refresh_sidebar_badge(self):
        """刷新执行日志徽章数字（今日日志行数）。"""
        if not hasattr(self, "_sidebar_items") or "exec_log" not in self._sidebar_items:
            return
        try:
            n = 0
            log_dir = LOG_DIR
            today = datetime.now().strftime("%y%m%d")
            p = os.path.join(log_dir, today + ".log")
            if os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    n = sum(1 for _ in f)
        except Exception:
            n = 0
        self._sidebar_items["exec_log"]["badge"].configure(text=str(n) if n else "")

    def _build_mainarea(self):
        """V1.0.21：右侧主区域（标题+描述+新建按钮 / 紧凑搜索筛选 / 极简列表 / 底部 Footer）。
        V1.0.25：所有颜色改用 self._ui() 访问器，支持暗色主题实时切换。"""
        self._theme_main_widgets = []   # V1.0.25：供 _apply_theme 重着色的主区域控件
        self._theme_cards = []          # 构建修订 19：RoundedCard 圆角卡，_apply_theme 末尾单独重绘

        self.mainarea = tk.Frame(self.root, bg=self._ui("bg"))
        self.mainarea.pack(side="left", fill="both", expand=True)
        self._theme_main_widgets.append((self.mainarea, "bg"))

        # 顶部 Header：标题 + 动态副标题 + 紧凑时钟 + 状态胶囊 + 新建按钮
        # V1.0.27 修订 4：原固定 height=70 + pack_propagate(False) 把内容压到 70px，
        # 副标题（需 ~23px）被裁成约 3px 细条；改为按内容自适应高度，彻底消除裁切。
        # 构建修订 7：原「大时钟卡片」压缩为页头右侧一行小字（BigClock 紧凑化），
        # 副标题改为动态汇总（任务总数 / 已启用 / 下次执行），空出来的宽度还给任务列表。
        hdr = tk.Frame(self.mainarea, bg=self._ui("bg"))
        hdr.pack(fill="x", side="top")
        self._theme_main_widgets.append((hdr, "bg"))
        title_box = tk.Frame(hdr, bg=self._ui("bg"))
        title_box.pack(side="left", padx=24, pady=(15, 13))
        self._theme_main_widgets.append((title_box, "bg"))
        # 修订 56：标题 + 版本徽标同排（徽标在右，副标题在下一行左对齐 → 互不相挤）
        title_row = tk.Frame(title_box, bg=self._ui("bg"))
        title_row.pack(anchor="w", fill="x")
        self._theme_main_widgets.append((title_row, "bg"))
        self.title_lbl = tk.Label(title_row, text="定时任务", bg=self._ui("bg"), fg=self._ui("text"),
                                  font=(UI_FONT, FS_TITLE, "bold"))
        self.title_lbl.pack(side="left")
        self._theme_main_widgets.append((self.title_lbl, "bg"))
        _badge_bg, _badge_fg = VERSION_BADGE_COLORS[getattr(self, "theme_mode", "light")]
        self.version_badge = tk.Label(title_row, text=f"{APP_NAME} {APP_VERSION_DISPLAY}",
                                      bg=_badge_bg, fg=_badge_fg,
                                      font=(UI_FONT, FS_HINT), padx=9, pady=2)
        self.version_badge.pack(side="left", padx=(10, 0))
        # V1.0.44 修订 49：副标题由单行 Label 改为「统计文字 · 下次执行 时间」三段式，
        # 「下次执行」与时间用主色 + Consolas 15pt 提级，与右上角大时钟同一视觉语言。
        self.subtitle_lbl = tk.Frame(title_box, bg=self._ui("bg"))
        self.subtitle_lbl.pack(anchor="w", pady=(3, 0))
        self._sub_stats = tk.Label(self.subtitle_lbl, text="", bg=self._ui("bg"),
                                    fg=self._ui("text_sub"), font=(UI_FONT, FS_HINT))
        self._sub_stats.pack(side="left")
        # 修订 59：删去「· 下次执行 HH:MM:SS」两段——与页头倒计时、侧栏列表重复。
        # 副标题现在只显示一行筛选提示，由 _update_header_subtitle 渲染。
        self._theme_main_widgets.append((self.subtitle_lbl, "bg"))
        right_hdr = tk.Frame(hdr, bg=self._ui("bg"))
        right_hdr.pack(side="right", padx=24, pady=(15, 13))
        self._theme_main_widgets.append((right_hdr, "bg"))
        # 紧凑时钟（日期 / HH:MM:SS / 距下个任务倒计时），由 1 秒循环驱动
        self.big_clock = BigClock(right_hdr, palette=self._ui_palette())
        self.big_clock.pack(side="left", padx=(0, 18))
        self._theme_main_widgets.append((self.big_clock, "bg"))
        self._update_big_clock()
        # 调度状态胶囊（浅绿底 + 绿字；暂停时切灰）
        self.sched_pill = tk.Frame(right_hdr, bg=self._ui("ok_bg"))
        self.sched_pill.pack(side="left", padx=(0, 10))
        self._theme_main_widgets.append((self.sched_pill, "ok_bg"))
        self.sched_dot = tk.Label(self.sched_pill, text="●", font=(UI_FONT, FS_BODY),
                                  bg=self._ui("ok_bg"), fg=self._ui("ok"))
        self.sched_dot.pack(side="left", padx=(10, 5), pady=4)
        self._theme_main_widgets.append((self.sched_dot, "ok_bg"))
        self.sched_state_lbl = tk.Label(self.sched_pill, text="运行中", font=(UI_FONT, FS_BODY),
                                        bg=self._ui("ok_bg"), fg=self._ui("ok_text"))
        self.sched_state_lbl.pack(side="left", padx=(0, 10), pady=4)
        self._theme_main_widgets.append((self.sched_state_lbl, "ok_bg"))
        self.new_task_btn = self._primary_button(right_hdr, "＋ 新建任务", self._add_task)
        self.new_task_btn.pack(side="left")
        sep1 = tk.Frame(self.mainarea, bg=self._ui("border"), height=1)
        sep1.pack(fill="x", side="top")
        self._theme_main_widgets.append((sep1, "border"))

        # 4 张等宽 KPI 概览卡（构建修订 7：取代原「大时钟卡 + KPI」时间条）
        self._build_kpi_row()

        # 工具栏：搜索 + 分段筛选 + 右侧图标按钮（日期筛选提示已移至底栏）
        bar = tk.Frame(self.mainarea, bg=self._ui("bg"))
        bar.pack(fill="x", side="top", padx=24, pady=(12, 8))
        self._theme_main_widgets.append((bar, "bg"))
        # 构建修订 19：搜索框外壳从直角描边卡改为圆角卡
        sw = RoundedCard(bar, fill_role="surface", border_role="border")
        sw.pack(side="left")
        self._theme_cards.append(sw)
        self.search_icon_c = IconCanvas(sw.inner, "search", size=14, color=self._ui("text3"))
        self.search_icon_c.pack(side="left", padx=(9, 5))
        self.search_icon_lbl = self.search_icon_c  # 兼容 _apply_theme 引用
        self._theme_main_widgets.append((self.search_icon_c, "surface"))
        ent = tk.Entry(sw.inner, bd=0, font=(UI_FONT, FS_BODY), width=32,
                       bg=self._ui("surface"), fg=self._ui("text"), insertbackground=self._ui("text"))
        ent.pack(side="left", ipady=6, padx=(0, 10))
        self.search_entry = ent
        self._add_placeholder(ent, "搜索任务名称或程序路径...")
        ent.bind("<KeyRelease>", lambda e: self._refresh_list())
        # 分段控件（选中项白底，容器浅灰底）
        seg = tk.Frame(bar, bg=self._ui("sunken"))
        seg.pack(side="left", padx=(12, 0))
        self._theme_main_widgets.append((seg, "sunken"))
        self.filter_buttons = {}
        for key, label in [("all", "全部"), ("enabled", "已启用"), ("disabled", "已禁用")]:
            b = tk.Label(seg, text=label, font=(UI_FONT, FS_BODY), padx=13, pady=6,
                         cursor="hand2")
            b.pack(side="left")
            b.bind("<Button-1>", lambda e, k=key: self._set_filter(k))
            self.filter_buttons[key] = b
        self._update_filter_pills()
        # 分组视图切换（P0）：平铺 / 按分组，紧接状态分段之后
        gmseg = tk.Frame(bar, bg=self._ui("sunken"))
        gmseg.pack(side="left", padx=(12, 0))
        self._theme_main_widgets.append((gmseg, "sunken"))
        self.group_mode_buttons = {}
        for key, label in [("flat", "平铺视图"), ("grouped", "按分组")]:
            b = tk.Label(gmseg, text=label, font=(UI_FONT, FS_BODY), padx=13, pady=6,
                         cursor="hand2")
            b.pack(side="left")
            b.bind("<Button-1>", lambda e, k=key: self._set_group_mode(k))
            self.group_mode_buttons[key] = b
        self._update_group_mode_pills()
        # 右侧工具按钮：管理分组、显示/隐藏月历、刷新下次执行时间
        acts = tk.Frame(bar, bg=self._ui("bg"))
        acts.pack(side="right")
        self._theme_main_widgets.append((acts, "bg"))
        self.group_mgr_btn = self._ghost_button(acts, "管理分组", self._open_group_manager)
        self.group_mgr_btn.pack(side="right", padx=(0, 6))
        # 构建修订 27 / M4：分组数从 KPI 卡迁到工具栏（紧邻「管理分组」左侧）
        self.group_count_lbl = tk.Label(acts, text="分组 0", bg=self._ui("bg"),
                                        fg=self._ui("text_sub"), font=(UI_FONT, FS_BODY))
        self.group_count_lbl.pack(side="right", padx=(0, 10))
        self._theme_main_widgets.append((self.group_count_lbl, "bg"))
        self.refresh_btn = self._tool_icon_button(acts, "refresh", "刷新下次执行时间", self._refresh_next)
        self.refresh_btn.pack(side="right")
        self.cal_toggle_btn = self._tool_icon_button(acts, "calendar", "显示 / 隐藏月历", self._toggle_calendar)
        self.cal_toggle_btn.pack(side="right", padx=(0, 6))

        # ===== 底部 Footer（构建修订 15：先占位，保证任意窗口高度下 44px 永不被主体挤压）=====
        sep2 = tk.Frame(self.mainarea, bg=self._ui("border"), height=1)
        sep2.pack(fill="x", side="bottom")
        self._theme_main_widgets.append((sep2, "border"))
        # 构建修订 18：底栏 44 → 56px，给按钮与状态文本更舒服的呼吸感
        foot = tk.Frame(self.mainarea, bg=self._ui("surface"), height=56)
        foot.pack(fill="x", side="bottom")
        foot.pack_propagate(False)
        self._theme_main_widgets.append((foot, "surface"))
        self.foot = foot
        # 构建修订 15：grid 三列——列0 统计(按内容) / 列1 状态(可压缩省略) / 列2 按钮(weight=0 永不被挤)
        foot.columnconfigure(0, weight=0, minsize=0)
        foot.columnconfigure(1, weight=1, minsize=0)
        foot.columnconfigure(2, weight=0, minsize=0)
        # 子控件用 grid，故需 grid_propagate(False) + 行 minsize 锁定底栏高度
        # （仅 pack_propagate 对 grid 子控件无效，否则底栏高度会被按钮高度拉低）
        # 构建修订 18：44 → 56，与「底栏 56px」的设计令牌一致。
        foot.rowconfigure(0, minsize=56)
        foot.grid_propagate(False)
        left = tk.Frame(foot, bg=self._ui("surface"))
        left.grid(row=0, column=0, sticky="w", padx=(24, 0))
        self._theme_main_widgets.append((left, "surface"))
        self.count_lbl = tk.Label(left, bg=self._ui("surface"), fg=self._ui("text_sub"), font=(UI_FONT, FS_BODY))
        self.count_lbl.pack(side="left")
        self._theme_main_widgets.append((self.count_lbl, "surface"))
        # 月历日期筛选提示（选中才占位，点击清除）
        self.cal_reset_btn = tk.Label(left, text="", font=(UI_FONT, FS_BODY), padx=9, pady=2,
                                      cursor="hand2", bg=self._ui("primary_soft"),
                                      fg=self._ui("primary_dark"))
        self.cal_reset_btn.bind("<Button-1>", lambda e: self._clear_calendar_selected())
        self._theme_main_widgets.append((self.cal_reset_btn, "primary_soft"))
        # 列1：状态提示（anchor=w，由 _truncate_status 中段省略，避免挤掉右侧按钮）
        self.status_lbl = tk.Label(foot, textvariable=self.status_disp_var, bg=self._ui("surface"),
                                   fg=self._ui("text3"), font=(UI_FONT, FS_BODY), anchor="w")
        self.status_lbl.grid(row=0, column=1, sticky="ew", padx=16)
        self._theme_main_widgets.append((self.status_lbl, "surface"))
        # 列2：操作按钮组（sticky=e，weight=0 保证完整 reqwidth，永不被文本挤掉）
        right = tk.Frame(foot, bg=self._ui("surface"))
        right.grid(row=0, column=2, sticky="e", padx=(0, 24))
        self._theme_main_widgets.append((right, "surface"))
        self.footer_btns = []
        # 构建修订 18：底栏按钮主次——「导入 / 导出」是最高频动作，改实心蓝主按钮；
        # 其余两颗保持描边（此前三颗等权，视觉上无主次）。
        self.io_btn = self._primary_button(right, "导入 / 导出", self._post_io_menu)
        self.io_btn.pack(side="right", padx=(6, 0))
        self.footer_btns.append(self.io_btn)
        self.suspend_btn = self._ghost_button(right, "暂停调度", self._toggle_suspend)
        self.suspend_btn.pack(side="right")
        self.footer_btns.append(self.suspend_btn)
        # 构建修订 12：底部新增「保存配置」按钮（与文件菜单的「保存配置」同源，便于随时手动落盘）
        self.save_btn = self._ghost_button(right, "保存配置", self._save_config)
        self.save_btn.pack(side="right", padx=(0, 6))
        self.footer_btns.append(self.save_btn)
        self._update_cal_reset_btn()
        # 状态文本写入时按当前列宽中段省略（所有 .status_var.set 经 trace 触发，无需逐处改）
        self.status_var.trace_add("write", lambda *a: self.root.after_idle(self._truncate_status))
        foot.bind("<Configure>", lambda e: self.root.after_idle(self._truncate_status))
        self.root.after_idle(self._truncate_status)

        # 主区域双栏（左月历卡片 / 右任务表）— 占据 footer 之上的剩余空间
        body = tk.Frame(self.mainarea, bg=self._ui("bg"))
        body.pack(fill="both", expand=True, side="top")
        self._theme_main_widgets.append((body, "bg"))
        self._body = body
        # 左：月历卡片（可由工具栏按钮折叠）
        self.cal_panel = self._build_calendar_panel(body)
        self._cal_visible = True
        # 右：任务表（表头固定 + 行区域滚动）
        # 构建修订 19：任务表容器 → 圆角卡（表头 / 列表放 inner，四角露窗口底色）
        self.list_container = RoundedCard(body, fill_role="surface", border_role="border")
        self.list_container.pack(fill="both", expand=True, side="left", padx=(0, 24), pady=(0, 12))
        self._theme_cards.append(self.list_container)
        self._build_table_header(self.list_container.inner)
        wrap = tk.Frame(self.list_container.inner, bg=self._ui("surface"))
        wrap.pack(fill="both", expand=True)
        self._theme_main_widgets.append((wrap, "surface"))
        self.list_canvas = tk.Canvas(wrap, bg=self._ui("surface"), highlightthickness=0)
        self._theme_main_widgets.append((self.list_canvas, "surface"))
        self.list_vsb = ttk.Scrollbar(wrap, orient="vertical", command=self.list_canvas.yview)
        self.list_canvas.configure(yscrollcommand=self.list_vsb.set)
        self.list_vsb.pack(side="right", fill="y")
        self.list_canvas.pack(side="left", fill="both", expand=True)
        self.list_inner = tk.Frame(self.list_canvas, bg=self._ui("surface"))
        self._theme_main_widgets.append((self.list_inner, "surface"))
        self._inner_id = self.list_canvas.create_window((0, 0), window=self.list_inner, anchor="nw")
        self.list_inner.bind("<Configure>", self._on_list_inner_configure)
        self.list_canvas.bind(
            "<Configure>", lambda e: self.list_canvas.itemconfig(self._inner_id, width=e.width))
        self.list_canvas.bind("<Enter>", lambda e: self.list_canvas.bind_all("<MouseWheel>", self._on_mousewheel))
        self.list_canvas.bind("<Leave>", lambda e: self.list_canvas.unbind_all("<MouseWheel>"))
        # 表头与列表画布等宽（滚动条宽度需在布局完成后量取）
        self.root.after_idle(self._sync_table_header)

    def _build_table_header(self, parent):
        """任务表表头（构建修订 7）：任务 / 计划 / 状态 / 操作。

        列宽与 `_make_task_row` 的 grid 列定义保持一致，二者等宽由
        `_sync_table_header` 在布局完成后按滚动条实际宽度补齐。
        """
        th = tk.Frame(parent, bg=self._ui("subtle"))
        th.pack(fill="x")
        self._theme_main_widgets.append((th, "subtle"))
        self._th_labels = []
        th.columnconfigure(0, weight=1, minsize=280)
        th.columnconfigure(1, weight=0, minsize=168)
        th.columnconfigure(2, weight=0, minsize=84)
        th.columnconfigure(3, weight=0, minsize=108)
        th.columnconfigure(4, weight=0, minsize=0)
        for i, text in enumerate(("任务", "计划", "状态", "操作")):
            # 「操作」列在行内是右对齐（sticky="e"），表头需同样右对齐才能对齐列头
            right = (i == 3)
            lbl = tk.Label(th, text=text, bg=self._ui("subtle"), fg=self._ui("text_sub"),
                           font=(UI_FONT, FS_BODY), anchor="e" if right else "w")
            lbl.grid(row=0, column=i, sticky="e" if right else "w",
                     padx=((16, 8) if i == 0 else ((8, 14) if right else (0, 8))), pady=13)
            # 表头只建一次，登记进主题清单；前景色在 _apply_theme 里统一回写
            self._theme_main_widgets.append((lbl, "subtle"))
            self._th_labels.append(lbl)
        self._th_spacer = tk.Frame(th, bg=self._ui("subtle"), width=0, height=1)
        self._th_spacer.grid(row=0, column=4, sticky="nsew")
        self._theme_main_widgets.append((self._th_spacer, "subtle"))
        sep = tk.Frame(parent, bg=self._ui("border"), height=1)
        sep.pack(fill="x")
        self._theme_main_widgets.append((sep, "border"))

    def _on_list_inner_configure(self, _event=None):
        """列表内容尺寸变化：更新滚动区域，并重新对齐表头与行（构建修订 28）。

        行内容变化（增删任务、星期胶囊/状态文案变宽）后，行的固定列宽度会变，
        必须重新同步表头；`<Configure>` 在几何稳定后触发，时机可靠。
        """
        try:
            self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all"))
        except tk.TclError:
            return
        self._sync_table_header()

    def _sync_table_header(self):
        """对齐表头与任务行（构建修订 7；修订 28 修正固定列错位）。

        表头与**每个任务行**是各自独立的 grid。行内固定列（计划/状态/操作）的内容可能
        超过其 minsize——如「计划」列含星期胶囊 + 时间时会到 ~177px（> minsize 168），
        使该行第 0 列比表头窄、固定列整体错位（审计实测「计划」列标题右移 9px）。
        修法：取**所有行**各固定列的最大实际宽度，统一回写到表头与每一行同名列的
        `minsize`（列宽跨行一致），再让表头右侧补白 = 滚动条宽度，使表头与行严格对齐。
        """
        sp = getattr(self, "_th_spacer", None)
        vsb = getattr(self, "list_vsb", None)
        if sp is None or vsb is None:
            return
        try:
            w = vsb.winfo_width()
            sp.config(width=w if w > 1 else 17)
        except tk.TclError:
            pass
        th = getattr(sp, "master", None)
        if th is None:
            return
        base = (168, 84, 108)   # 与 _build_table_header / _make_task_row 的 minsize 一致
        rows = [i.get("frame") for i in getattr(self, "_row_frames", {}).values()]
        rows = [r for r in rows if r is not None and r.winfo_exists()]
        if not rows:
            return
        maxw = list(base)
        for r in rows:
            for idx, col in enumerate((1, 2, 3)):
                try:
                    bb = r.grid_bbox(column=col, row=0)
                except tk.TclError:
                    continue
                if bb and bb[2] > maxw[idx]:
                    maxw[idx] = bb[2]
        # 幂等：表头与所有行的固定列 minsize 均已达标则跳过（避免无谓写入 → 抖动）。
        # 注意不能用「缓存签名」——每次 _refresh_list 都会重建行，新行的 minsize 又是初值，
        # 必须按**当前实际值**判定，确保新行也被统一列宽。
        try:
            need = False
            for idx, col in enumerate((1, 2, 3)):
                tgt = maxw[idx]
                if th.grid_columnconfigure(col)["minsize"] != tgt:
                    need = True
                    break
                if any(r.grid_columnconfigure(col)["minsize"] != tgt for r in rows):
                    need = True
                    break
            if not need:
                return
            for idx, col in enumerate((1, 2, 3)):
                th.columnconfigure(col, minsize=maxw[idx])
                for r in rows:
                    r.columnconfigure(col, minsize=maxw[idx])
        except tk.TclError:
            pass

    # ---------- V1.0.27 方案A：KPI + 月历（构建修订 7 版式） ----------
    def _build_kpi_row(self):
        """4 张等宽 KPI 概览卡（构建修订 7：取代原「大时钟卡 + KPI」时间条）。

        原时间条左侧的大时钟卡在 1280 宽窗口下占去约三分之一且大片留白，
        压缩进页头后，此处只保留 4 张等宽指标卡。
        """
        kpis = tk.Frame(self.mainarea, bg=self._ui("bg"))
        kpis.pack(fill="x", side="top", padx=24, pady=(4, 0))
        self._theme_main_widgets.append((kpis, "bg"))
        self._kpi = {}
        # 构建修订 27 / M4：5 → 4 卡，「分组数」迁到工具栏（见 _build_mainarea 的 acts）
        specs = [("total", "任务总数"), ("enabled", "已启用"),
                 ("today", "今日待执行"), ("fail7", "近 7 日失败")]
        for i, (key, title) in enumerate(specs):
            # 构建修订 19：直角描边卡 → 圆角 Canvas 卡（RC_CARD=8），消除「直角 vs 圆角」割裂
            card = RoundedCard(kpis, fill_role="surface", border_role="border")
            card.pack(side="left", fill="both", expand=True,
                      padx=(0 if i == 0 else 10, 0))
            self._theme_cards.append(card)
            # V1.0.55 修订 60：标签与数值同排（原来上下两行，卡高 ~76px）。
            # 标签在左、数字在右；数字收到 18pt（FS_KPI_INLINE）更紧凑。
            # 中间 Frame 登记为 surface，否则暗色主题下出现色块。
            row = tk.Frame(card.inner, bg=self._ui("surface"))
            row.pack(fill="x", padx=14, pady=10)
            self._theme_main_widgets.append((row, "surface"))
            tl = tk.Label(row, text=title, bg=self._ui("surface"), fg=self._ui("text_sub"),
                          font=(UI_FONT, FS_BODY))
            tl.pack(side="left")
            # 数值颜色由 _update_kpi 动态决定（为 0 时用主文字色，非 0 时用语义色）
            val = tk.Label(row, text="0", bg=self._ui("surface"), fg=self._ui("text"),
                           font=(UI_FONT, FS_KPI_INLINE, "bold"))
            val.pack(side="right")
            self._kpi[key] = {"val": val, "title": tl}
        self._update_kpi()

    def _build_calendar_panel(self, parent):
        """左侧月历卡片：MiniCalendar + 底栏图例（构建修订 7：图例并入卡片底栏）。"""
        # 构建修订 19：月历面板 → 圆角卡（子控件放 inner 内缩，避免 MiniCalendar 直角角戳出圆角）
        panel = RoundedCard(parent, fill_role="surface", border_role="border", width=286)
        panel.pack(side="left", fill="y", padx=(24, 12), pady=(0, 12))
        panel.pack_propagate(False)
        self._theme_cards.append(panel)
        self.mini_cal = MiniCalendar(panel.inner, palette=self._ui_palette(),
                                     on_select=self._set_calendar_selected)
        self.mini_cal.pack(fill="both", expand=True)
        # 图例（常驻底栏）：有任务圆点 + 今日日期
        legend = tk.Frame(panel.inner, bg=self._ui("surface"))
        legend.pack(fill="x", side="bottom", padx=14, pady=(0, 12))
        self._theme_main_widgets.append((legend, "surface"))
        sep = tk.Frame(legend, bg=self._ui("border"), height=1)
        sep.pack(fill="x", pady=(0, 8))
        self._theme_main_widgets.append((sep, "border"))
        lrow = tk.Frame(legend, bg=self._ui("surface"))
        lrow.pack(fill="x")
        self._theme_main_widgets.append((lrow, "surface"))
        dot = tk.Canvas(lrow, width=6, height=6, bg=self._ui("surface"), highlightthickness=0)
        dot.pack(side="left", padx=(1, 5))
        dot.create_oval(0, 0, 5, 5, fill=self._ui("cal_dot"), outline="")
        lg1 = tk.Label(lrow, text="有任务", bg=self._ui("surface"), fg=self._ui("text_sub"),
                       font=(UI_FONT, FS_HINT))
        lg1.pack(side="left")
        lg2 = tk.Label(lrow, text=f"今天 {datetime.now().day} 日", bg=self._ui("surface"),
                       fg=self._ui("text3"), font=(UI_FONT, FS_HINT))
        lg2.pack(side="right")
        self._cal_legend = (dot, lg1, lg2)
        return panel

    def _update_big_clock(self):
        """刷新大时钟日期/时间 + 距下个任务倒计时。"""
        if self.big_clock is None:
            return
        now = datetime.now()
        self.big_clock.set_now(now)
        self.big_clock.set_countdown(self._next_task_countdown(now))

    def _next_task_countdown(self, now) -> str:
        """计算距最近一次未来执行的倒计时文案。"""
        best = None
        for t in self.tasks:
            if not t.get("enabled", True):
                continue
            nxt = compute_next_scheduled(t, now)
            if nxt and (best is None or nxt < best):
                best = nxt
        if best is None:
            return "暂无待执行任务"
        secs = int((best - now).total_seconds())
        if secs < 0:
            return "即将执行"
        days, rem = divmod(secs, 86400)
        hours, rem = divmod(rem, 3600)
        mins = rem // 60
        if days > 0:
            s = f"{days}天{hours}小时"
        elif hours > 0:
            s = f"{hours}小时{mins}分"
        elif mins > 0:
            s = f"{mins}分钟"
        else:
            s = "不足 1 分钟"
        return f"距下一个任务 {s}"

    def _update_kpi(self):
        """刷新 4 张 KPI 卡数字。"""
        if not getattr(self, "_kpi", None):
            return
        total = len(self.tasks)
        enabled = sum(1 for t in self.tasks if t.get("enabled", True))
        today = datetime.now().date()
        today_n = sum(1 for t in self.tasks
                      if t.get("enabled", True) and matches_on_date(t, today))
        cutoff = datetime.now() - timedelta(days=7)
        fail7 = 0
        for rec in getattr(self, "_history", []):
            if rec.get("result") != "fail":
                continue
            ts = rec.get("ts")
            if not isinstance(ts, str):
                continue
            try:
                dt = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            if dt >= cutoff:
                fail7 += 1
        # 构建修订 7：数值为 0 时用主文字色（避免"0"也染成高亮/血红），非 0 才上语义色
        self._kpi["total"]["val"].config(text=str(total), fg=self._ui("text"))
        self._kpi["enabled"]["val"].config(text=str(enabled), fg=self._ui("text"))
        self._kpi["today"]["val"].config(
            text=str(today_n),
            fg=self._ui("primary") if today_n else self._ui("text"))
        self._kpi["fail7"]["val"].config(
            text=str(fail7),
            fg=self._ui("danger") if fail7 else self._ui("text"))
        # 构建修订 27 / M4：分组数从 KPI 卡迁到工具栏「分组 N」
        if getattr(self, "group_count_lbl", None) is not None:
            self.group_count_lbl.configure(text=f"分组 {len(self._group_names())}")

    def _compute_due_days(self, year, month) -> set:
        """计算某年某月内、命中周期的任务日集合（用于月历打点）。"""
        ndays = _cal.monthrange(year, month)[1]
        due = set()
        for t in self.tasks:
            if not t.get("enabled", True):
                continue
            for d in range(1, ndays + 1):
                if matches_on_date(t, datetime(year, month, d).date()):
                    due.add(d)
        return due

    def _set_calendar_selected(self, date):
        """月历点击某日：设置选中并刷新列表（仅显示该日有任务的行）。"""
        self.calendar_selected = date
        if self.mini_cal is not None:
            self.mini_cal.set_selected(date)
        self._update_cal_reset_btn()
        self._refresh_list()

    def _clear_calendar_selected(self):
        """清除月历日期筛选。"""
        self.calendar_selected = None
        if self.mini_cal is not None:
            self.mini_cal.set_selected(None)
        self._update_cal_reset_btn()
        self._refresh_list()

    def _update_cal_reset_btn(self):
        """刷新底栏的日期筛选提示（构建修订 7：由工具栏移到底栏常驻）。

        V1.0.27 修订 3：未选中日期时必须 pack_forget 而不是只清空文字，
        否则一个空的浅色 Label 会常驻（看起来像多出来一个空方块）。
        """
        if self.cal_reset_btn is None:
            return
        sel = getattr(self, "calendar_selected", None)
        if sel is None:
            self.cal_reset_btn.config(text="", bg=self._ui("primary_soft"),
                                      fg=self._ui("primary_dark"))
            self.cal_reset_btn.pack_forget()
            return
        self.cal_reset_btn.config(
            text=f"已筛选 {sel.month}月{sel.day}日  ✕",
            bg=self._ui("primary"), fg=self._ui("primary_fg"))
        self.cal_reset_btn.pack(side="left", padx=(10, 0))

    def _format_subtitle(self, task: dict) -> str:
        """V1.0.21：列表副标题（动作 + 路径/提醒 + 历史统计灰字）。"""
        action = task.get("action", "启动")
        if action == "显示提醒":
            sub = (task.get("args", "") or "提醒内容").strip() or "提醒内容"
        else:
            sub = (task.get("path", "") or "—").strip() or "—"
        ok_n, fail_n, skip_n = self._history_stats(task.get("id"))
        stat = ""
        if ok_n or fail_n or skip_n:
            stat = f"   ·   成功 {ok_n} · 失败 {fail_n}"
            if skip_n:
                stat += f" · 跳过 {skip_n}"
        return (sub + stat).strip()

    # ---------- 顶部 Header ----------

    def _add_placeholder(self, entry, text, var=None):
        """占位提示（委托给模块级 add_placeholder，避免与主窗口/对话框重复实现）。"""
        return add_placeholder(entry, self._ui, text, var=var)

    def _search_text(self) -> str:
        e = getattr(self, "search_entry", None)
        if e is None or getattr(e, "_ph_on", False):
            return ""
        return e.get().strip().lower()

    def _update_filter_pills(self):
        """分段控件着色（构建修订 7）：选中项白底 + 主文字加粗，未选中融入浅灰底。"""
        for key, b in self.filter_buttons.items():
            if key == self.filter_mode:
                b.config(bg=self._ui("surface"), fg=self._ui("text"),
                         font=(UI_FONT, FS_BODY, "bold"))
            else:
                b.config(bg=self._ui("sunken"), fg=self._ui("text_sub"),
                         font=(UI_FONT, FS_BODY))

    def _set_filter(self, key):
        self.filter_mode = key
        self._update_filter_pills()
        self._refresh_list()

    # ---------- P0：分组视图切换 ----------
    def _update_group_mode_pills(self):
        """分组分段控件着色（与 _update_filter_pills 同款）。"""
        for key, b in getattr(self, "group_mode_buttons", {}).items():
            if key == self.group_mode:
                b.config(bg=self._ui("surface"), fg=self._ui("text"),
                         font=(UI_FONT, FS_BODY, "bold"))
            else:
                b.config(bg=self._ui("sunken"), fg=self._ui("text_sub"),
                         font=(UI_FONT, FS_BODY))

    def _set_group_mode(self, key):
        if key not in ("flat", "grouped"):
            return
        self.group_mode = key
        self.settings["group_mode"] = key
        self._update_group_mode_pills()
        self._refresh_list()
        # 视图偏好轻量落盘，下次打开保持（不影响任务数据）
        try:
            self._save_config()
        except Exception:
            pass

    def _group_names(self) -> list:
        """返回用户自定义分组名列表（不含内置「未分组」）。"""
        return [g for g in self.settings.get("groups", []) if g and g != "未分组"]

    def _create_group(self, name: str) -> str:
        """新建分组并落盘，返回最终写入的分组名。"""
        name = (name or "").strip()
        if not name or name == "未分组":
            return ""
        gs = self.settings.setdefault("groups", [])
        if name not in gs:
            gs.append(name)
            try:
                self._save_config()
            except Exception:
                pass
        return name

    def _render_grouped(self, tasks, now):
        """按分组渲染可折叠分组标题 + 组内任务行（P0-4）。"""
        user_groups = self.settings.get("groups", []) or []
        # 展示顺序：未分组 在前，其余按用户定义顺序；仅显示有可见任务的组
        order = ["未分组"] + [g for g in user_groups if g and g != "未分组"]
        by_group: dict = {}
        for t in tasks:
            by_group.setdefault(t.get("group") or "未分组", []).append(t)
        ordered = [g for g in order if g in by_group]
        for g in by_group:                      # 脏数据兜底：未列出的组追加在末尾
            if g not in ordered:
                ordered.append(g)
        for g in ordered:
            self._make_group_header(g, len(by_group[g]))
            if self._collapsed.get(g, False):
                continue
            for task in by_group[g]:
                self._make_task_row(task, now)

    def _make_group_header(self, group: str, count: int):
        """可折叠分组标题行（P0-4）。"""
        collapsed = self._collapsed.get(group, False)
        header = tk.Frame(self.list_inner, bg=self._ui("bg"))
        header.pack(fill="x")
        header.columnconfigure(0, weight=1)
        arrow = tk.Label(header, text="▾" if not collapsed else "▸",
                         bg=self._ui("bg"), fg=self._ui("text"),
                         font=(UI_FONT, FS_BODY, "bold"), width=2, cursor="hand2")
        arrow.pack(side="left", padx=(10, 4), pady=6)
        tk.Label(header, text=group, bg=self._ui("bg"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY, "bold")).pack(side="left", pady=6)
        tk.Label(header, text=f"{count}", bg=self._ui("bg"), fg=self._ui("text3"),
                 font=(UI_FONT, FS_HINT)).pack(side="left", padx=(6, 0), pady=6)
        # 右侧「管理分组」入口
        mgr = self._icon_button(header, "pencil", self._open_group_manager)
        mgr.pack(side="right", padx=(0, 10))
        header.bind("<Button-1>", lambda e, g=group: self._toggle_group_collapse(g))
        arrow.bind("<Button-1>", lambda e, g=group: self._toggle_group_collapse(g))
        self._theme_main_widgets.append((header, "bg"))

    def _toggle_group_collapse(self, group: str):
        self._collapsed[group] = not self._collapsed.get(group, False)
        self._refresh_list()

    def _center_toplevel_on_parent(self, win):
        """把独立 Toplevel 居中于主窗口（用于管理分组弹窗）。"""
        try:
            win.update_idletasks()
            pw, ph = self.root.winfo_width(), self.root.winfo_height()
            px, py = self.root.winfo_rootx(), self.root.winfo_rooty()
            w, h = win.winfo_width(), win.winfo_height()
            x = max(0, px + (pw - w) // 2)
            y = max(0, py + (ph - h) // 2)
            win.geometry(f"+{x}+{y}")
        except tk.TclError:
            pass

    def _open_group_manager(self, focus=None):
        """P1：管理分组对话框——增 / 改名 / ↑↓排序 / 删除。

        删除分组时把组内任务移回「未分组」；「未分组」为内置分组，不在列表内、
        不可改名或删除。任何改动即时落盘并刷新任务列表与 KPI。
        """
        win = tk.Toplevel(self.root)
        win.title("管理分组")
        win.transient(self.root)
        win.resizable(False, True)
        win.configure(bg=self._ui("surface"))
        try:
            win.grab_set()
        except tk.TclError:
            pass

        tk.Label(win, text="用户分组", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY, "bold")).pack(anchor="w", padx=16, pady=(14, 0))
        tk.Label(win, text="「未分组」为内置分组，不可改名 / 删除；删除某分组会将其下任务移回「未分组」。",
                 bg=self._ui("surface"), fg=self._ui("text3"), font=(UI_FONT, FS_HINT),
                 wraplength=320, justify="left").pack(anchor="w", padx=16, pady=(2, 8))

        lb = tk.Listbox(win, height=8, width=34, font=(UI_FONT, FS_BODY),
                        bg=self._ui("surface"), fg=self._ui("text"),
                        selectbackground=self._ui("primary_soft"),
                        highlightthickness=1, highlightbackground=self._ui("border"),
                        activestyle="none")
        lb.pack(fill="both", expand=True, padx=16)

        def _refresh():
            lb.delete(0, "end")
            for g in self._group_names():
                lb.insert("end", g)

        def _sel():
            i = lb.curselection()
            return i[0] if i else None

        def _new():
            name = simpledialog.askstring("新建分组", "分组名称：", parent=win)
            if not name:
                return
            name = name.strip()
            if not name or name == "未分组" or name in self._group_names():
                messagebox.showwarning("新建分组", "名称无效或已存在（「未分组」为内置）。")
                return
            self._create_group(name)
            _refresh()

        def _rename():
            i = _sel()
            if i is None:
                messagebox.showinfo("重命名", "请先选择一个分组。")
                return
            old = lb.get(i)
            name = simpledialog.askstring("重命名分组", "新名称：", parent=win, initialvalue=old)
            if not name:
                return
            name = name.strip()
            if not name or name == "未分组" or name in self._group_names():
                messagebox.showwarning("重命名", "名称无效或已存在（「未分组」为内置）。")
                return
            gs = self.settings.setdefault("groups", [])
            if old in gs:
                gs[gs.index(old)] = name
            for t in self.tasks:
                if t.get("group") == old:
                    t["group"] = name
            self._save_config()
            _refresh()

        def _move(delta):
            i = _sel()
            if i is None:
                return
            gs = self.settings.get("groups", [])
            j = i + delta
            if 0 <= j < len(gs):
                gs[i], gs[j] = gs[j], gs[i]
                self._save_config()
                _refresh()
                lb.selection_set(j)

        def _del():
            i = _sel()
            if i is None:
                messagebox.showinfo("删除", "请先选择一个分组。")
                return
            g = lb.get(i)
            n = sum(1 for t in self.tasks if t.get("group") == g)
            if not messagebox.askyesno(
                    "删除分组",
                    f"删除分组「{g}」？\n其下 {n} 个任务将移回「未分组」。此操作不可撤销。"):
                return
            gs = self.settings.setdefault("groups", [])
            if g in gs:
                gs.remove(g)
            for t in self.tasks:
                if t.get("group") == g:
                    t["group"] = "未分组"
            self._save_config()
            _refresh()

        btn = tk.Frame(win, bg=self._ui("surface"))
        btn.pack(fill="x", padx=16, pady=(10, 14))
        self._ghost_button(btn, "新建", _new).pack(side="left", padx=3)
        self._ghost_button(btn, "重命名", _rename).pack(side="left", padx=3)
        self._ghost_button(btn, "↑", lambda: _move(-1)).pack(side="left", padx=3)
        self._ghost_button(btn, "↓", lambda: _move(1)).pack(side="left", padx=3)
        self._ghost_button(btn, "删除", _del).pack(side="left", padx=3)
        self._primary_button(btn, "关闭", win.destroy).pack(side="right", padx=3)

        def _on_close(_e=None):
            # 关闭后刷新主列表 / KPI，反映改名与删除的影响
            self._refresh_list()
        win.bind("<Destroy>", _on_close)

        _refresh()
        self._center_toplevel_on_parent(win)
        if focus:
            gs = self._group_names()
            if focus in gs:
                try:
                    lb.selection_set(gs.index(focus))
                except tk.TclError:
                    pass
        win.focus_set()

    def _update_sched_indicator(self):
        # 底色一并写入：状态胶囊、圆点与文字三者的底色必须同步，
        # 否则会留下与页头底色不一致的色块（V1.0.27 修订 3 的同类问题）。
        pill = getattr(self, "sched_pill", None)
        if self.suspended:
            if pill is not None:
                pill.config(bg=self._ui("muted_bg"))
            self.sched_dot.config(bg=self._ui("muted_bg"), fg=self._ui("muted"))
            self.sched_state_lbl.config(text="已暂停", bg=self._ui("muted_bg"),
                                        fg=self._ui("text_sub"))
        else:
            if pill is not None:
                pill.config(bg=self._ui("ok_bg"))
            self.sched_dot.config(bg=self._ui("ok_bg"), fg=self._ui("ok"))
            self.sched_state_lbl.config(text="运行中", bg=self._ui("ok_bg"),
                                        fg=self._ui("ok_text"))

    # ---------- V1.0.25：主题切换 ----------
    def _toggle_theme(self):
        """在 light / dark 之间切换并持久化到 settings。"""
        self._apply_theme("dark" if self.theme_mode == "light" else "light")
        self.settings["theme"] = self.theme_mode
        try:
            self._save_config()
        except Exception:
            pass

    def _apply_theme(self, mode: str | None = None):
        """重着色整个主窗口以匹配当前主题（默认沿用 self.theme_mode）。"""
        if mode is not None:
            self.theme_mode = mode
        dark = (self.theme_mode == "dark")

        # 根窗口 + 主区域容器
        self.root.configure(bg=self._ui("bg"))
        for w, role in getattr(self, "_theme_main_widgets", []):
            color = self._ui(role)
            try:
                w.configure(bg=color)
                if role == "border":
                    w.configure(highlightbackground=color)
            except tk.TclError:
                pass
        # V1.0.27 修订 3：highlightbackground 不随 bg 走，卡片/搜索框的浅色描边
        # 会在暗色下留一圈白边，这里按登记的控件统一回写为当前主题描边色。
        for w, _role in getattr(self, "_theme_main_widgets", []):
            try:
                if int(str(w.cget("highlightthickness"))) > 0:
                    w.configure(highlightbackground=self._ui("border"))
            except (tk.TclError, TypeError, ValueError):
                pass
        # 搜索框（按占位状态着色）
        ent = getattr(self, "search_entry", None)
        if ent is not None:
            try:
                ent.configure(bg=self._ui("surface"),
                              fg=self._ui("text_sub") if getattr(ent, "_ph_on", False) else self._ui("text"),
                              insertbackground=self._ui("text"))
            except tk.TclError:
                pass

        # 侧栏
        self.sidebar.configure(bg=self._sb("bg"))
        for w in getattr(self, "_theme_sidebar_widgets", ()):
            try:
                if w is self.theme_toggle_btn:
                    w.configure(bg=self._sb("bg"))
                elif w is self.sidebar_dot:
                    w.configure(bg=self._sb("bg"), fg=self._sb("ok"))
                elif w is self.sidebar_status_lbl:
                    w.configure(bg=self._sb("bg"), fg=self._sb("ok"))
                else:
                    w.configure(bg=self._sb("bg"))
            except tk.TclError:
                pass
        # M2：侧栏「下次执行」标题按主题重着色（不在通用循环里统一处理）
        if getattr(self, "_sidebar_upcoming_hdr", None) is not None:
            self._sidebar_upcoming_hdr.configure(bg=self._sb("bg"), fg=self._sb("fg_dim"))
        if getattr(self, "_sidebar_page_lbl", None) is not None:
            self._sidebar_page_lbl.configure(bg=self._sb("bg"), fg=self._sb("fg_dim"))
        # 修订 53：侧栏「运行时长」簇按主题重着色前景（通用循环只回写 bg）
        for _w, _role in getattr(self, "_rt_fg_widgets", []):
            try:
                if _role == "val":
                    _w.configure(bg=self._sb("bg"), fg=self._sb("fg"))
                elif _role == "hdr":
                    _w.configure(bg=self._sb("bg"), fg=self._sb("fg_dim"))
                else:  # name / at
                    _w.configure(bg=self._sb("bg"), fg=self._sb("fg_dim"))
            except tk.TclError:
                pass
        # 静态文字前景色：背景已统一重着色，此处补齐前景，避免暗色下深字深底不可读
        if getattr(self, "title_lbl", None) is not None:
            self.title_lbl.configure(fg=self._ui("text"))
        # 修订 56：版本徽标不进令牌循环（自定义暖灰配色），这里显式回写 bg + fg
        if getattr(self, "version_badge", None) is not None:
            _bg, _fg = VERSION_BADGE_COLORS["dark" if dark else "light"]
            self.version_badge.configure(bg=_bg, fg=_fg)
        # 副标题（修订 59 起仅一段筛选提示）按主题重着色
        if getattr(self, "subtitle_lbl", None) is not None:
            self.subtitle_lbl.configure(bg=self._ui("bg"))
            if getattr(self, "_sub_stats", None) is not None:
                self._sub_stats.configure(bg=self._ui("bg"), fg=self._ui("text_sub"))
        if getattr(self, "search_icon_c", None) is not None:
            self.search_icon_c.set_color(self._ui("text3"), bg=self._ui("surface"))
        if getattr(self, "count_lbl", None) is not None:
            self.count_lbl.configure(fg=self._ui("text_sub"))
        if getattr(self, "group_count_lbl", None) is not None:
            self.group_count_lbl.configure(fg=self._ui("text_sub"))
        if getattr(self, "status_lbl", None) is not None:
            self.status_lbl.configure(fg=self._ui("text3"))
        # 任务表表头文字（底色由上面的通用循环处理，前景色需显式回写）
        for _lbl in getattr(self, "_th_labels", []):
            _lbl.configure(bg=self._ui("subtle"), fg=self._ui("text_sub"))
        if getattr(self, "new_task_btn", None) is not None:
            self.new_task_btn.configure(bg=self._ui("primary"), fg=self._ui("primary_fg"),
                                        activebackground=self._ui("primary_dark"),
                                        activeforeground=self._ui("primary_fg"))
        for _b in getattr(self, "footer_btns", []):
            # 构建修订 18：底栏「导入 / 导出」是实心蓝主按钮，主题重着色时**不能**
            # 把它一并改回描边样式（否则切一次主题主次就没了 —— 属"界面与实际静默不一致"）。
            if _b is getattr(self, "io_btn", None):
                _b.configure(bg=self._ui("primary"), fg=self._ui("primary_fg"),  # type: ignore[union-attr]
                             activebackground=self._ui("primary_dark"),
                             activeforeground=self._ui("primary_fg"))
                continue
            _b.configure(bg=self._ui("surface"), fg=self._ui("text"),  # type: ignore[union-attr]
                         activebackground=self._ui("row_hover"),
                         activeforeground=self._ui("text"),
                         highlightbackground=self._ui("border"))
        if getattr(self, "theme_toggle_icon", None) is not None:
            self.theme_toggle_icon.set_color(self._sb("fg_dim"), bg=self._sb("bg"))
            self.theme_toggle_icon._name = "sun" if dark else "moon"
            self.theme_toggle_icon._draw()
        if getattr(self, "theme_toggle_lbl", None) is not None:
            self.theme_toggle_lbl.configure(bg=self._sb("bg"), fg=self._sb("fg_dim"),
                                            text="浅色主题" if dark else "暗色主题")
        self._highlight_sidebar(self._current_view)
        self._update_sidebar_clock()
        # V1.0.27 修订 26（M2）：侧栏底部「下次执行」迷你列表按新主题重绘动态行
        self._update_sidebar_upcoming()
        # V1.0.27 方案A：新组件随主题重着色
        if getattr(self, "big_clock", None) is not None:
            self.big_clock.set_palette(self._ui_palette())
        if getattr(self, "mini_cal", None) is not None:
            self.mini_cal.set_palette(self._ui_palette())
            self.mini_cal.set_tasks(
                self.tasks,
                self._compute_due_days(self.mini_cal._year, self.mini_cal._month))
            self.mini_cal.set_selected(getattr(self, "calendar_selected", None))
        if getattr(self, "_kpi", None):
            for info in self._kpi.values():
                info["val"].config(bg=self._ui("surface"))
                info["title"].config(bg=self._ui("surface"), fg=self._ui("text_sub"))
            self._update_kpi()          # 数值颜色随主题重算（0 用主文字色，非 0 用语义色）
        if getattr(self, "_cal_legend", None):
            dot, lg1, lg2 = self._cal_legend
            dot.config(bg=self._ui("surface"))
            dot.delete("all")
            dot.create_oval(0, 0, 5, 5, fill=self._ui("cal_dot"), outline="")
            lg1.config(bg=self._ui("surface"), fg=self._ui("text_sub"))
            lg2.config(bg=self._ui("surface"), fg=self._ui("text3"),
                       text=f"今天 {datetime.now().day} 日")
        self._update_cal_reset_btn()
        # 主区域动态控件
        self._update_filter_pills()
        self._update_group_mode_pills()   # P0：分组分段随主题重着色
        # 工具栏「管理分组」描边按钮随主题重着色（与底栏 ghost 按钮同款）
        if getattr(self, "group_mgr_btn", None) is not None:
            self.group_mgr_btn.configure(bg=self._ui("surface"), fg=self._ui("text"),
                                         activebackground=self._ui("row_hover"),
                                         activeforeground=self._ui("text"),
                                         highlightbackground=self._ui("border"))
        self._update_sched_indicator()
        self._refresh_list()
        # 构建修订 19：圆角卡按当前主题重绘（fill / border / outer）
        for _card in getattr(self, "_theme_cards", ()):
            try:
                _card.apply_palette(self._ui)
            except Exception:
                pass

    # ---------- 列表表头 ----------

    def _on_mousewheel(self, event):
        self.list_canvas.yview_scroll(int(-event.delta / 120), "units")

    # ---------- 底部 Footer ----------

    def _build_context_menu(self):
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="启用", command=self._ctx_enable)
        m.add_command(label="禁用", command=self._ctx_disable)
        m.add_separator()
        m.add_command(label="重命名", command=self._ctx_rename)
        m.add_command(label="编辑", command=self._edit_task)
        m.add_command(label="删除", command=self._delete_task)
        m.add_command(label="复制", command=self._ctx_duplicate)
        m.add_command(label="运行历史…", command=self._ctx_history)
        m.add_separator()
        m.add_command(label="立即执行", command=self._run_now)
        m.add_command(label="跳过下一次", command=self._ctx_skip_once)
        m.add_command(label="立即执行并跳过", command=self._ctx_run_advance)
        self.context_menu = m

        # V1.0.19：多选（Ctrl/Shift 点击）时的批量操作菜单
        b = tk.Menu(self.root, tearoff=0)
        b.add_command(label="批量启用", command=self._batch_enable)
        b.add_command(label="批量禁用", command=self._batch_disable)
        b.add_separator()
        b.add_command(label="批量删除…", command=self._batch_delete)
        self.batch_menu = b

    # ---------- 任务配置校验（P1-2） ----------
    # 解决「脏数据导致任务永不触发却无提示」：加载/导入/每次刷新都校验，
    # 无效任务在列表行内以红标 + tooltip 显式暴露，并在启动时弹窗汇总。

    def _validate_all(self) -> int:
        """重新校验全部任务，填充 self._task_errors（id -> [错误]），返回无效任务数。"""
        self._task_errors = {}
        for t in self.tasks:
            errs = validate_task(t)
            if errs:
                self._task_errors[t.get("id")] = errs
        return len(self._task_errors)

    def _surface_validation(self, popup: bool = True):
        """把校验结果反映到状态栏；非 pytest 环境下安排一次汇总弹窗（不阻塞）。

        同时负责 P2-7 的 SMTP 密码解密失败提示：若本应可解密却失败，则在状态栏
        与（非 pytest 的）弹窗中告知用户邮件通知已失效。
        """
        task_errs = bool(self._task_errors)
        email_bad = self._email_password_invalid
        if not task_errs and not email_bad:
            return
        parts = []
        if task_errs:
            parts.append(f"{len(self._task_errors)} 个任务配置有误，将不会触发（行内红标悬停查看）")
        if email_bad:
            parts.append("SMTP 密码解密失败，邮件通知已失效（请重新设置）")
        sv = getattr(self, "status_var", None)
        if sv is not None:
            sv.set("   |   ".join(parts))
        if popup and not os.environ.get("PYTEST_CURRENT_TEST"):
            # 通过 after 安排到主循环启动后弹出，避免 __init__ 阶段阻塞；
            # 无头测试（pytest）不进入主循环，且本分支已被 PYTEST_CURRENT_TEST 守卫。
            self.root.after(200, self._show_validation_popup)

    def _show_validation_popup(self):
        if not self._task_errors and not self._email_password_invalid:
            return
        lines = []
        if self._task_errors:
            lines.append(f"检测到 {len(self._task_errors)} 个任务存在配置错误，可能不会触发：")
            for t in self.tasks:
                errs = self._task_errors.get(t.get("id"))
                if not errs:
                    continue
                lines.append(f"• {t.get('name', '(未命名)')}：")
                for e in errs:
                    lines.append(f"    - {e}")
        if self._email_password_invalid:
            if lines:
                lines.append("")
            lines.append("SMTP 密码解密失败：配置文件中的密码无法在本机还原"
                         "（可能因跨机导入或系统主密钥变更）。")
            lines.append("    邮件通知当前已失效，请到『设置』重新填写 SMTP 密码。")
        messagebox.showwarning("配置校验", "\n".join(lines))

    def _validate_task_paths(self) -> None:
        """P0-3 启动校验：对『已启用』且需要程序/进程路径的动作（启动/停止/终止进程），
        校验 path 是否可达（磁盘存在 或 在 PATH 中解析到命令）。

        不可达的任务会被**追加**进 self._task_errors，从而在状态栏与启动弹窗中显式暴露——
        否则调度器（executor.run）会以 `not (os.path.exists(path) or shutil.which(path))`
        直接静默跳过，用户只看到任务「没反应」却无任何提示。

        仅依赖文件系统，故只在启动时（_load_config）调用，**不进入** _validate_all /
        _refresh_list（保持纯配置校验契约，便于无头测试与行内红标的确定性行为）。

        与 scheduler_core.validate_task 互补：后者只校验『path 是否为空』（配置层），
        本方法校验『path 是否真的能找到』（环境层），二者职责分离，互不污染。
        """
        actions_need_path = ("启动", "停止", "终止进程")
        for t in self.tasks:
            if not t.get("enabled", False):
                continue
            action = t.get("action", "启动")
            if action not in actions_need_path:
                continue
            path = (t.get("path") or "").strip()
            if not path:
                continue  # 空 path 已由 validate_task 在配置层报错，这里不重复
            if os.path.exists(path) or shutil.which(path):
                continue
            tid = t.get("id")
            self._task_errors.setdefault(tid, [])
            self._task_errors[tid].append(
                f"该任务「{action}」的程序/进程路径不可达（既不在磁盘也不在 PATH 中）：{path}"
                f"，启动后调度器会静默跳过，不会触发"
            )

    def _set_tooltip(self, widget, text: str):
        """给任意 widget 绑定轻量 tooltip（委托模块级实现，与各弹窗共用）。

        修订 52：实现上提到模块级 `attach_tooltip`，避免主窗口与弹窗各存一份
        导致的能力错配（曾因弹窗无此方法而构建中断）。
        """
        return attach_tooltip(self, widget, text)

    # ---------- 列表刷新与行构建 ----------

    def _refresh_list(self):
        now = datetime.now()
        self._validate_all()  # P1-2：刷新前同步校验，保证行内红标与数据一致
        for child in self.list_inner.winfo_children():
            child.destroy()
        self._row_frames = {}
        # P0-4：分组标题每次刷新都会重建，回收 _theme_main_widgets 中已销毁的引用，
        # 避免长时间运行 + 频繁刷新导致该列表无界增长。
        try:
            self._theme_main_widgets = [
                (w, r) for (w, r) in self._theme_main_widgets if w.winfo_exists()]
        except Exception:
            pass

        tasks = self._get_filtered_tasks()
        if not tasks:
            if not self.tasks:
                # M6：空表引导 CTA —— 真正无任何任务时，给出「＋ 新建第一个任务」主按钮
                cta = tk.Frame(self.list_inner, bg=self._ui("surface"))
                cta.pack(expand=True, fill="both")
                tk.Label(cta, text="还没有任何定时任务", bg=self._ui("surface"),
                         fg=self._ui("text_sub"), font=(UI_FONT, FS_BODY, "bold")).pack(pady=(64, 8))
                tk.Label(cta, text="创建你的第一个任务，让重复工作自动跑起来", bg=self._ui("surface"),
                         fg=self._ui("text3"), font=(UI_FONT, FS_BODY)).pack(pady=(0, 16))
                cta_btn = RoundedButton(cta, "＋ 新建第一个任务", variant="primary",
                                        height=38, font_size=FS_BODY,
                                        command=self._add_task)
                cta_btn.pack()
            else:
                tk.Label(self.list_inner, text="没有匹配的任务", bg=self._ui("surface"),
                         fg=self._ui("text3"), font=(UI_FONT, FS_BODY)).pack(pady=40)
        else:
            if self.group_mode == "grouped":
                self._render_grouped(tasks, now)
            else:
                for task in tasks:
                    self._make_task_row(task, now)

        # Footer 统计：V1.0.54 修订 59 去掉「共N个任务」——副标题已显示
        # 「当前筛选 · 共N条」，KPI 有总数，此处再写一遍是第三份重复。
        # 控件保留（left 框还承载月历筛选提示），文本置空即可。
        self.count_lbl.config(text="")
        # V1.0.27 方案A：刷新 KPI 与月历打点（构建修订 7 追加页头副标题汇总）
        self._update_kpi()
        self._update_header_subtitle()
        self._update_sidebar_status()   # 左下角互补信息（进程在线 + 下次执行）随列表刷新
        self._update_sidebar_upcoming()  # M2：侧栏「下次执行」迷你列表随任务变化刷新
        if self.mini_cal is not None:
            self.mini_cal.set_tasks(
                self.tasks,
                self._compute_due_days(self.mini_cal._year, self.mini_cal._month))
            self.mini_cal.set_selected(getattr(self, "calendar_selected", None))
        # V1.0.21：刷新侧栏徽章
        self._refresh_sidebar_badge()
        # 构建修订 28：任务集变化会改变行内固定列宽度，须在布局完成后重新对齐表头
        self.root.after_idle(self._sync_table_header)

    def _get_filtered_tasks(self) -> list[dict]:
        q = self._search_text()
        res = []
        for t in self.tasks:
            enabled = t.get("enabled", True)
            if self.filter_mode == "enabled" and not enabled:
                continue
            if self.filter_mode == "disabled" and enabled:
                continue
            if q and q not in f"{t.get('name','')} {t.get('path','')}".lower():
                continue
            res.append(t)
        # V1.0.27 方案A：月历选中日筛选（仅保留该日有任务的行）
        sel = getattr(self, "calendar_selected", None)
        if sel is not None:
            kept = []
            for t in res:
                nxt = compute_next_scheduled(
                    t, datetime(sel.year, sel.month, sel.day, 0, 0))
                if nxt and nxt.date() == sel:
                    kept.append(t)
            res = kept
        return res

    def _make_task_row(self, task: dict, now: datetime):
        """任务表行（构建修订 7）：任务 / 计划 / 状态 / 操作 四列。

        与旧「卡片行」的差异：去掉每行的 1px 描边（改用行间分隔线，列表整体成为
        一张表）、左侧加动作图标方块、计划列显示周期摘要、下次执行作为次要行常驻。
        """
        tid = task.get("id")
        enabled = task.get("enabled", True)
        selected = (tid == self.selected_id)
        base_bg = self._ui("row_selected") if selected else self._ui("surface")

        row = tk.Frame(self.list_inner, bg=base_bg)
        row.pack(fill="x")
        row.columnconfigure(0, weight=1, minsize=280)   # 任务
        row.columnconfigure(1, weight=0, minsize=168)   # 计划
        row.columnconfigure(2, weight=0, minsize=84)    # 状态
        row.columnconfigure(3, weight=0, minsize=108)   # 操作

        info = {"frame": row, "bg": base_bg}
        self._row_frames[tid] = info

        # --- 第 1 列：动作图标方块 + 任务名 + 描述 ---
        name_col = tk.Frame(row, bg=base_bg)
        name_col.grid(row=0, column=0, sticky="ew", padx=(16, 8), pady=10)
        tile = tk.Frame(name_col, bg=self._ui("primary_soft"), width=26, height=26)
        tile.pack(side="left", padx=(0, 10))
        tile.pack_propagate(False)      # 同时设了 width/height，安全
        tile._keep_bg = True            # 悬停/选中时不被 _recolor_row 抹掉淡蓝底
        _tile_icon = IconCanvas(tile, ACTION_ICON.get(task.get("action", "启动"), "play"),
                                size=14, color=self._ui("primary"))
        _tile_icon.place(relx=0.5, rely=0.5, anchor="center")
        _tile_icon._keep_bg = True
        txt = tk.Frame(name_col, bg=base_bg)
        txt.pack(side="left", fill="x", expand=True)
        name_fg = self._ui("text") if enabled else self._ui("text_sub")
        tk.Label(txt, text=task.get("name", "(未命名)"), bg=base_bg, fg=name_fg,
                 font=(UI_FONT, FS_BODY, "bold"), anchor="w").pack(anchor="w", fill="x")
        sub_text = self._ellipsis(self._format_subtitle(task), 80)
        tk.Label(txt, text=sub_text, bg=base_bg, fg=self._ui("text3"),
                 font=(UI_FONT, FS_HINT), anchor="w").pack(anchor="w", fill="x", pady=(2, 0))

        # --- 第 2 列：计划（星期胶囊 / 周期文案）+ 下次执行 ---
        # 构建修订 7：星期胶囊由「任务列」移到这里——它与「周一至五」文案重复表达同一
        # 信息，合并后任务行从 96px 回落到 ~70px，且不再有两种写法并存。
        plan_col = tk.Frame(row, bg=base_bg)
        plan_col.grid(row=0, column=1, sticky="w", padx=(0, 8), pady=10)
        plan_top = tk.Frame(plan_col, bg=base_bg)
        plan_top.pack(anchor="w")
        _plan_fg = self._ui("text") if enabled else self._ui("muted")
        if task.get("repeat") == "weekly":
            days = [int(d) for d in task.get("days", []) if isinstance(d, int) and 0 <= d <= 6]
            chips = WeekdayChips(plan_top, active_days=days, palette=self._ui_palette(),
                                 compact=True)
            chips.pack(side="left")
            for _i, _c in chips._chips:
                _c._badge = True  # 避免行悬停/选中重绘覆盖芯片配色
            tk.Label(plan_top, text=(task.get("time") or "").strip(), bg=base_bg,
                     fg=_plan_fg, font=(UI_FONT, FS_BODY)).pack(side="left", padx=(8, 0))
        else:
            tk.Label(plan_top, text=self._format_plan_cell(task), bg=base_bg,
                     fg=_plan_fg, font=(UI_FONT, FS_BODY), anchor="w").pack(side="left")
        nrow = tk.Frame(plan_col, bg=base_bg)
        nrow.pack(anchor="w", pady=(2, 0))
        _nm = tk.Label(nrow, text="", bg=base_bg, fg=self._ui("text3"), font=(UI_FONT, FS_HINT))
        _nm.pack(side="left")
        _sep = tk.Label(nrow, text="", bg=base_bg, fg=self._ui("text3"), font=(UI_FONT, FS_HINT))
        _sep.pack(side="left")
        _ns = tk.Label(nrow, text="", bg=base_bg, fg=self._ui("text3"), font=(UI_FONT, FS_HINT))
        _ns.pack(side="left")
        # 保留引用，供 _tick_next_column 实时刷新（V1.0.14 兼容）
        info["next_main"] = _nm
        info["next_sub"] = _ns
        info["next_sep"] = _sep
        self._set_next_labels(info, compute_next_scheduled(task, now) if enabled else None, now)

        # --- 第 3 列：状态 ---
        st_col = tk.Frame(row, bg=base_bg)
        st_col.grid(row=0, column=2, sticky="w", padx=(0, 8), pady=10)
        st = tk.Frame(st_col, bg=base_bg)
        st.pack(anchor="w")
        tk.Label(st, text="●", font=(UI_FONT, FS_HINT), bg=base_bg,
                 fg=self._ui("ok") if enabled else self._ui("border_strong")).pack(side="left", padx=(0, 5))
        tk.Label(st, text="已启用" if enabled else "已禁用", bg=base_bg,
                 fg=self._ui("ok_text") if enabled else self._ui("text3"),
                 font=(UI_FONT, FS_BODY)).pack(side="left")
        # P1-2：脏数据校验失败的行，加红色「配置错误」徽章 + tooltip 暴露问题
        errs = self._task_errors.get(tid)
        if errs:
            wb = tk.Label(st_col, text="配置错误", bg=self._ui("danger_bg"), fg=self._ui("danger"),
                          font=(UI_FONT, FS_HINT), padx=6, pady=1)
            wb._badge = True
            wb.pack(anchor="w", pady=(3, 0))
            self._set_tooltip(wb, "任务配置有误，将不会触发：\n"
                                 + "\n".join("• " + e for e in errs))

        # --- 第 4 列：操作 ---
        op_col = tk.Frame(row, bg=base_bg)
        op_col.grid(row=0, column=3, sticky="e", padx=(0, 14), pady=10)
        opc = tk.Frame(op_col, bg=base_bg)
        opc.pack(side="right")
        self._icon_button(opc, "play", lambda t=tid: self._row_run(t)).pack(side="left", padx=2)
        self._icon_button(opc, "pencil", lambda t=tid: self._row_edit(t)).pack(side="left", padx=2)
        self._icon_button(opc, "dots", lambda e, t=tid: self._row_more(e, t),
                          event_cb=True).pack(side="left", padx=2)

        # 行分隔线：作为 list_inner 的兄弟节点，避免被 _recolor_row 抹成行底色
        sep = tk.Frame(self.list_inner, bg=self._ui("border"), height=1)
        sep.pack(fill="x")
        info["sep"] = sep

        # 行交互（点击选中/多选/双击编辑/右键/悬停）
        def _bind_tree(w):
            w.bind("<Button-1>", lambda e, t=tid: self._select_row(t, e.state))
            w.bind("<Double-1>", lambda e, t=tid: self._row_edit(t))
            w.bind("<Button-3>", lambda e, t=tid: self._row_context(e, t))
            w.bind("<Enter>", lambda e, t=tid: self._row_hover(t, True))
            w.bind("<Leave>", lambda e, t=tid: self._row_hover(t, False))
            for c in w.winfo_children():
                if not isinstance(c, IconCanvas):
                    _bind_tree(c)

        _bind_tree(row)

    def _set_next_labels(self, info, nxt, now):
        """统一刷新某行的「下次执行」标签。

        V1.0.54 修订 59：原先显示「12-16 16:00 · 5小时后」两段，其中日期时刻
        与同列上方的「每1天16:00」计划文案重复。现在只保留相对时间一段
        （如「5小时后」），日期主标签与分隔符置空——控件引用保留，避免
        _tick_next_column 等调用点 KeyError。
        """
        try:
            main = info.get("next_main")
            if main is not None:
                main.config(text="")
            info["next_sub"].config(text=self._fmt_relative(nxt, now))
            sep = info.get("next_sep")
            if sep is not None:
                sep.config(text="")
        except (tk.TclError, KeyError):
            pass

    # ---------- 行交互辅助 ----------

    def _recolor_row(self, tid, bg):
        info = self._row_frames.get(tid)
        if not info:
            return
        info["bg"] = bg

        def paint(w):
            try:
                if getattr(w, "_keep_bg", False):
                    pass                      # 图标方块保留自己的淡底色
                elif isinstance(w, tk.Checkbutton):
                    w.config(bg=bg, activebackground=bg)
                elif isinstance(w, (tk.Frame, tk.Canvas)):
                    w.config(bg=bg)
                elif isinstance(w, tk.Label) and not getattr(w, "_badge", False):
                    w.config(bg=bg)
            except tk.TclError:
                pass
            for c in w.winfo_children():
                paint(c)

        paint(info["frame"])

    def _row_hover(self, tid, entering):
        if tid in self.selected_ids:
            return
        self._recolor_row(tid, self._ui("row_hover") if entering else self._ui("surface"))

    def _select_row(self, tid, state=0):
        """选择/多选一行：普通点击单选；Ctrl 点击切换选中；Shift 点击范围选中（V1.0.19）。"""
        ctrl = bool(state & 0x0004)
        shift = bool(state & 0x0001)
        if ctrl:
            if tid in self.selected_ids:
                self.selected_ids.discard(tid)
            else:
                self.selected_ids.add(tid)
            if self.selected_id not in self.selected_ids:
                self.selected_id = next(iter(self.selected_ids), None)
        elif shift and self.selected_id is not None:
            order = [t.get("id") for t in self._get_filtered_tasks()]
            try:
                a, b = order.index(self.selected_id), order.index(tid)
            except ValueError:
                a = b = 0
            lo, hi = min(a, b), max(a, b)
            self.selected_ids = set(order[lo:hi + 1])
            self.selected_id = tid
        else:
            self.selected_ids = {tid}
            self.selected_id = tid
        self._repaint_selection()

    def _repaint_selection(self):
        """按当前选中集合重绘所有行底色。"""
        for tid, info in list(self._row_frames.items()):
            bg = self._ui("row_selected") if tid in self.selected_ids else self._ui("surface")
            self._recolor_row(tid, bg)

    def _row_context(self, event, tid):
        if tid not in self.selected_ids:
            self._select_row(tid)
        self._post_context_menu(event)

    def _row_more(self, event, tid):
        self._row_context(event, tid)

    def _post_context_menu(self, event):
        """按选中数量弹出单任务菜单或批量菜单。"""
        if len(self.selected_ids) > 1:
            self.batch_menu.post(event.x_root, event.y_root)
        else:
            self.context_menu.post(event.x_root, event.y_root)

    def _row_run(self, tid):
        self._select_row(tid)
        self._run_now()

    def _row_edit(self, tid):
        self._select_row(tid)
        self._edit_task()

    def _toggle_enabled_by_id(self, tid):
        for i, t in enumerate(self.tasks):
            if t.get("id") == tid:
                self._toggle_enabled(i)
                break

    @staticmethod
    def _ellipsis(text: str, n: int) -> str:
        text = text or ""
        return text if len(text) <= n else text[:n - 1] + "…"

    @staticmethod
    def _fmt_relative(nxt: datetime | None, now: datetime) -> str:
        """相对时间子标题（如 2天后 / 3小时后 / 即将执行）。"""
        if nxt is None:
            return ""
        secs = int((nxt - now).total_seconds())
        if secs < 0:
            return ""
        days, rem = divmod(secs, 86400)
        hours, rem = divmod(rem, 3600)
        mins = rem // 60
        if days >= 1:
            return f"{days}天后"
        if hours >= 1:
            return f"{hours}小时后"
        if mins >= 1:
            return f"{mins}分钟后"
        return "即将执行"

    def _format_repeat(self, task: dict) -> str:
        """把周期配置格式化为列表中的摘要文本。"""
        repeat = task.get("repeat", "once")
        if repeat == "weekly":
            days = task.get("days", [])
            text = ",".join([WEEKDAYS[d] for d in days if 0 <= d <= 6]) or "无"
        elif repeat == "interval":
            n = int(task.get("every_n", 1))
            unit = (task.get("every_unit") or "days").lower()
            unit_label = INTERVAL_UNIT_LABELS.get(unit, "天")
            suffix = "（排除周末）" if unit == "days" and task.get("exclude_weekends") else ""
            text = f"每{n}{unit_label}{suffix}"
        elif repeat == "once":
            text = f"仅 {task.get('once_date', '')}"
        else:
            text = ""
        ex_s = task.get("exclude_start", "")
        ex_e = task.get("exclude_end", "")
        if ex_s and ex_e:
            text += f"（排除 {ex_s}-{ex_e}）"
        return text

    @staticmethod
    def _fmt_next(nxt: datetime | None, now: datetime) -> str:
        """把计算得到的时间格式化为列表显示文本。"""
        if nxt is None:
            return "-"
        if nxt.year == now.year:
            return nxt.strftime("%m-%d %H:%M")
        return nxt.strftime("%Y-%m-%d %H:%M")

    def _get_selected_index(self) -> int:
        """按当前选中任务 id 返回其在 self.tasks 中的下标（V1.0.14 卡片列表）。"""
        if self.selected_id is None:
            return -1
        for i, t in enumerate(self.tasks):
            if t.get("id") == self.selected_id:
                return i
        return -1

    def _add_task(self):
        dialog = TaskEditDialog(self.root, palette=self._ui_palette(),
                                groups=self._group_names(), on_create_group=self._create_group)
        self.root.wait_window(dialog)
        if dialog.result:
            new_task = self._guard_past_time_on_create(dialog.result)
            self.tasks.append(new_task)
            self._refresh_list()
            self._save_config()
            # 构建修订 12：记录任务新建
            try:
                self.logger.info("Task", f"新建任务「{new_task.get('name', '')}」(id={new_task.get('id')})")
            except Exception:
                pass

    def _guard_past_time_on_create(self, task: dict) -> dict:
        """新建任务时若「今天的目标时刻已经过去」，先拦一次让用户决定。

        V1.0.27 构建修订 9。执行器对「今天命中 + 已到点 + 当天无触发记录」的任务会立即
        执行一次；新建任务天然没有触发记录，所以把时间设成今天已过的时刻（或直接用默认
        08:00 不改）保存后就会被立刻跑掉——而列表的「下次执行」却因
        `compute_next_scheduled` 的「当天已过则从明天起算」显示为 `-`，两者自相矛盾。

        只在**新建**时介入：此刻「错过」在定义上不可能发生。编辑已有任务不弹窗，
        以免打扰「今天已按计划跑过」的正常情形。
        """
        try:
            now = datetime.now()
            due, target = is_due_now({**task, "enabled": True, "skip_dates": []}, now)
        except Exception:
            return task
        if not due or target is None or target > now:
            return task
        if not messagebox.askyesno(
                "执行时刻已过",
                f"任务的执行时刻 {target.strftime('%m-%d %H:%M')} 已经过去。\n\n"
                "保存后它会立即执行一次。是否改为从下一次开始？\n\n"
                "· 是：仅一次任务顺延到明天；按星期 / 每 N 天的任务今天跳过\n"
                "· 否：保存，并立即执行一次"):
            return task
        if task.get("repeat", "once") == "once":
            task["once_date"] = (target.date() + timedelta(days=1)).isoformat()
        else:
            skips = [d for d in (task.get("skip_dates") or []) if isinstance(d, str)]
            today = now.date().isoformat()
            if today not in skips:
                skips.append(today)
            task["skip_dates"] = skips
        self.status_var.set(f"已顺延「{task.get('name', '')}」到下一次执行")
        return task

    def _edit_task(self):
        idx = self._get_selected_index()
        if idx < 0:
            messagebox.showinfo("提示", "请先选择一个任务。")
            return
        dialog = TaskEditDialog(self.root, self.tasks[idx], palette=self._ui_palette(),
                                on_delete=lambda t: self._delete_task_obj(t),
                                groups=self._group_names(), on_create_group=self._create_group)
        self.root.wait_window(dialog)
        if dialog.result:
            self.tasks[idx] = dialog.result
            self._refresh_list()
            self._save_config()
            # 构建修订 12：记录任务编辑
            try:
                self.logger.info("Task", f"编辑任务「{dialog.result.get('name', '')}」(id={dialog.result.get('id')})")
            except Exception:
                pass

    def _delete_task(self):
        idx = self._get_selected_index()
        if idx < 0:
            messagebox.showinfo("提示", "请先选择一个任务。")
            return
        task = self.tasks[idx]
        if messagebox.askyesno("确认删除", f"确定要删除任务 [{task.get('name')}] 吗？"):
            del self.tasks[idx]
            self._refresh_list()
            self._save_config()
            # 构建修订 12：记录任务删除
            try:
                self.logger.info("Task", f"删除任务「{task.get('name', '')}」(id={task.get('id')})")
            except Exception:
                pass

    def _delete_task_obj(self, task):
        """供编辑对话框内的『删除』按钮调用：按对象/ID 定位并删除。"""
        name = task.get("name", "")
        if not messagebox.askyesno("确认删除", f"确定要删除任务 [{name}] 吗？"):
            return
        for i, t in enumerate(self.tasks):
            if t is task or t.get("id") == task.get("id"):
                del self.tasks[i]
                break
        self._refresh_list()
        self._save_config()
        # 构建修订 12：记录任务删除（来自编辑弹窗内删除）
        try:
            self.logger.info("Task", f"删除任务「{name}」(id={task.get('id')})")
        except Exception:
            pass

    # ---------- 右键菜单 / 上下文操作 ----------

    def _toggle_enabled(self, idx: int):
        if idx < 0 or idx >= len(self.tasks):
            return
        task = self.tasks[idx]
        task["enabled"] = not task.get("enabled", True)
        self._save_config()
        self._refresh_list()
        # 构建修订 12：记录启用/禁用切换
        try:
            self.logger.info("Task", f"任务「{task.get('name', '')}」已{'启用' if task.get('enabled') else '禁用'}")
        except Exception:
            pass

    def _ctx_enable(self):
        idx = self._get_selected_index()
        if idx < 0:
            return
        self.tasks[idx]["enabled"] = True
        self._save_config()
        self._refresh_list()
        # 构建修订 12：记录右键启用
        try:
            self.logger.info("Task", f"任务「{self.tasks[idx].get('name', '')}」已启用（右键）")
        except Exception:
            pass

    def _ctx_disable(self):
        idx = self._get_selected_index()
        if idx < 0:
            return
        self.tasks[idx]["enabled"] = False
        self._save_config()
        self._refresh_list()
        # 构建修订 12：记录右键禁用
        try:
            self.logger.info("Task", f"任务「{self.tasks[idx].get('name', '')}」已禁用（右键）")
        except Exception:
            pass

    def _ctx_rename(self):
        """快速重命名：仅修改任务名称，不打开完整编辑窗口。"""
        idx = self._get_selected_index()
        if idx < 0:
            return
        task = self.tasks[idx]
        new_name = simpledialog.askstring(
            "重命名任务", "请输入新的任务名称：", initialvalue=task.get("name", ""))
        if new_name is None:
            return
        new_name = new_name.strip()
        if not new_name:
            messagebox.showwarning("输入错误", "任务名称不能为空。")
            return
        task["name"] = new_name
        self._save_config()
        self._refresh_list()
        self.status_var.set(f"已重命名: {new_name}")
        # 构建修订 12：记录重命名
        try:
            self.logger.info("Task", f"重命名任务为「{new_name}」(id={task.get('id')})")
        except Exception:
            pass

    def _ctx_duplicate(self):
        """复制选中任务为新任务（生成新 id）。"""
        idx = self._get_selected_index()
        if idx < 0:
            return
        src = self.tasks[idx]
        clone = dict(src)
        clone["id"] = int(time.time() * 1000)
        clone["name"] = f"{src.get('name', '任务')} - 副本"
        # 清掉一次性执行/跳过标记，避免副本沿用
        clone["skip_dates"] = []
        # 兼容旧版字段
        clone.pop("skip_next_date", None)
        self.tasks.append(clone)
        self._save_config()
        self._refresh_list()
        self.status_var.set(f"已复制: {clone['name']}")
        # 构建修订 12：记录复制
        try:
            self.logger.info("Task", f"复制任务「{src.get('name', '')}」-> 「{clone['name']}」(id={clone.get('id')})")
        except Exception:
            pass

    def _ctx_history(self):
        """打开选中任务的运行历史对话框。"""
        idx = self._get_selected_index()
        if idx < 0:
            return
        self._show_history_dialog(self.tasks[idx])

    def _show_history_dialog(self, task: dict):
        records = self._history_for(task.get("id"))
        HistoryDialog(self.root, task, records,
                      on_clear=lambda: self._clear_history(task.get("id")),
                      palette=self._ui_palette())

    # ---------- 运行历史（V1.0.19） ----------

    def _on_history(self, task: dict, result: str, detail: str = "", source: str = "schedule"):
        """调度线程回调：记录一次运行历史，并安排一次（合并的）任务列表刷新。

        构建修订 37（真实缺陷）：此前只写历史、不刷新列表，行内「成功 N · 失败 M」
        会一直停留在上次重建时的旧值（实测：KPI「近 7 日失败」=2、行内=1、实际已 3 次
        失败）。KPI 卡本就由每秒定时器刷新，所以出现两处计数互相打架。
        """
        self._append_history(task.get("id"), result, detail, source)
        # 回调来自调度线程 / 完成监听线程，必须切回主线程再动 UI
        try:
            self.root.after(0, self._schedule_list_refresh)
        except Exception:
            pass

    def _schedule_list_refresh(self, delay_ms: int = 300):
        """合并式刷新任务列表（须在主线程调用）。

        一轮里可能连续写多条历史（多任务同时到点），用挂起标记把它们合并成一次重建，
        避免 _refresh_list 的重建风暴。
        """
        if getattr(self, "_list_refresh_pending", False):
            return
        self._list_refresh_pending = True

        def _run():
            self._list_refresh_pending = False
            try:
                self._refresh_list()
            except Exception:
                pass

        try:
            self.root.after(delay_ms, _run)
        except Exception:
            self._list_refresh_pending = False

    def _append_history(self, tid, result: str, detail: str = "", source: str = "schedule",
                        ts: str | None = None):
        """追加一条运行历史；按任务保留最近 HISTORY_PER_TASK 条、全局 HISTORY_MAX 条。

        P0-3：仅标记脏位，由定时器/退出时统一刷盘，避免每分钟任务反复全量写盘。
        ts：可选，覆盖记录时间戳（R1/R5 中用于按『真实漏跑日期』写账本，
            否则用当前时间）。
        """
        _ts = ts if ts else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        rec = {"tid": tid, "ts": _ts, "result": result, "detail": detail, "source": source}
        with self._log_lock:
            self._history.append(rec)
            recs = [r for r in self._history if r.get("tid") == tid]
            if len(recs) > HISTORY_PER_TASK:
                for r in recs[:len(recs) - HISTORY_PER_TASK]:
                    try:
                        self._history.remove(r)
                    except ValueError:
                        pass
            if len(self._history) > HISTORY_MAX:
                self._history = self._history[-HISTORY_MAX:]
            self._history_dirty = True

    def _has_run_on(self, tid, date) -> bool:
        """对账辅助（R1）：判断 tid 在给定日历日是否已有执行账本记录（成功/失败/跳过）。

        用于回溯扫描时识别『真漏跑』——已处理的日子不再弹窗、不再重复跑。
        date 为 datetime.date；历史记录 ts 为 'YYYY-MM-DD HH:MM:SS'，比较前 10 位。
        """
        dk = date.isoformat() if hasattr(date, "isoformat") else str(date)[:10]
        for r in getattr(self, "_history", []):
            if r.get("tid") == tid and (r.get("ts") or "")[:10] == dk:
                return True
        return False

    def _save_history(self):
        """把运行历史落盘（P0-3：backup_count=0，不滚动备份，降低高频写盘开销）。

        修订 69（V1.0.63）：持 _log_lock 做浅拷贝后再交给原子写。原实现直接把
        self._history 引用交给 json.dump，而 _append_history 持同一锁追加/整体
        替换列表；完成监听写盘与 15s flush 并发时会"迭代中列表变更"吞记录。
        """
        self._history_dirty = False
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with self._log_lock:
                snapshot = list(self._history)  # 持锁快照，写盘用副本
            _atomic_write_json(HISTORY_FILE, {"version": 1, "records": snapshot},
                               backup_count=0)
        except Exception as e:
            self._history_dirty = True  # 下次 flush 重试
            _log_error(f"运行历史写盘失败: {e}")

    def _flush_history(self):
        """若历史有变动则立即刷盘（供定时器和退出时调用）。"""
        if getattr(self, "_history_dirty", False):
            self._save_history()

    def _periodic_history_flush(self):
        """P0-3：每 15 秒把累积的运行历史刷盘一次，随后自我重排。"""
        try:
            self._flush_history()
            self.root.after(15000, self._periodic_history_flush)
        except Exception:
            pass

    def _load_history(self):
        self._history = []
        if os.path.exists(HISTORY_FILE):
            try:
                with open(HISTORY_FILE, encoding="utf-8") as f:
                    data = json.load(f)
                recs = data.get("records", [])
                if isinstance(recs, list):
                    self._history = recs[-HISTORY_MAX:]
            except Exception:
                self._history = []
        self._refresh_list()

    def _history_for(self, tid) -> list[dict]:
        """返回某任务的历史记录（最新在前）。"""
        return [r for r in reversed(self._history) if r.get("tid") == tid]

    def _history_stats(self, tid):
        """返回 (成功数, 失败数, 跳过数)。"""
        ok = fail = skip = 0
        for r in self._history:
            if r.get("tid") != tid:
                continue
            res = r.get("result")
            if res == "success":
                ok += 1
            elif res == "fail":
                fail += 1
            elif res == "skip":
                skip += 1
        return ok, fail, skip

    def _clear_history(self, tid):
        with self._log_lock:
            self._history = [r for r in self._history if r.get("tid") != tid]
            self._save_history()

    # ---------- 批量操作（V1.0.19） ----------

    def _batch_set_enabled(self, enabled: bool):
        ids = set(self.selected_ids)
        changed = 0
        for t in self.tasks:
            if t.get("id") in ids and t.get("enabled") != enabled:
                t["enabled"] = enabled
                changed += 1
        if changed:
            self._save_config()
        self._refresh_list()
        self.status_var.set(f"已{'启用' if enabled else '禁用'} {len(ids)} 个任务")

    def _batch_enable(self):
        self._batch_set_enabled(True)

    def _batch_disable(self):
        self._batch_set_enabled(False)

    def _batch_delete(self):
        ids = set(self.selected_ids)
        targets = [t for t in self.tasks if t.get("id") in ids]
        if not targets:
            return
        names = "、".join(t.get("name", "") for t in targets[:5])
        if len(targets) > 5:
            names += f" 等 {len(targets)} 个"
        if not messagebox.askyesno("确认删除", f"确定要删除选中的 {len(targets)} 个任务吗？\n{names}"):
            return
        self.tasks = [t for t in self.tasks if t.get("id") not in ids]
        self.selected_id = None
        self.selected_ids = set()
        self._save_config()
        self._refresh_list()
        self.status_var.set(f"已删除 {len(targets)} 个任务")

    def _ctx_skip_once(self):
        """跳过下一次执行：将下一次执行日期加入跳过列表，调度引擎当天自动跳过。"""
        idx = self._get_selected_index()
        if idx < 0:
            return
        task = self.tasks[idx]
        now = datetime.now()
        nxt = compute_next_scheduled(task, now)
        if nxt is None:
            messagebox.showinfo("提示", "该任务没有未来的执行计划，无需跳过。")
            return
        task.setdefault("skip_dates", []).append(nxt.date().isoformat())
        self._save_config()
        self._refresh_list()
        after_next = compute_next_scheduled(task, now)
        if after_next:
            self.status_var.set(
                f"已跳过 {task.get('name')} 的下一次执行 ({nxt.date()})，"
                f"下次执行：{after_next.date()} {after_next.strftime('%H:%M')}"
            )
        else:
            self.status_var.set(f"已跳过 {task.get('name')} 的下一次执行 ({nxt.date()})")

    def _ctx_run_advance(self):
        """立即执行，并推进到下一次：一次性任务执行后禁用，其余跳过下一次。"""
        idx = self._get_selected_index()
        if idx < 0:
            messagebox.showinfo("提示", "请先选择一个任务。")
            return
        task = self.tasks[idx]
        if not self._execute_task(task):
            return
        if task.get("repeat") == "once":
            task["enabled"] = False
        else:
            nxt = compute_next_scheduled(task, datetime.now())
            if nxt:
                task.setdefault("skip_dates", []).append(nxt.date().isoformat())
        self._save_config()
        self._refresh_list()
        self.status_var.set(f"已执行并跳过: {task.get('name')}")

    # ---------- 全局暂停调度 ----------

    def _toggle_suspend(self):
        self.suspended = not self.suspended
        if self.suspended:
            if self.executor:
                self.executor.suspend()
            self.suspend_btn.config(text="恢复调度")
            self.file_menu.entryconfigure(self.suspend_menu_item, label="恢复调度")
            self.status_var.set("调度已暂停")
            # 构建修订 12：记录全局暂停（保留配置，任务不再触发）
            try:
                self.logger.warning("Sched", "全局暂停调度（保留配置，任务不再触发）")
            except Exception:
                pass
        else:
            if self.executor:
                self.executor.resume()
            self.suspend_btn.config(text="暂停调度")
            self.file_menu.entryconfigure(self.suspend_menu_item, label="暂停调度")
            self.status_var.set("调度已恢复")
            # 构建修订 12：记录全局恢复
            try:
                self.logger.info("Sched", "全局恢复调度")
            except Exception:
                pass
        self._update_sched_indicator()

    def _truncate_status(self):
        """构建修订 15：状态文本超长时中段省略，保证不挤掉右侧按钮。

        状态逻辑文本存于 self.status_var（全量，供 tooltip），显示文本由
        self.status_disp_var 承载；列1 宽度不足时保留头尾、中间以 … 替代。
        任意 .status_var.set() 经 trace 触发、窗口缩放经 foot Configure 触发。
        """
        try:
            disp = getattr(self, "status_disp_var", None)
            lbl = getattr(self, "status_lbl", None)
            if disp is None or lbl is None:
                return
            full = self.status_var.get()
            if not full:
                if disp.get() != "":
                    disp.set("")
                return
            avail = lbl.winfo_width() - 32  # 减去 padx=16*2
            if avail <= 0:
                if disp.get() != full:
                    disp.set(full)
                return
            f = font.Font(font=lbl.cget("font"))
            full_w = f.measure(full)
            if full_w <= avail:
                if disp.get() != full:
                    disp.set(full)
                return
            ell = "…"
            ell_w = f.measure(ell)
            budget = avail - ell_w
            if budget <= 0:
                if disp.get() != ell:
                    disp.set(ell)
                return
            # 二分：前后各取 k 字符，使 head+tail 宽度 <= budget
            def fits(k):
                return f.measure(full[:k]) + f.measure(full[-k:] if k < len(full) else "") <= budget

            lo, hi = 0, len(full) // 2
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if fits(mid):
                    lo = mid
                else:
                    hi = mid - 1
            head = full[:lo]
            tail = full[-lo:] if lo < len(full) else ""
            out = f"{head}{ell}{tail}"
            if disp.get() != out:
                disp.set(out)
        except Exception:
            pass

    def _ensure_footer_visible(self):
        """构建修订 15：兜底保证底部操作栏（暂停调度 / 导入导出 / 保存配置）始终可见可用。

        修订 12 的原始实现会在按钮未映射时重新 pack(side="right")，从而丢失原始 padx
        （导致按钮贴边/间距错乱）；现底部改为 grid 三列布局，按钮列 weight=0 永不被挤压，
        无需 re-pack 按钮。本函数仅确保 footer 容器映射、触发一次状态文本截断重算，
        并升起到最前回收任何残留的遮罩/抓取。幂等、可重复调用。
        """
        try:
            foot = getattr(self, "foot", None)
            if foot is None:
                return
            if not foot.winfo_ismapped():
                foot.pack(fill="x", side="bottom")
            # 按钮本就在 right 框架内、grid 布局下永不被挤压；如极端情况未映射，
            # 以记忆的 pack 配置补映射（pack() 不带参数不会重置 side/padx）。
            for b in (getattr(self, "footer_btns", None) or []):
                if not b.winfo_ismapped():
                    b.pack()
            self._truncate_status()
            self.root.lift()
            self.root.update_idletasks()
        except Exception:
            pass

    # ---------- 下次执行列定时刷新 ----------

    def _tick_next_column(self):
        """每 30 秒刷新各行『下次执行』标签，不重建列表、不影响选中状态。"""
        self._tick_next_column_once()
        self.root.after(30000, self._tick_next_column)

    def _execute_task(self, task: dict) -> bool:
        """执行单个任务，返回是否成功执行（供立即执行/立即执行并跳过复用）。"""
        path = task.get("path", "").strip()
        args = task.get("args", "").strip()
        hidden = False  # [已禁用] 隐藏窗口运行功能（V1.0.41 注释禁用）, 永远以可见方式启动
        action = task.get("action", "启动")
        # 构建修订 13：每任务可选「工作目录」；留空则用被启动程序自身所在目录
        workdir = (task.get("workdir", "") or "").strip()

        if self.executor is None:
            messagebox.showerror("错误", "后台执行器尚未就绪，请稍候重试。")
            return False

        if action in ("启动", "停止", "终止进程"):
            if not path or not os.path.exists(path):
                messagebox.showerror("错误", "程序路径无效。")
                return False

        try:
            # 邮件通知：执行开始时
            self._notify(task, "start", True, "")
            if action == "显示提醒":
                content = args or task.get("name", "")
                messagebox.showinfo(f"提醒 - {task.get('name')}", content)
                self._log_event(task, "提醒", "已显示提醒")
            # 注：关机/重启 运行时分支予以保留，兼容既有任务；UI 已注释禁用其新建入口。
            elif action == "关机":
                if not messagebox.askyesno("确认关机", f"确定要关机吗？\n任务：{task.get('name')}"):
                    return False
                self.executor._execute_action(action, path, args, hidden, workdir)
                self._log_event(task, "执行", "成功（关机）")
            elif action == "重启":
                if not messagebox.askyesno("确认重启", f"确定要重启吗？\n任务：{task.get('name')}"):
                    return False
                self.executor._execute_action(action, path, args, hidden, workdir)
                self._log_event(task, "执行", "成功（重启）")
            elif action == "启动":
                # 构建修订 34：手动执行与调度执行**同源**——开启「等待运行结束再通知」时，
                # 走 executor 的完成监听线程（拿到真实退出码/耗时/输出尾部后再发信与写历史），
                # 不再「启动即发完成邮件 + 历史 detail 留空」。
                capture = (bool(task.get("capture_output", False))
                           and bool(task.get("wait_for_exit", True)))
                _ok, detail, proc = self.executor._execute_action(
                    action, path, args, hidden, workdir, capture=capture)
                self._log_event(task, "执行", f"{action} 路径={path} | {detail}")
                if proc is not None and task.get("wait_for_exit", True):
                    self.executor._spawn_completion_watcher(task, proc, source="manual")
                    return True
            else:  # 停止 / 终止进程
                self.executor._stop_program(path)
                self._log_event(task, "执行", "成功")
            # 邮件通知：执行完成后（成功）
            self._notify(task, "complete", True, "")
            # V1.0.19：记录运行历史（手动执行成功）
            self._append_history(task.get("id"), "success", "", "manual")
            return True
        except Exception as e:
            self._log_event(task, "执行", f"失败: {e}")
            # 邮件通知：执行完成后（失败）
            self._notify(task, "complete", False, str(e))
            # V1.0.19：记录运行历史（手动执行失败）
            self._append_history(task.get("id"), "fail", str(e), "manual")
            messagebox.showerror("执行失败", str(e))
            return False

    def _browse_from_main(self):
        file_path = filedialog.askopenfilename(
            title="选择程序",
            filetypes=[("可执行文件", "*.exe"), ("所有文件", "*.*")]
        )
        if file_path:
            self.status_var.set(f"已选择: {os.path.basename(file_path)}")

    def _run_now(self):
        idx = self._get_selected_index()
        if idx < 0:
            messagebox.showinfo("提示", "请先选择一个任务。")
            return
        task = self.tasks[idx]
        if self._execute_task(task):
            self.status_var.set(f"已执行: {task.get('name')}")

    def _load_config(self):
        self._email_password_invalid = False  # P2-7：每次加载重置，失败再置位
        if os.path.exists(CONFIG_FILE):
            data = None
            try:
                with open(CONFIG_FILE, encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as e:
                # V1.0.18：主配置损坏时尝试从自动备份恢复
                data = _restore_config_from_backup(CONFIG_FILE)
                if data is not None:
                    messagebox.showwarning(
                        "配置已恢复",
                        f"配置文件损坏，已从自动备份恢复。\n原因: {e}\n"
                        f"恢复后会自动保存为当前配置，原损坏文件保留为 .bak 便于人工核对。",
                    )
                else:
                    messagebox.showerror("加载失败", f"无法读取配置文件: {e}")
            if isinstance(data, dict):
                self.tasks = data.get("tasks", [])
                # 迁移旧版单条 skip_next_date 到 skip_dates 列表
                for task in self.tasks:
                    old_skip = task.pop("skip_next_date", "").strip()
                    if old_skip:
                        task.setdefault("skip_dates", []).append(old_skip)
                    elif "skip_dates" not in task:
                        task["skip_dates"] = []
                # 读取设置（含日志保留天数），缺省补齐
                settings = data.get("settings", {})
                if not isinstance(settings, dict):
                    settings = {}
                settings.setdefault("log_retention_days", 90)
                # V1.0.61 修订 67：每日报告默认配置（默认关闭，升级无感）
                settings.setdefault("daily_report", _default_daily_report())
                # 构建修订 14：主机标识缺省补齐（留空 = 回退真实主机名）
                settings.setdefault("host_id", "")
                settings.setdefault("host_note", "")
                # V1.0.11：邮件通知配置缺省补齐
                if not isinstance(settings.get("email"), dict):
                    settings["email"] = {}
                settings["email"].setdefault("host_in_subject", True)
                settings["email"].setdefault("host_in_body", True)
                # P2 密码加密：从磁盘读取后把 SMTP 密码还原为内存明文（DPAPI 解密）
                _email_cfg = settings.get("email")
                if isinstance(_email_cfg, dict) and _email_cfg.get("password"):
                    stored_pwd = _email_cfg.get("password")
                    if stored_pwd.startswith("dpapi:"):
                        plain, ok = unprotect_email_password_safe(stored_pwd)
                        _email_cfg["password"] = plain
                        # P2-7：本应可解密却失败（跨机导入/主密钥变更/损坏）→ 标脏，
                        # 启动后在状态栏+弹窗提示，避免邮件通知静默失效。
                        if not ok and _platform_has_win32():
                            self._email_password_invalid = True
                    # 非 dpapi 前缀：明文（旧版或开发态），保持原样
                self.settings = settings
                # 分组功能（P0）：groups = 用户分组名列表（"未分组" 为内置隐含、不入库）；
                # group_mode = flat / grouped。旧配置缺省补齐，确保升级零破坏。
                if not isinstance(settings.get("groups"), list):
                    settings["groups"] = []
                settings["groups"] = [g for g in settings.get("groups", []) if g and g != "未分组"]
                if settings.get("group_mode") not in ("flat", "grouped"):
                    settings["group_mode"] = "flat"
                # 任务补 group 字段（旧配置缺省归「未分组」），并修正非法/失效引用
                for task in self.tasks:
                    g = task.get("group")
                    _valid = (isinstance(g, str) and g.strip()
                              and (g == "未分组" or g in settings.get("groups", [])))
                    if not _valid:
                        task["group"] = "未分组"
                # 开机自启真值以注册表为准，覆盖 JSON 中可能过期的记录
                settings["autostart"] = get_autostart()
        # V1.0.25：读取并应用保存的主题（仅暗色需要启动时重着色，浅色即默认）
        self.theme_mode = self.settings.get("theme", "light")
        # P0：分组视图模式从配置恢复（缺省 flat = 与旧版平铺一致）
        self.group_mode = self.settings.get("group_mode", "flat")
        if self.theme_mode == "dark":
            self._apply_theme("dark")
        self._refresh_list()
        self._validate_task_paths()   # P0-3：启动专用路径可达性校验（仅已启用 + 需要路径的动作）
        self._surface_validation()  # P1-2：启动时若有脏数据/路径不可达则状态栏提示 + 非 pytest 弹窗

        # V1.0.43：注入全局节假日日历到调度内核（缺省空集 = 升级无感）
        set_holiday_calendar(self.settings.get("holidays", []),
                             self.settings.get("workdays_makeup", []))

        # 构建修订 12：记录配置加载结果（供运维追溯启动时的任务基线）
        try:
            _n = len(self.tasks)
            _en = sum(1 for t in self.tasks if t.get("enabled", True))
            if os.path.exists(CONFIG_FILE):
                self.logger.info("Config", f"配置已加载 | 任务数={_n} 已启用={_en} <- {CONFIG_FILE}")
            else:
                self.logger.info("Config", "未找到配置文件，使用默认空配置")
        except Exception:
            pass

    # ---------- 导出 / 导入：目录记忆与内容组装（V1.0.27 构建修订 10） ----------
    def _dir_is_remembered(self, settings_key):
        """记忆目录是否有效可用（供对话框文案显示「默认」还是「已记住」）。"""
        cand = ""
        try:
            cand = str(self.settings.get(settings_key) or "").strip()
        except Exception:
            cand = ""
        return bool(cand) and os.path.isdir(cand)

    def _dir_with_fallback(self, settings_key):
        """读取记忆目录；无效时回落到默认导出目录（``<程序运行目录>/export``）。

        目录可能被用户删掉、或在换机器后失效，这种情形静默回落而不是弹错——
        用户点「导出」的目的是把文件存下来，不是被告知上次那个目录不在了。
        回落目标是 ``<程序运行目录>/export``（V1.0.52 起名，见 EXPORT_SUBDIR）。
        """
        cand = ""
        try:
            cand = str(self.settings.get(settings_key) or "").strip()
        except Exception:
            cand = ""
        if cand and os.path.isdir(cand):
            return cand
        return _export_default_dir()

    def _remember_dir(self, settings_key, file_path):
        """记住本次使用的目录（随下一次 _save_config 落盘）。"""
        try:
            d = os.path.dirname(os.path.abspath(file_path))
        except Exception:
            return
        if d:
            self.settings[settings_key] = d

    def _build_export_payload(self, scope, include_password):
        """按导出范围组装 payload。

        - 任务始终在
        - scope >= settings：带除本机属性 / 邮件配置外的全部应用设置
          （节假日日历、回溯补跑天数、分组、主题……见 settings_for_export）
        - scope == all：再带 email 配置
        - SMTP 密码仅在显式勾选时写入，且**未勾选时整个 ``password`` 键都不出现**
          （写成空串会在导入端把目标机已配好的密码清空，而且是静默失效）
        """
        payload = {
            "_meta": {
                "app": APP_NAME,
                "app_version": APP_VERSION,
                "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "host_id": _resolve_host_id(self.settings),
                "task_count": len(self.tasks),
                "schema": EXPORT_SCHEMA_VERSION,
                "scope": scope,
                "has_password": bool(include_password),
            },
            "tasks": self.tasks,
        }
        if scope in (EXPORT_SCOPE_SETTINGS, EXPORT_SCOPE_ALL):
            # 修订 54：从 4 项白名单改为「排除法」——除本机属性 / 邮件配置 /
            # 内部运行态外全部导出，口径集中在 settings_for_export（单一来源）。
            exported = settings_for_export(self.settings)
            if scope == EXPORT_SCOPE_ALL:
                email_cfg = self.settings.get("email")
                if isinstance(email_cfg, dict):
                    email = {k: v for k, v in email_cfg.items()
                             if k != "password" and not str(k).startswith("_")}
                    if include_password and email_cfg.get("password"):
                        email["password"] = email_cfg["password"]
                    exported["email"] = email
            # 本机属性（开机自启 / 目录记忆）已由 settings_for_export 统一剔除，
            # 此处不再重复 pop（口径只有一处，避免两处分叉）。注意 host_id/host_note
            # 按设计须随配置导出（换机搬迁时标识跟着走），但导入时默认不覆盖本机标识
            # （见 ImportConfigDialog「同时导入主机标识」）。
            payload["settings"] = exported
        return payload

    def _apply_imported_settings(self, new_settings):
        """把导入文件里的应用设置合并进本机，返回实际写入的键集合。

        口径与导出端同源（settings_for_export）：除本机属性 / 邮件配置 / 内部运行态外
        一律接受，所以手工构造的文件想借机塞 autostart 也塞不进来。唯一的额外例外是
        主机标识 / 主机备注——它们有独立的「同时导入主机标识」勾选项（默认保留本机），
        不参与这里的通吃合并（见 SETTINGS_IMPORT_OPT_IN_KEYS）。
        写入后即时刷新内核与界面（节假日日历 / 分组视图 / 回溯补跑天数），
        避免「配置变了、要重启才生效」。

        修订 54：此前只认 log_retention_days / theme 两项，导致节假日日历等设置
        「导出得出去、导不进来」。
        """
        applied = settings_for_export(new_settings)
        # 主机标识 / 主机备注走「同时导入主机标识」勾选项，这里不碰（默认保留本机）
        for key in SETTINGS_IMPORT_OPT_IN_KEYS:
            if key in applied:
                del applied[key]
        for key, value in applied.items():
            self.settings[key] = value
        if not applied:
            return applied
        # 节假日日历 / 调休工作日：写入后必须即时注入调度内核
        if "holidays" in applied or "workdays_makeup" in applied:
            set_holiday_calendar(self.settings.get("holidays", []),
                                 self.settings.get("workdays_makeup", []))
        # 分组视图模式：同步视图状态与分段控件
        if "group_mode" in applied:
            self.group_mode = self.settings.get("group_mode", self.group_mode)
            try:
                self._update_group_mode_pills()
            except Exception:
                pass
        # 回溯补跑天数：同步给运行中的调度线程（无需重启即生效）
        if "catchup_backlog_days" in applied and getattr(self, "executor", None) is not None:
            try:
                self.executor._backlog_days = int(self.settings["catchup_backlog_days"])
            except (TypeError, ValueError):
                pass
        return applied

    def _import_config(self):
        """导入配置：读文件 → 弹导入对话框（来源信息 + 逐项选择）→ 按覆盖策略合并。"""
        try:
            init_dir = self._dir_with_fallback("last_import_dir")
        except Exception:
            init_dir = None
        file_path = filedialog.askopenfilename(
            title="导入配置",
            initialdir=init_dir if init_dir and os.path.isdir(init_dir) else None,
            filetypes=[("JSON 配置文件", "*.json"), ("所有文件", "*.*")]
        )
        if not file_path:
            return

        try:
            with open(file_path, encoding="utf-8") as f:
                data = json.load(f)

            if not isinstance(data, dict) or "tasks" not in data:
                messagebox.showerror("导入失败", "无效的配置文件格式：缺少 'tasks' 字段。")
                return

            new_tasks = data.get("tasks", [])
            if not isinstance(new_tasks, list):
                messagebox.showerror("导入失败", "无效的配置文件格式：'tasks' 必须是列表。")
                return

            # 旧版文件没有 _meta，按 schema=1 处理（向后兼容）
            meta = data.get("_meta") if isinstance(data.get("_meta"), dict) else {}
            schema = meta.get("schema", 1)
            if isinstance(schema, int) and schema > EXPORT_SCHEMA_VERSION:
                messagebox.showerror(
                    "导入失败",
                    f"该文件由更新版本的 WinTask 导出（结构版本 {schema}，"
                    f"本程序支持到 {EXPORT_SCHEMA_VERSION}）。请升级程序后再导入。")
                return

            new_settings = data.get("settings") if isinstance(data.get("settings"), dict) else {}
            has_email = isinstance(new_settings.get("email"), dict) and bool(new_settings["email"])

            dlg = ImportConfigDialog(
                self.root, os.path.basename(file_path), meta,
                has_settings=bool(new_settings), has_email=has_email,
                task_count=len(new_tasks), current_count=len(self.tasks),
                local_host_id=_resolve_host_id(self.settings),
                has_host_id=bool(new_settings.get("host_id") or new_settings.get("host_note")),
                palette=self._ui_palette())
            self.root.wait_window(dlg)
            if not dlg.result:
                return
            choice = dlg.result
            # 构建修订 12：记录导入决策（来源/范围/覆盖项），便于审计与问题追溯
            try:
                _host = meta.get("host_id") or "—"
                self.logger.info(
                    "Config",
                    f"导入配置 | 来源主机={_host} 文件={os.path.basename(file_path)} "
                    f"任务={len(new_tasks)} 含设置={bool(new_settings)} 含邮件={has_email} "
                    f"-> 覆盖: 任务={choice.get('import_tasks')} "
                    f"设置={choice.get('import_settings')} 邮件={choice.get('import_email')} "
                    f"主机标识={choice.get('import_host_id')}")
            except Exception:
                pass

            if choice.get("import_tasks"):
                self.tasks = new_tasks
                self.selected_id = None
                self._imported_name = os.path.basename(file_path)

            if choice.get("import_settings"):
                applied = self._apply_imported_settings(new_settings)
                new_theme = str(self.settings.get("theme") or "")
                if ("theme" in applied and new_theme in ("light", "dark")
                        and new_theme != self.theme_mode):
                    self._apply_theme(new_theme)   # 立即生效，避免「配置变了界面没变」

            if choice.get("import_email"):
                incoming = dict(new_settings.get("email") or {})
                merged = dict(self.settings.get("email") or {})
                incoming_pw = incoming.pop("password", None)
                merged.update(incoming)
                # 文件未带密码（通常是导出时没勾选）时保留本机已有密码；
                # 用空值覆盖会让邮件通知静默失效，而没人会立刻发现。
                if incoming_pw:
                    merged["password"] = incoming_pw
                self.settings["email"] = merged

            # 主机标识：默认不覆盖本机（避免 A 机配置分发到 B 机把 B 机的名字改掉）；
            # 仅当用户在导入对话框勾选「同时导入主机标识」时才写入。
            if choice.get("import_host_id"):
                for key in ("host_id", "host_note"):
                    if key in new_settings:
                        self.settings[key] = new_settings[key]

            self._remember_dir("last_import_dir", file_path)
            self._refresh_list()
            self._save_config()
            self._surface_validation(popup=False)  # P1-2：导入后状态栏提示（不重复弹窗）
            self.status_var.set(f"已导入: {os.path.basename(file_path)}")
            self._set_tooltip(self.status_lbl, f"完整路径：{file_path}")
            # 构建修订 12：导入完成 + 兜底保证底部操作栏（暂停调度/导入导出）始终可见，
            # 杜绝任何异常路径下底部按钮被遮罩/隐藏导致无法操作的问题。
            try:
                self.logger.info("Config",
                                 f"导入完成 | 当前任务数={len(self.tasks)} -> {CONFIG_FILE}")
            except Exception:
                pass
            self._ensure_footer_visible()
        except json.JSONDecodeError as e:
            messagebox.showerror("导入失败", f"JSON 解析错误: {e}")
        except Exception as e:
            messagebox.showerror("导入失败", str(e))

    def _export_config(self):
        """导出配置：先弹导出对话框（文件名 / 目录 / 范围 / 密码），再走系统另存为。

        预览的 ``filename`` 与实际传给「另存为」的 ``initialfile`` 是同一个字符串，
        因此界面上看到什么名字，存下来就是什么名字。
        """
        initial_dir = self._dir_with_fallback("last_export_dir")
        try:
            dlg = ExportConfigDialog(self.root, self.settings, len(self.tasks),
                                     initial_dir=initial_dir,
                                     palette=self._ui_palette(),
                                     remembered=self._dir_is_remembered("last_export_dir"))
            self.root.wait_window(dlg)
        except Exception as e:
            messagebox.showerror("导出失败", f"无法打开导出对话框：{e}")
            return
        if not dlg.result:
            return

        filename = dlg.result.get("filename") or _default_export_filename(self.settings)
        directory = dlg.result.get("directory") or initial_dir
        try:
            file_path = filedialog.asksaveasfilename(
                title="保存配置文件",
                initialfile=filename,
                initialdir=directory if os.path.isdir(directory) else None,
                defaultextension=".json",
                filetypes=[("JSON 配置文件", "*.json"), ("所有文件", "*.*")],
            )
        except Exception:
            file_path = None
        if not file_path:
            return

        try:
            payload = self._build_export_payload(
                dlg.result.get("scope") or EXPORT_SCOPE_TASKS,
                bool(dlg.result.get("include_password")))
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            self._remember_dir("last_export_dir", file_path)
            self._save_config()
            extra = " + 应用设置" if "settings" in payload else ""
            self.status_var.set(
                f"已导出 {len(self.tasks)} 个任务{extra} → {os.path.basename(file_path)}")
            self._set_tooltip(self.status_lbl, f"完整路径：{file_path}")
            # 构建修订 12：记录导出（范围/含密码/目标文件），便于备份迁移审计
            try:
                _scope = dlg.result.get("scope") or EXPORT_SCOPE_TASKS
                _pw = bool(dlg.result.get("include_password"))
                self.logger.info("Config",
                                f"导出配置 | 范围={_scope} 含SMTP密码={_pw} 任务数={len(self.tasks)}"
                                f" -> {file_path}")
            except Exception:
                pass
        except Exception as e:
            messagebox.showerror("导出失败", f"{e}\n目标文件：{file_path}")
            # 构建修订 12：导出失败也落日志，便于定位权限/磁盘问题
            try:
                self.logger.error("Config", f"导出配置失败: {e} (目标: {file_path})")
            except Exception:
                pass

    def _save_config(self):
        """保存当前任务配置与设置到默认配置文件（config/scheduler_config.json）。

        V1.0.18：原子写（临时文件 + os.replace）+ 滚动保留 3 份自动备份，
        防止写盘中断导致配置损坏；损坏时 _load_config 会尝试从备份自动恢复。
        V1.0.23：_cfg_lock 串行化所有配置写，杜绝后台线程与用户操作并发写同一文件。
        V1.0.24（P2 密码加密）：落地前对 SMTP 密码做 DPAPI 加密，内存中始终为明文。
        """
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            settings = self.settings
            email_cfg = settings.get("email")
            if isinstance(email_cfg, dict) and email_cfg.get("password"):
                # 仅在落盘副本中加密，避免污染内存里的明文密码
                settings = copy.deepcopy(settings)
                settings["email"] = dict(email_cfg)
                settings["email"]["password"] = protect_email_password(email_cfg.get("password"))
            payload = {"tasks": self.tasks, "settings": settings}
            with self._cfg_lock:
                _atomic_write_json(CONFIG_FILE, payload, backup_count=3)
            self.status_var.set(f"配置已保存: {datetime.now().strftime('%H:%M:%S')}")
            # 构建修订 12：记录配置落盘（含任务数与备份份数）
            try:
                self.logger.info("Config",
                                 f"配置已保存 | 任务数={len(self.tasks)} -> {CONFIG_FILE}（自动备份 3 份）")
            except Exception:
                pass
        except Exception as e:
            messagebox.showerror("保存失败", str(e))

    def _show_host_id_settings(self):
        """打开主机标识设置对话框（构建修订 14）。"""
        dialog = HostIdSettingsDialog(self.root, self.settings, palette=self._ui_palette())
        self.root.wait_window(dialog)
        self._save_config()
        self.status_var.set("主机标识设置已更新")

    def _show_settings(self):
        """设置对话框：当前可配置日志保留天数（默认 90 天，0 表示永久保留）。"""
        win = tk.Toplevel(self.root)
        win.title("设置")
        win.transient(self.root)
        win.resizable(False, False)

        tk.Label(win, text="日志保留天数（天）", anchor="w").pack(
            padx=16, pady=(16, 2), fill="x")
        tk.Label(
            win,
            text="超过该天数的旧日志文件（logs/YYMMDD.log）将被自动删除；0 表示永久保留。",
            anchor="w", fg="#666666", font=("TkDefaultFont", 9),
        ).pack(padx=16, pady=(0, 8), fill="x")

        var = tk.IntVar(value=int(self.settings.get("log_retention_days", 90)))
        # 构建修订 27 / D6：原生 ttk.Spinbox → 自定义 RoundedStepper
        RoundedStepper(win, variable=var, min_=0, max_=3650, step=1, width=110,
                       palette=self._ui_palette(), font_size=FS_BODY).pack(padx=16, anchor="w")

        # 回溯补跑天数（R1：多日停机 / 跨午夜休眠漏跑的回看窗口）
        bk = tk.Frame(win)
        bk.pack(padx=16, pady=(12, 0), anchor="w", fill="x")
        tk.Label(bk, text="回溯补跑天数（天）", anchor="w").pack(side="left")
        self.backlog_days_var = tk.IntVar(value=int(self.settings.get("catchup_backlog_days", 7)))
        RoundedStepper(bk, variable=self.backlog_days_var, min_=1, max_=30, step=1, width=110,
                       palette=self._ui_palette(), font_size=FS_BODY).pack(side="left", padx=8)
        tk.Label(bk, text="（错过执行的回看窗口，默认 7 天）", anchor="w", fg="#888888",
                 font=("TkDefaultFont", 9)).pack(side="left", padx=4)

        # 开机自启（仅 Windows 生效；跨平台降级时仅展示状态）
        ar = tk.Frame(win)
        ar.pack(padx=16, pady=(12, 0), anchor="w", fill="x")
        tk.Label(ar, text="开机自动启动", anchor="w").pack(side="left")
        self.autostart_var = tk.BooleanVar(value=bool(self.settings.get("autostart", False)))
        ToggleSwitch(ar, self.autostart_var, palette=self._ui_palette()).pack(side="left", padx=8)
        if not _platform_has_win32():
            tk.Label(ar, text="（仅 Windows 支持）", anchor="w", fg="#888888",
                     font=("TkDefaultFont", 9)).pack(side="left", padx=4)

        tk.Button(
            win, text="每日报告设置...", width=18,
            command=lambda: self._show_daily_report_settings(),
        ).pack(padx=16, pady=(10, 0), anchor="w")

        tk.Button(
            win, text="邮件通知设置...", width=18,
            command=lambda: self._show_email_settings(),
        ).pack(padx=16, pady=(8, 0), anchor="w")

        tk.Button(
            win, text="主机标识设置...", width=18,
            command=lambda: self._show_host_id_settings(),
        ).pack(padx=16, pady=(8, 0), anchor="w")

        tk.Button(
            win, text="节假日设置...", width=18,
            command=lambda: self._show_holiday_settings(),
        ).pack(padx=16, pady=(8, 0), anchor="w")

        def _apply():
            try:
                days = int(var.get())
            except (ValueError, TypeError):
                days = 90
            if days < 0:
                days = 0
            self.settings["log_retention_days"] = days
            # 回溯补跑天数（R1）
            try:
                bk_days = int(self.backlog_days_var.get())
            except (ValueError, TypeError):
                bk_days = 7
            if bk_days < 1:
                bk_days = 1
            if bk_days > 30:
                bk_days = 30
            self.settings["catchup_backlog_days"] = bk_days
            # 开机自启：以注册表为真值来源，仅状态变化时写注册表
            want = self.autostart_var.get()
            if want != get_autostart():
                if not set_autostart(want):
                    messagebox.showwarning(
                        "开机自启", "写入注册表失败，开机自启未能设置（可能需要管理员权限）。")
            self.settings["autostart"] = get_autostart()
            self._save_config()
            self._purge_old_logs()
            # 实时同步给运行中的调度线程（无需重启即生效）
            if getattr(self, "executor", None) is not None:
                self.executor._backlog_days = bk_days
            win.destroy()
            self.status_var.set(f"设置已保存（日志保留 {days} 天，回溯补跑 {bk_days} 天）")

        btn_frame = tk.Frame(win)
        btn_frame.pack(pady=(12, 14))
        tk.Button(btn_frame, text="确定", width=12, command=_apply).pack(side="left", padx=8)
        tk.Button(btn_frame, text="取消", width=12, command=win.destroy).pack(side="left", padx=8)

        # 根据内容自适应窗口大小，避免新增控件后底部按钮被截断
        win.update_idletasks()
        w = max(380, win.winfo_reqwidth())
        h = win.winfo_reqheight()
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 2
        win.geometry(f"{w}x{h}+{x}+{y}")

        win.focus_set()

    def _show_daily_report_settings(self):
        """打开每日报告设置对话框（V1.0.61 修订 67）。"""
        dialog = DailyReportDialog(self.root, self.settings, self.email_notifier,
                                   palette=self._ui_palette())
        self.root.wait_window(dialog)
        self._save_config()
        self.status_var.set("每日报告设置已更新")

    def _show_email_settings(self):
        """打开邮件通知设置对话框（全局 SMTP 与默认收件人）。"""
        dialog = EmailSettingsDialog(self.root, self.settings, self.email_notifier,
                                     palette=self._ui_palette())
        self.root.wait_window(dialog)
        self._save_config()
        self.status_var.set("邮件设置已更新")

    def _show_holiday_settings(self):
        """打开节假日日历设置对话框；保存后立即刷新内核日历并落盘。"""
        dlg = HolidaySettingsDialog(self.root, self.settings, palette=self._ui_palette())
        self.root.wait_window(dlg)
        # 对话框内已即时刷新内核日历；此处落盘 + 状态提示
        self._save_config()
        self.status_var.set("节假日日历已更新")

    # ---------- 执行日志 ----------

    def _log_event(self, task: dict, level: str, message: str):
        """线程安全写入一条结构化执行日志（logs/YYMMDD.log）。

        level 为执行器传入的语义级别（执行 / 提醒 / 失败 / 警告），此处映射到
        标准级别后交给 AppLogger 统一格式化。
        """
        name = task.get("name", "") if isinstance(task, dict) else ""
        msg = f"「{name}」 {message}" if name else message
        # 语义级别 -> 标准级别
        lvl = "INFO"
        if level == "失败" or "失败" in message:
            lvl = "ERROR"
        elif level in ("警告", "warn", "warning"):
            lvl = "WARN"
        elif level in ("跳过", "skip", "skipped"):
            lvl = "WARN"
        elif level in ("提醒", "remind"):
            lvl = "INFO"
        if getattr(self, "logger", None) is not None:
            self.logger.log(lvl, "Task", msg)
            return
        # 兜底：logger 尚未就绪（极早期调用）时直接落盘，保证不丢日志
        now = datetime.now()
        line = (f"[{now.strftime('%Y-%m-%d %H:%M:%S')}.{now.microsecond // 1000:03d}] "
                f"[{lvl}] [Task] {msg}\n")
        try:
            with self._log_lock:
                os.makedirs(LOG_DIR, exist_ok=True)
                with open(os.path.join(LOG_DIR, now.strftime("%y%m%d") + ".log"),
                          "a", encoding="utf-8") as f:
                    f.write(line)
        except Exception as e:
            _log_error(f"执行日志写盘失败: {e}")

    def _purge_old_logs(self):
        """按设置的保留天数清理过期日志文件（logs/YYMMDD.log）。

        - log_retention_days <= 0 表示永久保留，不清理；
        - 以文件名中的日期（%y%m%d）判断是否过期，早于「今天-保留天数」则删除；
        - 无法按日期解析的文件名（如旧格式的 execution_log.txt）跳过，予以保留。
        """
        retention = self.settings.get("log_retention_days", 90)
        try:
            retention = int(retention)
        except (TypeError, ValueError):
            retention = 90
        if retention <= 0:
            return
        cutoff = (datetime.now() - timedelta(days=retention)).date()
        try:
            for fn in os.listdir(LOG_DIR):
                if not fn.endswith(".log"):
                    continue
                stem = fn[:-4]
                try:
                    d = datetime.strptime(stem, "%y%m%d").date()
                except ValueError:
                    continue  # 旧格式/无法解析，保留
                if d < cutoff:
                    try:
                        os.remove(os.path.join(LOG_DIR, fn))
                    except OSError:
                        pass
        except FileNotFoundError:
            pass

    def _show_log_viewer(self):
        """V1.0.25：执行日志查看器——顶部日期选择 + 统计卡片 + 结构化日志行。

        日志按天分文件（logs/YYMMDD.log），默认显示当天；支持清空当前所选日期。
        """
        win = tk.Toplevel(self.root)
        win.title(f"{APP_NAME} - 执行日志")
        win.geometry("700x540")
        win.transient(self.root)
        win.grab_set()
        bg = self._ui("bg")
        surface = self._ui("surface")
        border = self._ui("border")
        text_sub = self._ui("text_sub")
        text_main = self._ui("text")

        file_map: dict[str, str] = {}
        date_labels: list[str] = []
        today_label = datetime.now().strftime("%Y-%m-%d")

        def _scan_logs():
            file_map.clear()
            date_labels.clear()
            try:
                for fn in os.listdir(LOG_DIR):
                    if not fn.endswith(".log"):
                        continue
                    stem = fn[:-4]
                    try:
                        d = datetime.strptime(stem, "%y%m%d").date()
                        label = d.strftime("%Y-%m-%d")
                    except ValueError:
                        label = "历史(旧格式)"
                    file_map[label] = fn
                    date_labels.append(label)
            except FileNotFoundError:
                pass
            date_labels.sort(key=lambda lb: (lb == "历史(旧格式)", lb), reverse=True)

        _scan_logs()

        # 顶部：标题 + 日期选择
        top = tk.Frame(win, bg=bg)
        top.pack(side="top", fill="x", padx=16, pady=(14, 8))
        tk.Label(top, text="执行日志", bg=bg, fg=text_main,
                 font=(UI_FONT, FS_TITLE, "bold")).pack(side="left")
        tk.Label(top, text="所有任务的运行记录与结果", bg=bg, fg=text_sub,
                 font=(UI_FONT, FS_BODY)).pack(side="left", padx=(8, 0))
        right = tk.Frame(top, bg=bg)
        right.pack(side="right")
        tk.Label(right, text="日期：", bg=bg, fg=text_sub, font=(UI_FONT, FS_BODY)).pack(side="left")
        combo = ttk.Combobox(right, values=date_labels, state="readonly", width=16,
                             font=(UI_FONT, FS_BODY))
        combo.pack(side="left", padx=(4, 0))
        if today_label in file_map:
            combo.set(today_label)
        elif date_labels:
            combo.set(date_labels[0])
        else:
            combo.set("")

        # 统计卡片
        stat_frame = tk.Frame(win, bg=bg)
        stat_frame.pack(fill="x", padx=16, pady=(0, 8))
        stat_vals = {"total": tk.StringVar(value="0"), "ok": tk.StringVar(value="0"),
                     "fail": tk.StringVar(value="0"), "rate": tk.StringVar(value="0%")}
        for key, label, color in [("total", "今日执行", text_main),
                                  ("ok", "成功", self._ui("ok")),
                                  ("fail", "失败", self._ui("danger")),
                                  ("rate", "成功率", text_main)]:
            card = tk.Frame(stat_frame, bg=surface, highlightbackground=border,
                            highlightthickness=1)
            card.pack(side="left", fill="x", expand=True, padx=4, pady=4)
            tk.Label(card, text=label, bg=surface, fg=text_sub, font=(UI_FONT, FS_BODY)).pack(
                anchor="w", padx=12, pady=(8, 0))
            tk.Label(card, textvariable=stat_vals[key], bg=surface, fg=color,
                     font=(UI_FONT, FS_METRIC, "bold")).pack(anchor="w", padx=12, pady=(0, 8))

        # 可滚动日志区
        list_container = tk.Frame(win, bg=bg)
        list_container.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        canvas = tk.Canvas(list_container, bg=bg, highlightthickness=0)
        vsb = ttk.Scrollbar(list_container, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(canvas, bg=bg)
        inner_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(inner_id, width=e.width))

        btn_frame = tk.Frame(win, bg=bg)
        btn_frame.pack(side="bottom", fill="x", padx=16, pady=8)

        def _clear():
            label = combo.get()
            fn = file_map.get(label)
            if not fn:
                return
            if not messagebox.askyesno("清空日志", f"确定要清空 {label} 的执行日志吗？此操作不可撤销。"):
                return
            try:
                with self._log_lock:
                    target = os.path.join(LOG_DIR, fn)
                    if os.path.exists(target):
                        open(target, "w", encoding="utf-8").close()
                _load()
                self.status_var.set(f"{label} 的执行日志已清空")
            except Exception as e:
                messagebox.showerror("清空失败", str(e))

        def _load():
            label = combo.get()
            fn = file_map.get(label)
            for child in inner.winfo_children():
                child.destroy()
            lines = []
            if fn and os.path.exists(os.path.join(LOG_DIR, fn)):
                try:
                    with open(os.path.join(LOG_DIR, fn), encoding="utf-8") as f:
                        lines = [ln.rstrip("\n") for ln in f if ln.strip()]
                except Exception as e:
                    lines = [f"读取日志失败: {e}"]
            elif fn is None:
                lines = []
            else:
                lines = ["（暂无执行日志）"]

            # 构建修订 12：兼容新结构化格式 [ts.mmm] [LEVEL] [Component] msg
            # （旧格式无毫秒、中文 level 的日志仍可解析，失败回退整行显示）
            pat = re.compile(
                r"^\[(\d{4}-\d{2}-\d{2} (\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?))\]\s*\[([A-Za-z]+)\]\s*(.*)$")
            total = ok = fail = 0
            for ln in lines:
                m = pat.match(ln)
                if not m:
                    ts, level, msg = "", "日志", ln
                else:
                    # group2=HH:MM:SS(.mmm), group3=LEVEL, group4=消息（含 [Component] 前缀）
                    ts, level, msg = m.group(2), m.group(3), m.group(4)
                lvl_up = (level or "").upper()
                if lvl_up == "ERROR" or "失败" in ln:
                    fail += 1
                    result, rc, rb = "失败", self._ui("danger"), self._ui("danger_bg")
                elif lvl_up == "WARN" or "警告" in ln:
                    result, rc, rb = "警告", self._ui("warn"), self._ui("warn_bg")
                elif (lvl_up == "INFO" and
                      ("成功" in ln or "已启动" in ln or "已显示提醒" in ln
                       or "恢复" in ln or "完成" in ln or "已启用" in ln
                       or "已导出" in ln or "已导入" in ln or "已保存" in ln
                       or "已加载" in ln or "已删除" in ln or "已新建" in ln
                       or "已复制" in ln or "已重命名" in ln or "已自动禁用" in ln)):
                    ok += 1
                    result, rc, rb = "成功", self._ui("ok"), self._ui("ok_bg")
                else:
                    result, rc, rb = (level or "日志"), text_sub, surface
                total += 1
                row = tk.Frame(inner, bg=surface, highlightbackground=border,
                               highlightthickness=1)
                row.pack(fill="x", pady=3)
                tk.Label(row, text=ts, bg=surface, fg=text_sub,
                         font=("Consolas", 9)).pack(side="left", padx=(10, 8))
                tk.Label(row, text=msg, bg=surface, fg=text_main,
                         font=(UI_FONT, FS_BODY), anchor="w").pack(side="left", fill="x",
                                                               expand=True, padx=(0, 8))
                tk.Label(row, text=result, bg=rb, fg=rc, font=(UI_FONT, FS_BODY),
                         padx=8, pady=2).pack(side="right", padx=(0, 10))
            stat_vals["total"].set(str(total))
            stat_vals["ok"].set(str(ok))
            stat_vals["fail"].set(str(fail))
            stat_vals["rate"].set(f"{round(ok / total * 100) if total else 0}%")

        def _refresh():
            _scan_logs()
            combo["values"] = date_labels
            if today_label in file_map:
                combo.set(today_label)
            elif date_labels:
                combo.set(date_labels[0])
            _load()

        combo.bind("<<ComboboxSelected>>", lambda e: _load())
        tk.Button(btn_frame, text="刷新", width=10, command=_refresh).pack(side="left", padx=4)
        tk.Button(btn_frame, text="清空当前", width=10, command=_clear).pack(side="left", padx=4)
        tk.Button(btn_frame, text="关闭", width=10, command=win.destroy).pack(side="right", padx=4)

        _load()
        win.focus_set()

    def _call_on_ui(self, func, *args):
        """线程安全地切回主线程执行回调；主循环已退出或 root 已销毁时静默放弃。

        执行器工作线程经 on_* 回调切回主线程时调用本方法，避免在 root 销毁后
        仍调 self.root.after 触发 RuntimeError: main thread is not in main loop。
        """
        try:
            root = getattr(self, "root", None)
            if root is not None and root.winfo_exists():
                root.after(0, func, *args)
        except Exception:
            pass

    def _start_executor(self):
        self.executor = TaskExecutor(
            lambda: copy.deepcopy(self.tasks),  # P0-2：执行线程使用深拷贝快照，不再共享 self.tasks 内字典
            on_warning=self._notify_warning,
            on_reminder=self._notify_reminder,
            on_executed=self._on_task_executed,
            on_skip=self._on_skip,
            on_log=self._log_event,
            on_catchup=self._on_catchup,
            on_notify=self._notify,
            on_fail=self._on_task_failed,
            on_history=self._on_history,
            backlog_days=int(self.settings.get("catchup_backlog_days", 7)),
            history_lookup=self._has_run_on,
        )
        self.executor.start()
        # 构建修订 12：记录调度线程启动与监控基线
        try:
            _en = sum(1 for t in self.tasks if t.get("enabled", True))
            self.logger.info("Sched", f"调度线程已启动 | 监控 {_en}/{len(self.tasks)} 个已启用任务")
        except Exception:
            pass
        # 定时刷新『下次执行』列
        self.root.after(30000, self._tick_next_column)

    def _notify(self, task: dict, stage: str, success: bool = True, detail: str = ""):
        """邮件通知回调（由调度线程调用，内部异步发送，立即返回）。"""
        self.email_notifier.notify(task, stage, success, detail)

    def _notify_reminder(self, task: dict):
        """显示提醒动作：在主线程弹窗显示提醒内容。"""
        content = task.get("args", "") or task.get("name", "")
        self._call_on_ui(lambda: messagebox.showinfo(f"提醒 - {task.get('name')}", content))

    def _on_task_failed(self, task: dict, detail: str):
        """V1.0.18：任务执行失败通知——托盘气泡或浮窗提醒（线程安全切回主线程）。

        执行日志与失败邮件由调度线程负责；这里只负责给用户可见的失败提醒。
        """
        msg = f"任务『{task.get('name')}』执行失败：{detail}"
        self._call_on_ui(lambda: self._show_failure_ui(msg))

    def _show_failure_ui(self, msg: str):
        """显示失败提醒：优先托盘气泡，否则用自动消失的浮窗。"""
        if HAS_PYSTRAY and self.tray_icon is not None:
            try:
                self.tray_icon.notify(msg, f"{APP_NAME} 执行失败")
                return
            except Exception:
                pass
        self._show_toast(msg, title=f"{APP_NAME} 执行失败")

    def _on_task_executed(self, task: dict):
        """一次性任务执行完成后，切回主线程将其禁用并保存。"""
        # 构建修订 12：记录一次性任务执行完成（调度线程回调，AppLogger 线程安全）
        try:
            self.logger.info("Task", f"一次性任务「{task.get('name', '')}」执行完成，已自动禁用")
        except Exception:
            pass
        self._call_on_ui(self._disable_task_by_id, task.get("id"))

    def _on_skip(self, tid, cleaned_skip_dates):
        """Skip Once 消费后，切回主线程把清理后的 skip_dates 回写配置并刷新列表。

        P0-2：执行线程传来的 tid 与清理结果均为主线程安全数据（来自深拷贝快照，
        不含共享可变对象），通过 after(0) 回到主线程修改 self.tasks 并落盘。
        """
        self._call_on_ui(self._apply_skip_dates, tid, cleaned_skip_dates)

    def _apply_skip_dates(self, tid, cleaned_skip_dates):
        """在主线程把清理后的 skip_dates 写回真实配置并保存。"""
        for t in self.tasks:
            if t.get("id") == tid:
                t["skip_dates"] = list(cleaned_skip_dates)
                break
        self._save_config()
        self._refresh_list()

    def _on_catchup(self, candidates: list[dict]):
        """启动后/每日0点回溯检测到漏跑任务（R1），切回主线程弹出补跑确认对话框。

        candidates: list[{"task": task, "target": datetime, "date": date}]，
        仅含『真漏跑』（已通过对账过滤掉有执行记录的日子）。
        """
        if not candidates:
            return
        # 构建修订 12：记录启动后漏跑检测（运维追溯「为何某些任务没按预期跑」）
        try:
            _names = "、".join((c.get("task") or {}).get("name", "?") for c in candidates[:5])
            _more = f" 等 {len(candidates)} 个" if len(candidates) > 5 else ""
            self.logger.warning("Sched", f"回溯检测到 {len(candidates)} 个错过执行时间的任务：{_names}{_more}")
        except Exception:
            pass
        # 为每个候选标注『漏跑日期/时刻』（瞬态，写入深拷贝快照，不污染 config）
        annotated = []
        for c in candidates:
            t = dict(c.get("task") or {})
            d = c.get("date")
            t["_missed_date"] = d.isoformat() if isinstance(d, date) else ""
            t["_missed_target"] = c.get("target")
            annotated.append(t)
        self._call_on_ui(lambda: CatchUpDialog(self.root, annotated, self._apply_catchup,
                                                 palette=self._ui_palette()))

    def _apply_catchup(self, task: dict, execute: bool, defaulted: bool = False):
        """应用漏跑对话框的决定：标记已触发避免重复，并按选择执行或跳过。

        由主线程（对话框）调用；通过执行器的锁保护其状态字典，避免与调度线程竞争。
        defaulted=True 表示由系统默认（超时/关闭窗口未选择）触发，
        defaulted=False 表示用户主动操作，用于日志区分两种来源。
        """
        ex = self.executor
        if ex is None:
            return
        # R1/R5：按『真实漏跑日期』标记已触发并写历史，避免误判成今天（多日回溯关键）
        missed_date_iso = (task.get("_missed_date") or "").strip()
        missed_target = task.get("_missed_target")
        if missed_date_iso:
            date_key = missed_date_iso
            try:
                _md = datetime.strptime(missed_date_iso, "%Y-%m-%d").date()
            except ValueError:
                _md = datetime.now().date()
        else:
            _md = datetime.now().date()
            date_key = _md.isoformat()
        if isinstance(missed_target, datetime):
            ts_str = missed_target.strftime("%Y-%m-%d %H:%M:%S")
        else:
            ts_str = datetime.combine(_md, datetime.min.time()).strftime("%Y-%m-%d %H:%M:%S")
        with ex._lock:
            ex._triggered[f"{task.get('id')}:exec:{date_key}"] = True
            ex._pending_catchup.discard(task.get("id"))

        if not execute:
            self._log_event(task, "跳过", f"用户选择不补跑（错过窗口，原定 {date_key} {task.get('time', '')}）")
            # R5：所有跳过都写执行账本（带真实漏跑日期），事后可审计
            self._append_history(task.get("id"), "skip",
                                  f"用户选择不补跑（错过窗口，原定 {date_key} {task.get('time', '')}）",
                                  "catchup", ts=ts_str)
            self._refresh_list()
            return

        action = task.get("action", "启动")
        # 区分补跑来源：用户主动确认 vs 系统默认（超时未选择）
        if defaulted:
            confirm_label = "系统默认（超时未选择）"
        else:
            confirm_label = "用户确认"
        try:
            # 邮件通知：补跑执行开始时
            self._notify(task, "start", True, f"补跑·{confirm_label}")
            if action == "显示提醒":
                content = task.get("args", "") or task.get("name", "")
                messagebox.showinfo(f"提醒 - {task.get('name')}", content)
                self._log_event(task, "提醒", f"已显示提醒（补跑·{confirm_label}）")
            else:
                ex._execute_action(
                    action, task.get("path", "").strip(),
                    task.get("args", "").strip(), False,  # [已禁用] 第三参 hidden 已禁用（V1.0.41）
                    (task.get("workdir", "") or "").strip())
                self._log_event(task, "执行", f"补跑（{confirm_label}）")
            # 邮件通知：补跑执行完成后（成功）
            self._notify(task, "complete", True, f"补跑·{confirm_label}")
            # V1.0.19：记录运行历史（补跑成功，R5 带真实漏跑日期）
            self._append_history(task.get("id"), "success", f"补跑·{confirm_label}", "catchup", ts=ts_str)
        except Exception as e:
            self._log_event(task, "执行", f"失败: {e}")
            # V1.0.18：补跑失败同样弹窗提醒
            self._on_task_failed(task, str(e))
            # V1.0.19：记录运行历史（补跑失败，R5 带真实漏跑日期）
            self._append_history(task.get("id"), "fail", str(e), "catchup", ts=ts_str)
            # 邮件通知：补跑执行完成后（失败）
            self._notify(task, "complete", False, str(e))

        # 一次性任务补跑后自动禁用
        if task.get("repeat") == "once":
            self._call_on_ui(self._disable_task_by_id, task.get("id"))
        self._refresh_list()

    def _disable_task_by_id(self, tid):
        for t in self.tasks:
            if t.get("id") == tid:
                t["enabled"] = False
                break
        self._save_config()
        self._refresh_list()

    def _save_and_refresh(self):
        self._save_config()
        self._refresh_list()

    def _notify_warning(self, task: dict):
        """执行前警告（提前量由任务 warn_lead 决定），通过 root.after 切回主线程显示。"""
        action = task.get("action", "启动")
        prog = os.path.basename(task.get("path", "")) if task.get("path") else ""
        lead = int(task.get("warn_lead", 60))
        if prog:
            msg = f"任务『{task.get('name')}』将在 {lead} 秒后{action}：{prog}"
        else:
            msg = f"任务『{task.get('name')}』将在 {lead} 秒后{action}"
        self._log_event(task, "警告", f"将在 {lead} 秒后{action}")
        # 在线程安全的方式下调用 UI
        self._call_on_ui(lambda: self._show_warning_ui(msg))

    def _show_warning_ui(self, msg: str):
        """显示警告：优先使用托盘气泡，否则用自动消失的浮窗。"""
        if HAS_PYSTRAY and self.tray_icon is not None:
            try:
                self.tray_icon.notify(msg, f"{APP_NAME} 警告")
                return
            except Exception:
                pass
        self._show_toast(msg)

    def _show_toast(self, msg: str, title: str = ""):
        """右上角自动消失的浮窗提示。"""
        toast = tk.Toplevel(self.root)
        toast.title(title or f"{APP_NAME} 警告")
        toast.wm_attributes("-topmost", True)
        toast.resizable(False, False)
        frame = tk.Frame(toast, padx=12, pady=10, relief="raised", borderwidth=1)
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text=msg, wraplength=300, justify="left").pack(padx=4, pady=4)
        toast.update_idletasks()
        w = toast.winfo_width()
        h = toast.winfo_height()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        toast.geometry(f"+{sw - w - 20}+{sh - h - 60}")
        # 8 秒后自动关闭
        toast.after(8000, toast.destroy)

    def _show_help(self):
        help_text = (
            "使用说明：\n\n"
            "1. 点击「添加」创建新任务，设置名称、动作、时间、周期等。\n"
            "2. 动作可选：启动、停止、终止进程、显示提醒。\n"
            "   - 显示提醒 无需程序路径。\n"
            "   - 显示提醒 的「参数」作为提醒内容。\n"
            "3. 周期可选：仅一次（默认）、每 N 单位（分钟/小时/天/周/月，『天』可排除周末）、按星期重复（每天/工作日/周末）。分钟/小时为当天从『时间』起按固定周期重复；勾选『对齐整点』后改为从 00:00 对齐周期边界触发（如每 2 小时 -> 00:00/02:00/...），忽略『时间』的分钟偏移。\n"
            "4. 结束日期(可选)：超过该日期后任务不再执行（留空表示永久有效）。\n"
            "5. 通知段可配置「视为成功的退出码」白名单（默认 0）：批处理末行 ssh/robocopy 等返回的 255/1 也可列为正常，避免被误判失败；「防卡死超时」可防止程序挂死时永远收不到结束通知。\n"
            "6. 每个任务可配置「执行前警告」及提前量(秒)。\n"
            "7. 列表「下次执行」列显示该任务下一次运行时间，每 30 秒自动刷新。\n"
            "8. 右键任务可：启用/禁用、重命名、编辑、删除、复制、运行历史、立即执行、跳过下一次、立即执行并跳过。\n"
            "9. 单击第一列「复选框」可快速切换任务启用状态。\n"
            "10. 工具栏「暂停调度」可全局暂停/恢复所有调度（保留配置）。\n"
            "11. 配置自动保存到 config/scheduler_config.json；可「导入/导出配置」备份迁移；通过「文件 - 设置」可调整日志保留天数。\n"
            "12. 关闭主窗口后程序最小化到系统托盘继续运行；右键托盘图标选择「退出」彻底退出。\n"
            "13. 排除时间段 (可选)：勾选后，若任务的目标时间落在设定窗口内（支持跨午夜，如 22:00-06:00），当天自动跳过不执行。\n"
            "14. 执行日志按天滚动保存在 logs/YYMMDD.log（如 260726.log）；通过菜单「查看 - 执行日志」或工具栏「执行日志」按钮可查看，顶部下拉框切换日期、支持刷新与清空当天；旧日志超过「设置」中的保留天数（默认 90 天）会自动删除。\n"
            "15. 邮件通知（V1.0.11）：在「文件 - 设置 - 邮件通知设置」配置 SMTP 服务器/账号/发件人/默认收件人；编辑任务时勾选「任务执行时发邮件通知」并选择『执行开始时通知』与『执行完成后通知』，可单独填收件人（留空用默认）。指定任务在『执行时』与『完成后』会发邮件提醒；发送失败仅记日志，不影响任务执行。\n"
            "16. 运行历史（V1.0.19）：每次执行（调度/手动/补跑）自动记录成功/失败/跳过与原因，保存到 config/history.json（每任务最近 50 条）；卡片状态徽章下方显示「成功 N · 失败 M」统计，右键或「⋮」菜单选「运行历史…」可查看明细并清空。\n"
            "17. 批量操作（V1.0.19）：按住 Ctrl 点击可多选任务，Shift 点击可范围选择；选中多个任务后右键弹出「批量启用 / 批量禁用 / 批量删除」菜单。"
        )
        messagebox.showinfo("使用说明", help_text)

    def _show_about(self):
        messagebox.showinfo("关于", f"{APP_NAME} {APP_VERSION}\nWindows 定时计划任务工具\n")

    def _on_close(self):
        if HAS_PYSTRAY:
            self.root.withdraw()
            self._setup_tray()
        else:
            self._quit()

    def _start_ipc_listener(self):
        """后台监听本地端口，收到 SHOW 信号时将主窗口带回前台（单实例激活）。"""
        def _listen():
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
                    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    srv.bind(("127.0.0.1", IPC_PORT))
                    srv.listen(5)
                    srv.settimeout(1.0)
                    while not self._ipc_stop.is_set():
                        try:
                            conn, _ = srv.accept()
                        except TimeoutError:
                            continue
                        try:
                            data = conn.recv(32)
                            if data and b"SHOW" in data:
                                self._call_on_ui(self._bring_to_front)
                        except Exception:
                            pass
                        finally:
                            conn.close()
            except Exception:
                # 端口被占用等：激活信号不可用，单实例仍由互斥体保证
                pass

        threading.Thread(target=_listen, daemon=True).start()

    def _bring_to_front(self):
        """将主窗口从托盘/最小化状态恢复并置前（由 IPC 信号触发，主线程执行）。"""
        try:
            self.root.deiconify()
        except Exception:
            pass
        try:
            self.root.lift()
        except Exception:
            pass
        try:
            self.root.focus_force()
        except Exception:
            pass

    def _toggle_window_from_tray(self):
        """单击托盘图标：窗口已隐藏则显示并置前，否则收回托盘（主线程执行）。

        V1.0.56 修订 61：与右键菜单「显示主窗口」（纯显示）语义分离——
        单击是 toggle（显示/隐藏互换），右键菜单项只负责显示。
        """
        try:
            # Tk 正确方法是 state()（无 winfo_state——修订 63 实测踩坑：旧写法
            # 抛 AttributeError 被吞掉，也是单击无反应的元凶之一）。
            if self.root.state() == "withdrawn":
                self._bring_to_front()
            else:
                self.root.withdraw()
        except Exception:
            pass

    def _poll_tray_actions(self):
        """主线程轮询托盘队列并执行——绕开跨线程调 Tk 的 RuntimeError（修订 63）。

        托盘回调运行在 pystray 的 WM 后台线程，实测 `root.after()` 从该线程
        调用会抛 `RuntimeError: main thread is not in main loop` 并被静默吞掉。
        本方法由主线程 after(120ms) 驱动，安全地取出动作并执行。
        """
        while True:
            try:
                action = self._tray_queue.get_nowait()
            except queue.Empty:
                break
            try:
                if action == "toggle":
                    self._toggle_window_from_tray()
                elif action == "show":
                    self._bring_to_front()
                elif action == "quit":
                    self._quit()
            except Exception:
                pass
        self._tray_poll_after = self.root.after(120, self._poll_tray_actions)

    def _setup_tray(self):
        if self.tray_icon:
            return
        # 兜底：确保队列存在（正常路径由 _populate_app 建；极端情况关窗早于 populate）
        if not hasattr(self, "_tray_queue"):
            self._tray_queue = queue.Queue()
            self._tray_poll_after = self.root.after(120, self._poll_tray_actions)

        def on_icon_click(icon, item):
            # pystray 在 WM_LBUTTONUP 时调 Menu.__call__，它会找 default=True 项。
            # ⚠️ 此回调运行在托盘 WM 后台线程——**不能直接碰 Tk**（root.after 从
            # 非主线程调会抛 RuntimeError: main thread is not in main loop，被
            # _call_on_ui 的 except 静默吞掉 = 单击完全没反应，修订 63 实测踩坑）。
            # 改为投递到线程安全队列，主线程 _poll_tray_actions 轮询执行。
            self._tray_queue.put("toggle")

        def on_show(icon, item):
            self._tray_queue.put("show")

        def on_exit(icon, item):
            icon.stop()
            self._tray_queue.put("quit")

        # 隐藏的默认项：承接「单击图标 = toggle」。pystray 0.19.5 中
        # Menu.__call__ 只看 default=True（不看 visible），而右键菜单 __iter__
        # 会过滤 visible=False —— 因此它响应单击、却不出现在右键菜单里，
        # 让单击 toggle 与右键「显示主窗口」两种语义不冲突。
        icon_toggle_item = pystray.MenuItem(
            "切换显示/隐藏", on_icon_click, default=True, visible=False)
        menu = pystray.Menu(
            icon_toggle_item,
            pystray.MenuItem("显示主窗口", on_show),
            pystray.MenuItem("退出", on_exit),
        )
        image = self._create_tray_image()
        self.tray_icon = pystray.Icon(APP_NAME, image, f"{APP_NAME} 运行中", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    @staticmethod
    def _create_tray_image():
        """托盘图标：优先使用 WinTask.ico，加载失败则回退内置蓝圆。

        修订 68（V1.0.62）：ICO 是 PNG 压缩多帧，PIL 的 Image.open() 默认
        取最大帧（256）再 resize 到 64 会两次缩放糊掉。改为直接取 64 帧
        （该帧已是清晰的简化沙漏），不经 256 中转。
        """
        try:
            ico = _resource_path("WinTask.ico")
            if os.path.exists(ico) and Image is not None:
                img = Image.open(ico)
                try:
                    # 直接取 64×64 帧（修订 68 的简化沙漏，小尺寸清晰）
                    frame = img.ico.getimage((64, 64)).convert("RGBA")
                    return frame
                except Exception:
                    # 老 ICO 无 64 帧时回退到整体缩放
                    return img.convert("RGBA").resize((64, 64), Image.LANCZOS)
        except Exception:
            pass
        width = 64
        height = 64
        image = Image.new("RGBA", (width, height), (255, 255, 255, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((4, 4, width - 4, height - 4), fill="#1890ff")
        draw.text((width // 2, height // 2), "S", fill="white", anchor="mm")
        return image

    def _quit(self):
        if getattr(self, "_ipc_stop", None):
            self._ipc_stop.set()
        if self.executor:
            self.executor.stop()
        if self.tray_icon:
            self.tray_icon.stop()
        # P0-3：退出前把累积的运行历史刷盘，避免丢失最近 15 秒内的记录
        try:
            self._flush_history()
        except Exception:
            pass
        # 构建修订 12：记录程序优雅退出（含运行时长与任务基线，便于运维追溯）
        try:
            _rt = getattr(self, "_start_time", None)
            _dur = _log_format_seconds((datetime.now() - _rt).total_seconds()) if _rt else None
            self.logger.shutdown(
                runtime=_dur,
                reason="托盘菜单退出",  # 修订 70：标注退出方式
                tasks=len(self.tasks),
                enabled=sum(1 for t in self.tasks if t.get("enabled", True)),
            )
            self._exit_logged = True  # 修订 70：告知 main() 兜底无需重复写
        except Exception:
            pass
        self.root.destroy()
        sys.exit(0)

    def run(self):
        self.root.mainloop()




class HostIdSettingsDialog(ThemedDialog):
    """主机标识设置对话框（构建修订 14）。

    让用户设置「主机标识」用于邮件通知的主题前缀与正文来源块，并展示只读的
    自动采集信息（当前解析标识 / 生效来源 / 计算机名 / IPv4 / 系统 / 版本）。当
    环境变量 ``WINTASK_HOST_ID`` 生效时给出警示并禁用输入框（以环境为准）。

    ``host_in_subject`` / ``host_in_body`` 两个开关控制邮件注入，并实时预览主题与正文。
    确定后把 ``host_id`` / ``host_note`` / ``email.host_in_subject`` / ``email.host_in_body``
    写回传入的 settings dict（由主程序负责落盘）。
    """

    def __init__(self, parent, settings, palette=None):
        super().__init__(parent)
        self._ui_pal = palette if palette is not None else dict(UI)
        self.title("主机标识设置")
        self.transient(parent)
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.resizable(False, False)
        self.settings = settings if isinstance(settings, dict) else {}
        email = self.settings.get("email") if isinstance(self.settings.get("email"), dict) else {}

        self.env_override = bool(os.environ.get(HOST_ID_ENV, "").strip())
        try:
            self._ip = local_ip_for(
                email.get("smtp_host") or "", int(email.get("port", 25) or 25))
        except Exception:
            self._ip = ""

        self.host_id_var = tk.StringVar(value=self.settings.get("host_id", "") or "")
        self.host_note_var = tk.StringVar(value=self.settings.get("host_note", "") or "")
        self.subject_var = tk.BooleanVar(value=bool(email.get("host_in_subject", True)))
        self.body_var = tk.BooleanVar(value=bool(email.get("host_in_body", True)))

        self._build()
        self.update_idletasks()
        self._center_on_parent(parent)
        self._bind_dialog_dismiss(parent)
        self.focus_set()

    # ---------- 布局 ----------
    def _build(self):
        header = tk.Frame(self, bg=self._ui("surface"))
        header.pack(fill="x", side="top")
        inner = tk.Frame(header, bg=self._ui("surface"))
        inner.pack(fill="x", padx=20, pady=(14, 12))
        IconCanvas(inner, "settings", size=20, color=self._ui("accent2")).pack(side="left")
        tbox = tk.Frame(inner, bg=self._ui("surface"))
        tbox.pack(side="left", padx=(10, 0), fill="x", expand=True)
        tk.Label(tbox, text="主机标识设置", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_TITLE, "bold")).pack(anchor="w")
        tk.Label(tbox, text="用于区分多台机器发出的邮件通知",
                 bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_BODY)).pack(anchor="w", pady=(2, 0))
        close = IconCanvas(inner, "close", size=16, color=self._ui("text_sub"))
        close.pack(side="right")
        close.bind("<Button-1>", lambda e: self._request_close())
        close.bind("<Enter>", lambda e: close.set_color(self._ui("text")))
        close.bind("<Leave>", lambda e: close.set_color(self._ui("text_sub")))
        tk.Frame(header, height=1, bg=self._ui("border")).pack(side="bottom", fill="x")

        body = tk.Frame(self, bg=self._ui("surface"))
        body.pack(fill="both", expand=True, padx=20, pady=(10, 6))

        # 环境变量覆盖警示
        if self.env_override:
            warn = tk.Frame(body, bg=self._ui("subtle"))
            warn.pack(fill="x", pady=(0, 10))
            w = tk.Frame(warn, bg=self._ui("subtle"))
            w.pack(fill="x", padx=10, pady=8)
            IconCanvas(w, "warning", size=14, color="#b8860b").pack(side="left")
            tk.Label(w,
                     text=(f"环境变量 WINTASK_HOST_ID={self.env_override} 已生效，"
                           f"输入框被禁用，标识以环境变量为准。"),
                     bg=self._ui("subtle"), fg=self._ui("text"), font=(UI_FONT, FS_BODY),
                     anchor="w", justify="left", wraplength=420).pack(
                         side="left", padx=(6, 0))

        self._form_row(
            body, "主机标识",
            "留空则自动使用计算机名；若设置环境变量则不可编辑",
            self.host_id_var, disabled=self.env_override)
        self._form_row(
            body, "备注 / 位置",
            "可填写机房的物理位置或用途，会显示在邮件正文来源块",
            self.host_note_var, disabled=False)

        # 自动采集（只读）
        self._band(body, "自动采集（只读）")
        info = tk.Frame(body, bg=self._ui("surface"))
        info.pack(fill="x", pady=(0, 6))
        info.columnconfigure(0, minsize=92, weight=0)
        info.columnconfigure(1, weight=1)
        source = ("环境变量" if self.env_override
                  else ("配置文件" if (self.host_id_var.get() or "").strip()
                        else "真实主机名(兜底)"))
        try:
            hostname = socket.gethostname() or "—"
        except Exception:
            hostname = "—"
        try:
            sysname = platform.system() or "—"
        except Exception:
            sysname = "—"
        rows = (
            ("当前标识", self._current_label()),
            ("生效来源", source),
            ("计算机名", hostname),
            ("IPv4", self._ip or "（无法获取）"),
            ("系统", sysname),
            ("版本", APP_VERSION),
        )
        for i, (k, v) in enumerate(rows):
            tk.Label(info, text=k, bg=self._ui("surface"), fg=self._ui("text_sub"),
                     font=(UI_FONT, FS_BODY), anchor="w").grid(
                         row=i, column=0, sticky="w", pady=2)
            tk.Label(info, text=v, bg=self._ui("surface"), fg=self._ui("text"),
                     font=("Consolas", 9), anchor="w", justify="left",
                     wraplength=360).grid(row=i, column=1, sticky="w", pady=2)

        # 邮件注入开关
        self._band(body, "邮件注入")
        tg = tk.Frame(body, bg=self._ui("surface"))
        tg.pack(fill="x", pady=(0, 6))
        r1 = tk.Frame(tg, bg=self._ui("surface"))
        r1.pack(fill="x", pady=3)
        tk.Label(r1, text="邮件主题加标识前缀", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY), anchor="w").pack(side="left")
        ToggleSwitch(r1, self.subject_var, palette=self._ui_pal,
                     command=self._refresh_preview).pack(side="right")
        r2 = tk.Frame(tg, bg=self._ui("surface"))
        r2.pack(fill="x", pady=3)
        tk.Label(r2, text="邮件正文加来源块", bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY), anchor="w").pack(side="left")
        ToggleSwitch(r2, self.body_var, palette=self._ui_pal,
                     command=self._refresh_preview).pack(side="right")
        # 输入变化时同步刷新预览
        self.host_id_var.trace_add("write", lambda *a: self._refresh_preview())
        self.host_note_var.trace_add("write", lambda *a: self._refresh_preview())

        # 实时预览
        self._band(body, "实时预览")
        self.subject_preview = tk.Label(
            body, text="", bg=self._ui("subtle"), fg=self._ui("text"),
            font=("Consolas", 9), anchor="w", justify="left", wraplength=440)
        self.subject_preview.pack(fill="x", pady=(0, 4))
        self.body_preview = tk.Text(
            body, height=7, bg=self._ui("subtle"), fg=self._ui("text"),
            font=("Consolas", 9), relief="flat", bd=0, state="disabled", wrap="word")
        self.body_preview.pack(fill="x", pady=(0, 6))
        self._refresh_preview()

        # 底部按钮
        footer = tk.Frame(self, bg=self._ui("bg"))
        footer.pack(fill="x", side="bottom")
        tk.Frame(footer, height=1, bg=self._ui("border")).pack(fill="x", side="top")
        btns = tk.Frame(footer, bg=self._ui("bg"))
        btns.pack(side="right", padx=20, pady=13)
        RoundedButton(btns, "取消", variant="ghost", width=84, height=32, font_size=FS_BODY,
                      palette=self._ui_pal, command=self._request_close).pack(
                          side="left", padx=(0, 10))
        RoundedButton(btns, "确定", variant="primary", width=104, height=32, font_size=FS_BODY,
                      palette=self._ui_pal, command=self._ok).pack(side="left")

    def _band(self, parent, label):
        b = tk.Frame(parent, bg=self._ui("subtle"))
        b.pack(fill="x", pady=(10, 4))
        tk.Label(b, text=label, bg=self._ui("subtle"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY, "bold")).pack(side="left", padx=10, pady=4)
        return b

    def _form_row(self, parent, label, hint, var, disabled=False):
        f = tk.Frame(parent, bg=self._ui("surface"))
        f.pack(fill="x", pady=(4, 2))
        tk.Label(f, text=label, bg=self._ui("surface"), fg=self._ui("text"),
                 font=(UI_FONT, FS_BODY, "bold"), anchor="w").pack(anchor="w")
        tk.Label(f, text=hint, bg=self._ui("surface"), fg=self._ui("text_sub"),
                 font=(UI_FONT, FS_HINT), anchor="w").pack(anchor="w", pady=(1, 2))
        ent = tk.Entry(f, textvariable=var, width=46)
        if disabled:
            ent.config(state="disabled")
        ent.pack(anchor="w", fill="x")

    # ---------- 取值 / 预览 ----------
    def _current_label(self):
        env = os.environ.get(HOST_ID_ENV, "").strip()
        if env:
            return env
        cfg = (self.host_id_var.get() or "").strip()
        if cfg:
            return cfg
        try:
            name = socket.gethostname().strip()
        except Exception:
            name = ""
        return name or HOST_ID_FALLBACK

    def _refresh_preview(self):
        hi = {
            "label": self._current_label(),
            "host": socket.gethostname() or "",
            "ip": self._ip,
            "note": self.host_note_var.get().strip(),
            "in_subject": bool(self.subject_var.get()),
            "in_body": bool(self.body_var.get()),
        }
        sample = {"name": "示例任务", "action": "备份数据库"}
        try:
            subject, body = EmailNotifier.build_message(
                sample, "complete", True, "（示例详情）", hi)
        except Exception:
            subject, body = "（预览生成失败）", ""
        try:
            self.subject_preview.config(text="主题：" + subject)
            self.body_preview.config(state="normal")
            self.body_preview.delete("1.0", "end")
            self.body_preview.insert("1.0", body)
            self.body_preview.config(state="disabled")
        except Exception:
            pass

    # ---------- 落盘 ----------
    def _ok(self):
        self.settings["host_id"] = self.host_id_var.get().strip()
        self.settings["host_note"] = self.host_note_var.get().strip()
        email = self.settings.get("email")
        if not isinstance(email, dict):
            email = {}
            self.settings["email"] = email
        email["host_in_subject"] = bool(self.subject_var.get())
        email["host_in_body"] = bool(self.body_var.get())
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()



def _log_session_end(app, reason: str) -> None:
    """会话结束兜底日志（修订 70）——补上"退出日志缺失"的缺口。

    背景：只有托盘菜单「退出」→ `_quit()` 会写 shutdown。若程序因主循环异常、
    `root.destroy()` 被外部调用、未走 `_quit()` 的 `sys.exit` 等路径结束，就只有
    启动日志、没有退出日志，无法从日志判断这次运行是否正常结束。

    策略：在 `main()` 的 finally 一律调用本函数；若 `_quit()` 已写过完整退出日志
    （app._exit_logged 为真）则跳过，避免重复；否则补一条带退出原因的 shutdown。
    强杀（taskkill /F、断电）任何用户态代码都来不及跑，不在可覆盖范围内。

    绝不抛异常：日志兜底不能影响正常退出流程。
    """
    try:
        if app is not None and getattr(app, "_exit_logged", False):
            return
        AppLogger(LOG_DIR).shutdown(reason=reason)
    except Exception:
        pass


def main():
    # V1.0.10：单实例互斥。第二实例激活已有窗口后自动退出，确保只有一个实例运行。
    # V1.0.18：try/finally 保证无论正常退出还是异常都能释放互斥体。
    is_first, _ = create_single_instance_mutex()
    if not is_first:
        # 构建修订 12：记录第二实例被单实例约束拦截（运维可追溯「为何程序没起来」）
        try:
            AppLogger(LOG_DIR).info("App", "检测到已运行实例，激活已有窗口并退出（单实例约束）")
        except Exception:
            pass
        activate_existing_instance()
        sys.exit(0)
    app = None
    exit_reason = "主循环正常结束"
    try:
        app = SchedulerApp()
        app.run()
    except SystemExit as e:
        # 修订 70：sys.exit 走这里（_quit 已在自身写过 shutdown，兜底函数会去重）
        exit_reason = f"sys.exit(code={e.code})"
        raise
    except KeyboardInterrupt:
        exit_reason = "用户中断(Ctrl+C)"
        raise
    except Exception as e:
        # 构建修订 12：未捕获异常也落日志，便于事后排查崩溃（不吞异常，仍向上抛出）
        exit_reason = f"未捕获异常: {type(e).__name__}: {e}"
        try:
            AppLogger(LOG_DIR).error("App", f"未捕获异常导致程序终止: {e}")
        except Exception:
            pass
        raise
    finally:
        # 修订 70：无论正常/异常/SystemExit 退出，都保证有一条会话结束日志
        _log_session_end(app, exit_reason)
        release_single_instance_mutex()


if __name__ == "__main__":
    main()
