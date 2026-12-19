"""WinTask 后台调度执行线程（V1.0.24 从 task_scheduler.py 拆分）。

TaskExecutor 只负责：按调度内核（scheduler_core）判定到点触发、执行动作、发通知、
写运行历史。所有读任务配置来自 get_tasks_callback（由主线程提供深拷贝快照，P0-2），
所有写回配置（一次性禁用、Skip Once 清理）通过回调在主线程完成，避免跨线程共享状态。
"""

import locale
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta

import scheduler_core as scheduler_core
from notifier import format_exit_code


def decode_child_output(raw: bytes) -> str:
    """解码被启动程序的输出（构建修订 37）。

    背景（真实缺陷）：cmd / PowerShell 在中文 Windows 上按 **OEM 代码页（GBK）** 输出，
    而捕获文件此前统一按 UTF-8 读取，于是「错误: 不支持输入重新定向，立即退出此进程。」
    这类中文提示落地成 ``����``——用户即便把 ``{stdout}`` 写进完成邮件模板也读不懂。

    策略：先严格 UTF-8（现代程序重定向后多为 UTF-8），失败再回退系统 ANSI/OEM
    代码页（中文 Windows = cp936/GBK），全部失败才用 UTF-8 ``replace`` 兜底；
    任何情况下都不抛异常（输出只是诊断信息，不能反过来打断任务流程）。
    """
    if not raw:
        return ""
    encodings = ["utf-8"]
    try:
        encodings.append(locale.getencoding())   # Windows: ANSI 代码页；中文系统为 cp936
    except Exception:
        pass
    for name in ("mbcs", "gbk"):
        if name not in encodings:
            encodings.append(name)
    for enc in encodings:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def last_meaningful_line(text: str, limit: int = 160) -> str:
    """取输出里最后一行非空文本（失败原因通常就在这里），并按 limit 截断。"""
    for line in reversed((text or "").splitlines()):
        line = line.strip()
        if line:
            return line[:limit]
    return ""


def _parse_success_codes(raw) -> list:
    """把任务里的『视为成功的退出码』字符串解析为整数列表（方案A/D，V1.0.42）。

    支持逗号/分号/空白分隔，容错非法项；空或解析失败回退为 ``[0]``。
    例：``"0,255"`` -> ``[0, 255]``；``"0"`` -> ``[0]``；``"0,0xC000013A"`` -> ``[0, 3221225786]``。
    """
    if not raw:
        return [0]
    codes = []
    for part in re.split(r"[,\s;]+", str(raw).strip()):
        part = part.strip()
        if not part:
            continue
        try:
            codes.append(int(part))
            continue
        except ValueError:
            pass
        # 仅允许 0x/0X 前缀的十六进制（如 0xC000013A）；其余字母串视为非法丢弃，
        # 不能把 "abc" 之类当十六进制解析（否则会被误读为 2748）。
        low = part.lower()
        if low.startswith("0x"):
            try:
                codes.append(int(part, 16))
                continue
            except ValueError:
                pass
    return codes or [0]


class TaskExecutor(threading.Thread):
    """后台调度执行线程。"""

    DEFAULT_WARN_LEAD = 60  # 默认执行前警告提前量（秒），可被每个任务的 warn_lead 覆盖

    def __init__(self, get_tasks_callback, on_warning=None, on_reminder=None, on_executed=None, on_skip=None, on_log=None, on_catchup=None, on_notify=None, on_fail=None, on_history=None, backlog_days=7, history_lookup=None):
        super().__init__(daemon=True)
        self.get_tasks = get_tasks_callback
        self.on_warning = on_warning  # 警告回调，参数为 task 字典
        self.on_reminder = on_reminder  # 提醒回调（显示提醒动作），参数为 task 字典
        self.on_executed = on_executed  # 执行完成回调（一次性任务执行后禁用），参数为 task 字典
        self.on_skip = on_skip  # 跳过回调（Skip Once 消费后回写配置），参数为 (tid, cleaned_skip_dates)
        self.on_log = on_log  # 日志回调，参数为 (task, level, message)
        self.on_catchup = on_catchup  # 错过窗口回调（启动后发现漏跑任务），参数为任务列表
        self.on_notify = on_notify  # 邮件通知回调，参数为 (task, stage, success, detail)
        self.on_fail = on_fail  # 执行失败回调（V1.0.18），参数为 (task, detail)，用于失败弹窗/气泡
        self.on_history = on_history  # 运行历史回调（V1.0.19），参数为 (task, result, detail, source)
        self._running = True
        self._lock = threading.Lock()
        self._suspended = False  # 全局暂停调度开关
        # 记录已触发的事件，key 区分警告与执行，并绑定日期避免跨天重复
        self._triggered: dict[str, bool] = {}
        self._pending_catchup: set = set()  # 已检测到漏跑、等待用户决定的任务 id
        self._startup_done = False  # 是否已做过启动后的漏跑检测
        # R1：回溯补跑天数（默认 7）与对账回调（App 用执行账本实现 (tid, date) -> bool）
        self._backlog_days = max(1, int(backlog_days))
        self._history_lookup = history_lookup
        self._last_day_key = None  # 日切换标记，用于每日 0 点重扫漏跑
        # P2-4：记录本执行器启动的子进程 PID（exe 基名 -> PID 列表），
        #       用于『停止/终止进程』时按 PID 精确终止，而非 taskkill /IM 通杀同名进程。
        self._launched: dict[str, list[int]] = {}
        self._launched_lock = threading.Lock()

    def _fire(self, task: dict, action: str, path: str, repeat: str):
        """执行一次任务动作，含邮件通知（开始/完成）、日志与一次性禁用。"""
        args = task.get("args", "").strip()
        hidden = False  # [已禁用] 隐藏窗口运行功能（V1.0.41 注释禁用）, 永远以可见方式启动
        # 构建修订 13：每任务可选「工作目录」；留空则用被启动程序自身所在目录
        workdir = (task.get("workdir", "") or "").strip()
        # 邮件通知：执行开始时
        if self.on_notify and task.get("notify_email") and task.get("notify_on_start", True):
            self.on_notify(task, "start", True, "")
        try:
            proc = None  # 仅「启动」动作持有 Popen 对象，供完成监听线程等待
            if action == "显示提醒":
                if self.on_reminder:
                    self.on_reminder(task)
                if self.on_log:
                    self.on_log(task, "提醒",
                                f"已显示提醒 (内容: {(task.get('args', '') or task.get('name', ''))[:50]})")
            else:
                # 输出捕获仅在「启动 + 等待运行结束」时启用（避免管道缓冲死锁，且
                # 仅等待场景才需要读输出尾部）；其余场景不创建捕获文件。
                capture = (bool(task.get("capture_output", False))
                           and action == "启动"
                           and bool(task.get("wait_for_exit", True)))
                ok, detail, proc = self._execute_action(
                    action, path, args, hidden, workdir, capture=capture)
                if self.on_log:
                    self.on_log(task, "执行", f"{action} 路径={path} | {detail}")
                # 一次性任务执行后自动禁用
                if repeat == "once" and self.on_executed:
                    self.on_executed(task)
            # 『启动』且开启『等待程序运行结束再通知』：完成通知/历史交给独立监听线程，
            # 绝对不能在调度主循环里直接 proc.wait()（会卡死每秒轮询）。监听线程拿到
            # 退出码/耗时/输出尾部后，再按触发条件发信、写运行历史、弹失败气泡。
            if action == "启动" and proc is not None and task.get("wait_for_exit", True):
                self._spawn_completion_watcher(task, proc)
                return
            # 旧行为（含 wait_for_exit=False 的启动、及其它动作）：立即发完成邮件 + 写历史
            if self.on_notify and task.get("notify_email") and task.get("notify_on_complete", True):
                self.on_notify(task, "complete", True, "")
            # V1.0.19：记录运行历史（调度执行成功）
            if self.on_history:
                self.on_history(task, "success", "", "schedule")
        except Exception as e:
            if self.on_log:
                self.on_log(task, "执行", f"{action} 路径={path} | 失败: {e}")
            # V1.0.18：执行失败弹窗/托盘气泡通知（无论是否开启邮件）
            if self.on_fail:
                self.on_fail(task, str(e))
            # V1.0.19：记录运行历史（调度执行失败）
            if self.on_history:
                self.on_history(task, "fail", str(e), "schedule")
            # 邮件通知：执行完成后（失败）
            if self.on_notify and task.get("notify_email") and task.get("notify_on_complete", True):
                self.on_notify(task, "complete", False, str(e))
            print(f"[调度异常] {task.get('name')}: {e}")

    def suspend(self):
        with self._lock:
            self._suspended = True

    def resume(self):
        with self._lock:
            self._suspended = False

    def is_suspended(self) -> bool:
        with self._lock:
            return self._suspended

    def stop(self):
        with self._lock:
            self._running = False

    def running(self) -> bool:
        with self._lock:
            return self._running

    # ---- 调度内核静态代理（V1.0.24 拆分后保留既有调用面，便于测试打桩与向后兼容）----
    # 这些原属于本类的纯函数已迁至 scheduler_core；此处做转发，使
    #   TaskExecutor._subday_period / _interval_day_matches / _is_missed
    # 仍可作为类方法被调用、被静态打桩（测试依赖此面）。
    @staticmethod
    def _subday_period(task):
        return scheduler_core._subday_period(task)

    @staticmethod
    def _interval_day_matches(task, d):
        return scheduler_core._interval_day_matches(task, d)

    @staticmethod
    def _is_missed(task, now):
        return scheduler_core._is_missed(task, now)

    @staticmethod
    def _collect_backlog(tasks, now, backlog_days=7):
        return scheduler_core.collect_backlog(tasks, now, backlog_days)

    def _scan_backlog(self, tasks, now):
        """回溯扫描漏跑候选并对账（R1）：

        - 调 collect_backlog 取最近 N 天日级任务的『时间已错过』候选；
        - 用 history_lookup 对账：该日已有执行/跳过记录则标记已触发、不再弹窗
          （同时防重复跑与重复弹窗）；
        - 仅『真漏跑』进入 _pending_catchup 并回调 on_catchup 弹窗。
        """
        if self.on_catchup is None:
            return  # 无 UI（测试/无头）时不扫描，避免污染 _pending_catchup
        try:
            candidates = self._collect_backlog(tasks, now, self._backlog_days)
        except Exception:
            candidates = []
        true_misses = []
        for c in candidates:
            task = c.get("task") or {}
            tid = task.get("id")
            if tid is None:
                continue
            d = c.get("date")
            dk = d.isoformat() if hasattr(d, "isoformat") else ""
            if self._history_lookup is not None and d is not None and self._history_lookup(tid, d):
                # 该日已处理（执行账本对账）：标记已触发防重复跑，不再弹窗
                with self._lock:
                    if dk:
                        self._triggered.setdefault(f"{tid}:exec:{dk}", True)
                    self._pending_catchup.discard(tid)
                continue
            with self._lock:
                self._pending_catchup.add(tid)
            true_misses.append(c)
        if true_misses and self.on_catchup is not None:
            self.on_catchup(true_misses)

    def run(self):
        while self.running():
            now = datetime.now()
            today = now.date()
            date_key = today.isoformat()

            # 清理非当天的历史触发记录，避免无限增长
            stale = [k for k in self._triggered if not k.endswith(date_key)]
            for k in stale:
                del self._triggered[k]

            # 全局暂停调度：跳过执行与警告，但保留配置
            if self.is_suspended():
                time.sleep(1)
                continue

            tasks = self.get_tasks()

            # 清理已过期（小于今天）的跳过日期，避免标记永久残留
            # P0-2：tasks 已是深拷贝快照，不在后台线程改动真实 self.tasks，
            #       仅将清理后的 skip_dates 通过回调回写主线程配置。
            for task in tasks:
                skip_dates = task.get("skip_dates", [])
                if not isinstance(skip_dates, list):
                    skip_dates = []
                cleaned = [d for d in skip_dates if isinstance(d, str) and d >= date_key]
                if cleaned != skip_dates and self.on_skip:
                    self.on_skip(task.get("id"), cleaned)

            # R1：启动后首轮 + 每日 0 点回溯扫描漏跑任务。
            # 仅当 on_catchup 已接线（真实 App）才扫描；测试侧 on_catchup=None 时
            # 跳过，避免往 _pending_catchup 注入任务干扰正常调度。
            if not self._startup_done:
                self._startup_done = True
                self._last_day_key = date_key
                if self.on_catchup is not None:
                    self._scan_backlog(tasks, now)
            elif (self._last_day_key != date_key
                  and not self._pending_catchup
                  and self.on_catchup is not None):
                self._last_day_key = date_key
                self._scan_backlog(tasks, now)

            for task in tasks:
                if not task.get("enabled", False):
                    continue

                action = task.get("action", "启动")
                # 需要程序/进程路径的动作
                if action in ("启动", "停止", "终止进程"):
                    path = task.get("path", "").strip()
                    # P0-3：路径可达性回退到 PATH（shutil.which），避免用户输入
                    # notepad.exe 这类『在 PATH 但非绝对磁盘路径』的命令被永久静默跳过。
                    if not path or not (os.path.exists(path) or shutil.which(path)):
                        continue
                else:
                    path = ""

                tid = task.get("id")
                repeat = task.get("repeat", "once")
                time_str = task.get("time", "").strip()
                parsed = scheduler_core._parse_time(time_str)
                if parsed is None:
                    continue
                hh, mm = parsed

                # 『每 N 分钟/小时』：全天按固定周期重复触发（独立于逐日模型）
                # V1.0.18：勾选『对齐整点』时以当天 00:00 为锚点对齐周期边界，
                # 忽略『时间』的分钟偏移（如每 2 小时 -> 00:00/02:00/.../22:00）。
                subday = scheduler_core._subday_period(task) if repeat == "interval" else None
                if subday is not None:
                    skip_dates = task.get("skip_dates", [])
                    if not isinstance(skip_dates, list):
                        skip_dates = []
                    if date_key in skip_dates:
                        continue
                    if tid in self._pending_catchup:
                        continue
                    if task.get("align", False):
                        fire_time = scheduler_core._aligned_time(now, subday, future=False)
                        if not scheduler_core._in_exclude_window(fire_time, task):
                            fk = f"{tid}:exec:{fire_time.strftime('%H%M%S')}:{date_key}"
                            if fk not in self._triggered and now >= fire_time:
                                self._triggered[fk] = True
                                self._fire(task, action, path, repeat)
                    else:
                        start_str = task.get("start_date", date_key)
                        try:
                            sd = datetime.strptime(start_str, "%Y-%m-%d").date()
                        except ValueError:
                            sd = today
                        if today >= sd:
                            anchor = datetime(sd.year, sd.month, sd.day, hh, mm)
                            if now >= anchor:
                                period_s = subday.total_seconds()
                                k = int((now - anchor).total_seconds() // period_s)
                                fire_time = anchor + timedelta(seconds=k * period_s)
                                if (fire_time.date() == today
                                        and not scheduler_core._in_exclude_window(fire_time, task)):
                                    fk = f"{tid}:exec:{fire_time.strftime('%H%M%S')}:{date_key}"
                                    if fk not in self._triggered and now >= fire_time:
                                        self._triggered[fk] = True
                                        self._fire(task, action, path, repeat)
                    continue

                # 日级（weekly / interval-天/周/月 / once）：统一判定
                # V1.0.24（P1）：复用 scheduler_core.is_due_now，避免与 compute_next_scheduled 双份逻辑
                due, target = scheduler_core.is_due_now(task, now)
                if not due:
                    continue

                # 漏跑任务正在等待用户决定（补跑对话框），本轮不触发，由对话框结果处理
                if tid in self._pending_catchup:
                    continue

                # 执行前 warn_lead 秒发出该任务专属警告（每个任务可配置提前量）
                warn_lead = int(task.get("warn_lead", self.DEFAULT_WARN_LEAD))
                if task.get("warning", True) and warn_lead > 0:
                    warn_key = f"{tid}:warn:{date_key}"
                    if (warn_key not in self._triggered
                            and now >= target - timedelta(seconds=warn_lead)
                            and now < target):
                        self._triggered[warn_key] = True
                        if self.on_warning:
                            self.on_warning(task)
                        if self.on_log:
                            self.on_log(task, "警告", f"执行前提醒（提前 {warn_lead}s）")

                # 到点执行
                exec_key = f"{tid}:exec:{date_key}"
                if exec_key not in self._triggered and now >= target:
                    self._triggered[exec_key] = True
                    self._fire(task, action, path, repeat)

            # 每秒检查一次
            time.sleep(1)

    @staticmethod
    def _resolve_workdir(path: str, workdir: str = ""):
        """决定被启动程序的**工作目录**（V1.0.27 构建修订 13）。

        背景（真实缺陷）：`subprocess.Popen` 不传 `cwd` 时，子进程继承本程序自身的
        工作目录（双击启动时即 EXE 所在目录）。于是批处理里
        `SET "OUTPUT_DIR=.\\BK80wood"` 这类**相对路径**会被写到 WinTask 目录，
        而不是脚本自己所在的目录——与用户手动双击该脚本的行为不一致。

        规则（用户意图优先，其次模拟双击）：
          1) 任务显式配置了 workdir 且该目录存在 -> 用它；
          2) 否则 path 是带目录的路径且目录存在 -> 用 path 所在目录（等价双击该文件）；
          3) 其余（裸命令名 / 路径无目录）-> 返回 None，即继承本程序工作目录。
        """
        wd = (workdir or "").strip().strip('"')
        if wd and os.path.isdir(wd):
            return wd
        p = (path or "").strip().strip('"')
        d = os.path.dirname(p)
        if d and os.path.isdir(d):
            return d
        return None

    def _start_program(self, path: str, args: str, hidden: bool, workdir: str = "",
                       capture: bool = False, capture_path: str | None = None):
        """启动程序，返回 Popen 对象（构建修订 33 / 方案A）。

        - 返回整对象而非 PID，使完成监听线程能 ``proc.wait()`` 等待真正退出。
        - ``capture=True`` 时把子进程 stdout/stderr 重定向到临时文件（而非管道），
          规避管道缓冲满导致的死锁；文件路径挂在 ``proc._capture_file`` 上供监听线程读取。
        """
        cmd = [path]
        if args:
            cmd.extend(args.split())
        startupinfo = None
        # [已禁用] 隐藏窗口运行功能（V1.0.41 注释禁用）——即便传入 hidden=True 也不再隐藏窗口
        # if hidden and sys.platform == "win32":
        #     startupinfo = subprocess.STARTUPINFO()
        #     startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        #     startupinfo.wShowWindow = 0  # SW_HIDE
        # 构建修订 13：显式指定工作目录，避免子进程继承本程序目录，
        # 使被启动程序里的相对路径（.\xxx）落在**它自己所在目录**（= 双击时的行为）。
        cwd = self._resolve_workdir(path, workdir)
        # 输出捕获：重定向到文件，避免管道缓冲死锁
        out_fh = None
        cap_file = capture_path
        if capture:
            if not cap_file:
                cap_file = tempfile.NamedTemporaryFile(
                    prefix="wsout_", suffix=".log", delete=False).name
            # 构建修订 37：二进制写入。子进程写的是**原始字节**（中文 Windows 上
            # 多为 GBK），此前用文本模式 + UTF-8 打开掩盖了真实编码，读取端再按
            # UTF-8 解就成了乱码。改成 bytes 落盘、读取时统一走 decode_child_output。
            out_fh = open(cap_file, "wb")
        try:
            if cwd:
                proc = subprocess.Popen(cmd, startupinfo=startupinfo, shell=False, cwd=cwd,
                                        stdout=out_fh, stderr=out_fh)
            else:
                proc = subprocess.Popen(cmd, startupinfo=startupinfo, shell=False,
                                        stdout=out_fh, stderr=out_fh)
        finally:
            if out_fh is not None:
                out_fh.close()  # 子进程已 dup 句柄，父进程副本可关
        if cap_file:
            try:
                proc._capture_file = cap_file  # type: ignore[attr-defined]
            except Exception:
                pass
        # P2-4：记录本执行器启动的子进程 PID，供『停止/终止进程』精确终止
        exe = os.path.basename(path)
        with self._launched_lock:
            self._launched.setdefault(exe, []).append(proc.pid)
        return proc

    def _stop_program(self, path: str):
        """P2-4：仅终止『本执行器启动的』同名进程（按记录的 PID），
        不再用 taskkill /IM 通杀系统里所有同名进程（会误杀用户其它窗口）。

        返回 (killed: bool, detail: str)：
          - 命中并终止 -> (True, "已终止 N 个本程序启动的 <exe> 进程 (PID: ...)")
          - 注册表无该 exe（非本程序启动）-> (False, "未找到本程序启动的 <exe>，未执行通杀")
        """
        exe = os.path.basename(path)
        with self._launched_lock:
            live = [p for p in self._launched.get(exe, []) if self._pid_alive(p)]
            # 剔除已退出/不存在的 PID，避免注册表膨胀与 PID 复用风险
            self._launched[exe] = [p for p in self._launched.get(exe, []) if self._pid_alive(p)]
            if not self._launched.get(exe):
                self._launched.pop(exe, None)
        if not live:
            return False, f"未找到本程序启动的 {exe}，未执行通杀（安全）"
        killed = []
        for pid in live:
            if self._kill_pid_tree(pid):
                killed.append(pid)
        with self._launched_lock:
            remaining = [p for p in self._launched.get(exe, []) if p not in killed]
            if remaining:
                self._launched[exe] = remaining
            else:
                self._launched.pop(exe, None)
        if killed:
            return True, f"已终止 {len(killed)} 个本程序启动的 {exe} 进程 (PID: {', '.join(map(str, killed))})"
        return False, f"本程序启动的 {exe} 进程 (PID: {', '.join(map(str, live))}) 终止失败"

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        """跨平台探测进程是否存活；PID 不存在返回 False。"""
        if sys.platform != "win32":
            try:
                os.kill(pid, 0)
                return True
            except (ProcessLookupError, PermissionError):
                return False
            except OSError:
                return False
        # Windows：用 OpenProcess 探测（避免 os.kill 信号语义差异）
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x0400 | 0x0010, False, pid)  # QUERY_INFORMATION | VM_READ
            if handle:
                kernel32.CloseHandle(handle)
                return True
        except Exception:
            pass
        return False

    def _kill_pid_tree(self, pid: int) -> bool:
        """按 PID 终止进程及其子进程（Windows 用 taskkill /T；其它平台 SIGTERM）。"""
        if sys.platform == "win32":
            r = subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            return r.returncode == 0
        try:
            os.kill(pid, signal.SIGTERM)
            return True
        except (ProcessLookupError, PermissionError, OSError):
            return False

    def _execute_action(self, action: str, path: str, args: str, hidden: bool,
                         workdir: str = "", capture: bool = False):
        """按动作类型执行对应操作，返回 (ok, detail, proc)。

        ``proc`` 仅「启动」动作非空（Popen 对象）；其余动作返回 ``None``。
        """
        if action == "启动":
            wd = self._resolve_workdir(path, workdir)
            proc = self._start_program(path, args, hidden, workdir, capture=capture)
            if wd:
                note = f"工作目录={wd}"
                req = (workdir or "").strip()
                if req and req != wd:
                    note += f"（配置的「{req}」不存在，已回退到程序所在目录）"
            else:
                note = "工作目录=继承本程序"
            return True, f"已启动 (PID={proc.pid}) | {note}", proc
        elif action in ("停止", "终止进程"):
            ok, detail = self._stop_program(path)
            return ok, detail, None
        # 注：关机/重启 运行时分支予以保留，兼容既有任务；UI 已注释禁用其新建入口。
        elif action == "关机":
            subprocess.run(["shutdown", "/s", "/t", "0"], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True, "已发送关机指令", None
        elif action == "重启":
            subprocess.run(["shutdown", "/r", "/t", "0"], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True, "已发送重启指令", None
        # 显示提醒 由 on_reminder 回调处理，不在此执行
        return True, "", None

    # ---------- 完成监听（构建修订 33 / 方案A：等待批处理真正跑完再通知） ----------

    def _spawn_completion_watcher(self, task: dict, proc, source: str = "schedule") -> None:
        """为『启动 + 等待运行结束』的任务派发一个 daemon 监听线程。

        ``source`` 仅用于运行历史来源标记（``schedule`` = 调度触发 / ``manual`` =
        主窗口「立即执行」），使两条入口共用同一套完成判定与通知逻辑。
        """
        threading.Thread(
            target=self._completion_watcher, args=(task, proc, source), daemon=True).start()

    def _completion_watcher(self, task: dict, proc, source: str = "schedule") -> None:
        """等待子进程退出，按触发条件发完成邮件 + 写运行历史（不阻塞调度主循环）。

        仅当开启「等待程序运行结束再通知」时由 :meth:`_fire` 派发。拿到退出码/耗时/
        输出尾部后：
          - 触发条件（总是 / 仅成功 / 仅失败）决定是否发邮件；
          - 完成邮件的 task 副本注入 ``_exit_code`` / ``_duration`` / ``_stdout``，
            供 :func:`notifier.EmailNotifier.build_message` 渲染模板占位符；
          - 运行历史按真实成败写入；退出码非 0 时弹失败气泡。
        """
        started = time.time()
        try:
            timeout = int(task.get("wait_timeout", 0) or 0)
        except (TypeError, ValueError):
            timeout = 0
        try:
            rc = proc.wait(timeout=timeout) if timeout > 0 else proc.wait()
        except Exception:
            rc = -1  # 等待异常（如进程已被外部终止）按失败处理
        elapsed = max(0, int(time.time() - started))

        # 读取捕获输出尾部（从文件，避免管道死锁）
        cap_file = getattr(proc, "_capture_file", None)
        stdout_tail = ""
        if cap_file and os.path.isfile(cap_file):
            try:
                # 构建修订 37：按字节读 + 自适应解码，修正中文 Windows 下
                # 子进程 GBK 输出被当成 UTF-8 读取而变 ``����`` 的缺陷。
                with open(cap_file, "rb") as f:
                    data = decode_child_output(f.read())
                tail_n = int(task.get("stdout_tail", 200) or 200)
                lines = data.splitlines()
                if len(lines) > tail_n:
                    stdout_tail = f"(前 {len(lines) - tail_n} 行已省略)\n" \
                        + "\n".join(lines[-tail_n:])
                else:
                    stdout_tail = data
            except Exception:
                stdout_tail = ""
            # 可选：把输出另存为正式日志文件
            log_path = (task.get("stdout_log") or "").strip()
            if log_path:
                try:
                    d = os.path.dirname(log_path)
                    if d and not os.path.isdir(d):
                        os.makedirs(d, exist_ok=True)
                    with open(log_path, "a", encoding="utf-8") as f:
                        f.write("[{ts}] 任务 {name} 退出码 {rc}\n{out}\n".format(
                            ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            name=task.get("name", ""), rc=rc, out=stdout_tail))
                except Exception:
                    pass
            try:
                os.remove(cap_file)
            except Exception:
                pass

        # V1.0.42（方案A+D）：『视为成功的退出码』白名单。
        #   - 默认仅 0 算成功；用户可配置 "0,255" 等，使某些非 0 退出码（如批处理末行
        #     ssh/scp/robocopy/xcopy 固定返回的 255/1）也按约定视为正常，从而完成邮件
        #     /运行历史记为正常、失败气泡不再弹出——但邮件仍保留真实退出码，便于事后核对。
        #   - 三态：success(rc==0) / ended_ok(rc 在白名单且非 0) / failed(rc 不在白名单)
        success_codes = _parse_success_codes(task.get("success_codes", "0"))
        rc_ok = rc in success_codes
        if rc == 0:
            exit_status = "success"
        elif rc_ok:
            exit_status = "ended_ok"
        else:
            exit_status = "failed"
        success = rc_ok  # 触发条件 / 失败气泡 沿用「是否视为成功」
        # 失败原因仅取『真实失败』(白名单外) 的末行；约定内（含 0）不追加原因
        reason = "" if exit_status != "failed" else last_meaningful_line(stdout_tail)
        # 触发条件：总是 / 仅成功(退出码0) / 仅失败(退出码≠0)
        #   注：『仅成功』= 退出码在白名单；『仅失败』= 退出码不在白名单（与 success_codes 联动）
        trigger = task.get("notify_trigger", "总是")
        send = True
        if trigger == "仅成功(退出码0)":
            send = success
        elif trigger == "仅失败(退出码≠0)":
            send = not success

        if send and self.on_notify and task.get("notify_email") \
                and task.get("notify_on_complete", True):
            # 注入扩展字段到 task 副本，供 build_message 渲染占位符（浅拷贝，线程安全）
            ext = dict(task)
            ext["_exit_code"] = rc
            ext["_duration"] = elapsed
            ext["_stdout"] = stdout_tail
            ext["_exit_status"] = exit_status
            detail = (f"退出码 {format_exit_code(rc)}（已按约定视为正常）"
                      if exit_status == "ended_ok" else f"退出码 {format_exit_code(rc)}")
            self.on_notify(ext, "complete", success, detail)
        # 运行历史按真实成败写入（来源沿用派发方，手动立即执行为 "manual"）
        if self.on_history:
            detail = f"退出码 {format_exit_code(rc)} | 耗时 {elapsed}s"
            self.on_history(task, "success" if success else "fail", detail, source)
        # 构建修订 37：等待路径此前只记「已启动」，完成/失败无日志可查，
        # 于是排查失败时只能看到「退出码 1」。这里补一条带原因的完成日志。
        # 构建修订 38：退出码经 format_exit_code 渲染，3221225786 这类 NTSTATUS 码
        # 不再是一串天书（→「进程被中断或控制台被关闭（0xC000013A）」）。
        if self.on_log:
            line = f"完成 退出码={format_exit_code(rc)} | 耗时={elapsed}s"
            if exit_status == "ended_ok":
                line += " | 视为正常（退出码在白名单）"
            elif reason:
                line += f" | 输出末行: {reason}"
            self.on_log(task, "执行" if success else "失败", line)
        # 退出码非 0：失败气泡（与现有 on_fail 一致）；带上子进程的输出末行作原因
        if not success and self.on_fail:
            msg = f"退出码 {format_exit_code(rc)} | 耗时 {elapsed}s"
            if reason:
                msg += f"\n输出：{reason}"
            self.on_fail(task, msg)
