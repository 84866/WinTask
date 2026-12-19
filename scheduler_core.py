"""WinTask 调度内核（V1.0.24 从 task_scheduler.py 拆分）。

纯函数集合：不依赖 tkinter、不依赖任何应用/线程状态，仅基于任务字典与本地时间
计算「下一次执行时间」「当前是否到点」「某日期是否命中周期」。

V1.0.24（P1 调度双份逻辑归并）：原先 compute_next_scheduled 与 TaskExecutor.run
各自实现周期/排除/skip 判定，易漂移。现统一由本模块提供：
  - _parse_time / _subday_period / _in_exclude_window / _interval_day_matches / _is_missed
  - matches_on_date(task, d)        某日期是否命中任务的周期
  - is_due_now(task, now)           当前时刻是否命中今天的目标时间（→ 触发）
  - compute_next_scheduled(task)    下一次执行时间（供列表展示）
供两处共用，消除重复实现。
"""

from datetime import datetime, timedelta


def _parse_time(time_str: str):
    """解析 'HH:MM' 为 (时, 分)，失败或越界返回 None。

    V1.0.24 P1-2 修复：原先仅 split/int，对 '25:99' 之类会返回 (25, 99)，
    导致 is_due_now 抛 ValueError 被吞（任务永不动且无提示）、
    compute_next_scheduled 构造 datetime 直接崩溃。现对范围做校验。
    """
    try:
        h_str, m_str = time_str.strip().split(":")
        hh, mm = int(h_str), int(m_str)
    except (ValueError, AttributeError):
        return None
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return None
    return hh, mm


# ---------- 任务配置校验（P1-2） ----------
# 集中校验任务字典，捕捉会让任务「永不被触发却无提示」的脏数据。
VALID_REPEATS = ("once", "interval", "weekly")
VALID_UNITS = ("days", "weeks", "months", "minutes", "hours")
VALID_ACTIONS = ("启动", "停止", "终止进程", "显示提醒", "关机", "重启")


def _validate_time(time_str) -> str | None:
    """校验 'HH:MM' 时间字段。返回错误说明（None 表示有效）。"""
    if not isinstance(time_str, str) or not time_str.strip():
        return "time 缺失或为空（应为 HH:MM）"
    try:
        h_str, m_str = time_str.strip().split(":")
        hh, mm = int(h_str), int(m_str)
    except (ValueError, AttributeError):
        return f"time 格式无效: {time_str!r}（应为 HH:MM）"
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return f"time 超出范围: {time_str!r}（时 0-23，分 0-59）"
    return None


def validate_task(task: dict) -> list[str]:
    """校验单个任务配置，返回错误说明列表（空列表=通过）。

    重点捕捉『脏数据导致任务永不触发却无提示』的情形：
      - time 无效/越界 → is_due_now 直接返回 False，任务永不触发；
      - repeat 未知 / weekly 未选星期 / interval 间隔非法 / once 缺日期 → 同理；
      - 启动/停止/终止进程 动作缺 path → 触发后执行失败；
      - until/start_date/exclude 时间格式错误 → 有效期/排除判定静默失效。
    """
    errors: list[str] = []
    if not isinstance(task, dict):
        return ["任务不是合法的对象（应为字典）"]

    name = task.get("name")
    if not name or not str(name).strip():
        errors.append("任务名称为空")

    t_err = _validate_time(task.get("time", ""))
    if t_err:
        errors.append(t_err + "，任务将永不触发")

    action = task.get("action", "启动")
    if action not in VALID_ACTIONS:
        errors.append(f"未知动作类型: {action!r}")
    if action in ("启动", "停止", "终止进程"):
        if not (task.get("path") or "").strip():
            errors.append("该动作需要程序/进程路径，但 path 为空，任务将无法执行")

    repeat = task.get("repeat", "once")
    if repeat not in VALID_REPEATS:
        errors.append(f"未知重复类型: {repeat!r}（应为 once/interval/weekly）")
    elif repeat == "weekly":
        days = task.get("days", [])
        if not isinstance(days, list) or not days:
            errors.append("按星期重复但未选择任何星期，任务永不触发")
        else:
            bad = [d for d in days if not isinstance(d, int) or not (0 <= d <= 6)]
            if bad:
                errors.append(f"星期取值越界: {bad}（应为 0-6）")
    elif repeat == "interval":
        try:
            n = int(task.get("every_n", 1))
        except (ValueError, TypeError):
            n = None
        if n is None or n < 1:
            errors.append(f"间隔数无效: {task.get('every_n')!r}（应为 ≥1 的整数）")
        unit = (task.get("every_unit") or "days").lower()
        if unit not in VALID_UNITS:
            errors.append(f"未知间隔单位: {unit!r}（应为 days/weeks/months/minutes/hours）")
    elif repeat == "once":
        od = (task.get("once_date") or "").strip()
        if not od:
            errors.append("仅一次任务缺少执行日期 once_date，任务永不触发")
        else:
            try:
                datetime.strptime(od, "%Y-%m-%d")
            except ValueError:
                errors.append(f"once_date 日期格式无效: {od!r}（应为 YYYY-MM-DD）")

    # 软性字段（不影响本次触发，但格式错会让相关判定静默失效）
    until = (task.get("until") or "").strip()
    if until:
        try:
            datetime.strptime(until, "%Y-%m-%d")
        except ValueError:
            errors.append(f"结束日期 until 格式无效: {until!r}（应为 YYYY-MM-DD）")
    sd = (task.get("start_date") or "").strip()
    if sd:
        try:
            datetime.strptime(sd, "%Y-%m-%d")
        except ValueError:
            errors.append(f"起始日期 start_date 格式无效: {sd!r}（应为 YYYY-MM-DD）")
    ex_s = (task.get("exclude_start") or "").strip()
    ex_e = (task.get("exclude_end") or "").strip()
    if ex_s or ex_e:
        if _validate_time(ex_s) or _validate_time(ex_e):
            errors.append("排除时间段格式无效，已自动忽略")

    return errors



def _subday_period(task: dict):
    """『每 N 分钟/小时』间隔返回对应 timedelta；其它（天/周/月或非 interval）返回 None。"""
    if task.get("repeat") != "interval":
        return None
    unit = (task.get("every_unit") or "days").lower()
    n = max(1, int(task.get("every_n", 1)))
    if unit == "minutes":
        return timedelta(minutes=n)
    if unit == "hours":
        return timedelta(hours=n)
    return None


def _in_exclude_window(target: datetime, task: dict) -> bool:
    """判断目标时间是否落在任务的『排除时间段』窗口内。

    支持跨午夜窗口（如 22:00 - 06:00）。窗口未完整设置时返回 False。
    """
    ex_start = (task.get("exclude_start") or "").strip()
    ex_end = (task.get("exclude_end") or "").strip()
    if not ex_start or not ex_end:
        return False
    s = _parse_time(ex_start)
    e = _parse_time(ex_end)
    if s is None or e is None:
        return False
    cur = target.hour * 60 + target.minute
    start = s[0] * 60 + s[1]
    end = e[0] * 60 + e[1]
    if start == end:
        return False
    if start < end:
        return start <= cur < end
    # 跨午夜：窗口为 [start, 24:00) ∪ [00:00, end)
    return cur >= start or cur < end


def _interval_day_matches(task: dict, d) -> bool:
    """『每 N 单位（天/周/月）』间隔：判断日期 d 是否命中周期（不考虑时间）。"""
    unit = (task.get("every_unit") or "days").lower()
    every_n = max(1, int(task.get("every_n", 1)))
    start_str = task.get("start_date") or d.isoformat()
    try:
        sd = datetime.strptime(start_str, "%Y-%m-%d").date()
    except ValueError:
        sd = d
    if d < sd:
        return False
    if unit == "weeks":
        dd = (d - sd).days
        return dd % 7 == 0 and (dd // 7) % every_n == 0
    if unit == "months":
        if d.day != sd.day:
            return False
        months = (d.year - sd.year) * 12 + (d.month - sd.month)
        return months >= 0 and months % every_n == 0
    # 默认按天（含旧配置无 every_unit 的兼容）
    if task.get("exclude_weekends", False) and d.weekday() >= 5:
        return False
    return (d - sd).days % every_n == 0


def _is_missed(task: dict, now: datetime) -> bool:
    """判断今天该任务的目标时间是否已经错过（本应执行却因程序晚开而未跑）。

    仅在『今天目标时刻已过去、且按配置今天本应执行』时返回 True；
    未来任务、已禁用、路径无效、超期、落在排除窗口、在跳过列表中均不算漏跑。
    """
    if not task.get("enabled", False):
        return False
    action = task.get("action", "启动")
    if action in ("启动", "停止", "终止进程"):
        p = (task.get("path") or "").strip()
        if not p or not os.path.exists(p):
            return False
    parsed = _parse_time(task.get("time", ""))
    if parsed is None:
        return False
    hh, mm = parsed
    try:
        target = datetime(now.year, now.month, now.day, hh, mm)
    except ValueError:
        return False
    # 还没到目标时间 -> 不是漏跑（到点会正常触发）
    if not (now > target):
        return False

    until = (task.get("until") or "").strip()
    if until:
        try:
            if now.date() > datetime.strptime(until, "%Y-%m-%d").date():
                return False
        except ValueError:
            pass

    repeat = task.get("repeat", "once")
    if repeat == "weekly":
        if now.weekday() not in [int(d) for d in task.get("days", [])]:
            return False
    elif repeat == "interval":
        # 分钟/小时级为连续重复，不做『错过补跑』判定
        if _subday_period(task) is not None:
            return False
        if not _interval_day_matches(task, now.date()):
            return False
    elif repeat == "once":
        od = (task.get("once_date") or "").strip()
        if not od:
            return False
        try:
            if now.date() != datetime.strptime(od, "%Y-%m-%d").date():
                return False
        except ValueError:
            return False
    else:
        return False

    if _in_exclude_window(target, task):
        return False
    if _is_skipped(task, now.date()):
        return False
    return True


def matches_on_date(task: dict, d) -> bool:
    """某日期 d 是否命中任务的周期（仅日级判定，不含时间/排除窗口/skip）。"""
    repeat = task.get("repeat", "once")
    if repeat == "weekly":
        days = [int(x) for x in task.get("days", [])]
        return d.weekday() in days
    if repeat == "interval":
        # 子日级（每 N 分钟/小时）为连续触发，不在『日期命中』概念内
        if _subday_period(task) is not None:
            return False
        return _interval_day_matches(task, d)
    if repeat == "once":
        od = (task.get("once_date") or "").strip()
        if not od:
            return False
        try:
            return d == datetime.strptime(od, "%Y-%m-%d").date()
        except ValueError:
            return False
    return False


DEFAULT_CATCHUP_BACKLOG_DAYS = 7


def collect_backlog(tasks: list, now: datetime,
                    backlog_days: int = DEFAULT_CATCHUP_BACKLOG_DAYS) -> list:
    """回看最近 backlog_days 天（含今天），收集日级任务的『时间已错过』候选。

    仅做「时间 + 周期 + 排除窗口 + 跳过列表」的纯判定，**不做历史对账**——
    对账（某天是否已成功/失败/跳过）由调用方用执行账本（history.json）过滤，
    以防 ① 多日停机永久丢失、② 跨午夜休眠丢失、③ 已跑过的任务被重复跑/重复弹窗。

    返回 list[dict]：{"task": task, "target": datetime, "date": date}，
    其中 date 为该次错过的日历日（用于按真实日期写历史、对账与界面显示）。
    """
    results: list = []
    days = max(1, int(backlog_days))
    start = now.date() - timedelta(days=days - 1)
    span = (now.date() - start).days
    for i in range(span + 1):
        d = start + timedelta(days=i)
        for task in tasks:
            if not task.get("enabled", False):
                continue
            action = task.get("action", "启动")
            if action in ("启动", "停止", "终止进程"):
                p = (task.get("path") or "").strip()
                if not p or not os.path.exists(p):
                    continue
            parsed = _parse_time(task.get("time", ""))
            if parsed is None:
                continue
            hh, mm = parsed
            try:
                target = datetime(d.year, d.month, d.day, hh, mm)
            except ValueError:
                continue
            # 未来（含今天未到点）不计入漏跑
            if target > now:
                continue
            until = (task.get("until") or "").strip()
            if until:
                try:
                    if d > datetime.strptime(until, "%Y-%m-%d").date():
                        continue
                except ValueError:
                    pass
            repeat = task.get("repeat", "once")
            if repeat == "weekly":
                if d.weekday() not in [int(x) for x in task.get("days", [])]:
                    continue
            elif repeat == "interval":
                if _subday_period(task) is not None:
                    continue  # 子日级（每 N 分/时）连续触发，不补跑
                if not _interval_day_matches(task, d):
                    continue
            elif repeat == "once":
                od = (task.get("once_date") or "").strip()
                if not od:
                    continue
                try:
                    if d != datetime.strptime(od, "%Y-%m-%d").date():
                        continue
                except ValueError:
                    continue
            else:
                continue
            if _in_exclude_window(target, task):
                continue
            if _is_skipped(task, d):
                continue
            results.append({"task": task, "target": target, "date": d})
    return results


def is_due_now(task: dict, now: datetime) -> tuple[bool, datetime | None]:
    """判断 now 是否命中今天的目标时刻。

    返回 (due, target)：
      due=True   表示今天按周期/时间/排除窗口/skip 应执行，且 target 为今天的时刻；
      due=False  表示今天不命中（含未启用、超期、路径无效、周期不命中、排除窗口、已跳过）。
    注：子日级（每 N 分钟/小时）任务不在本函数判定范围（由调用方用 _subday_period 处理），
        此类任务返回 (False, None)。
    """
    if not task.get("enabled", False):
        return False, None
    parsed = _parse_time(task.get("time", "00:00"))
    if parsed is None:
        return False, None
    hh, mm = parsed
    try:
        target = datetime(now.year, now.month, now.day, hh, mm)
    except ValueError:
        return False, None

    until = (task.get("until") or "").strip()
    if until:
        try:
            if now.date() > datetime.strptime(until, "%Y-%m-%d").date():
                return False, None
        except ValueError:
            pass

    repeat = task.get("repeat", "once")
    if repeat == "weekly":
        if target.weekday() not in [int(d) for d in task.get("days", [])]:
            return False, None
    elif repeat == "interval":
        if _subday_period(task) is not None:
            return False, None  # 子日由调用方处理
        if not _interval_day_matches(task, now.date()):
            return False, None
    elif repeat == "once":
        od = (task.get("once_date") or "").strip()
        if not od:
            return False, None
        try:
            if now.date() != datetime.strptime(od, "%Y-%m-%d").date():
                return False, None
        except ValueError:
            return False, None
    else:
        return False, None

    # 排除时间段：目标时间落在窗口内则当天不执行
    if _in_exclude_window(target, task):
        return False, None

    # Skip Once / 跳过节假日：若当天在跳过列表 或 命中节假日日历，则全天跳过执行
    if _is_skipped(task, now.date()):
        return False, None

    return True, target


def _aligned_time(now: datetime, period: timedelta, future: bool = True) -> datetime:
    """『对齐整点』（V1.0.18）：以当天 00:00 为锚点按周期对齐周期边界。

    future=True  -> 返回 ≥ now 的下一个触发时刻（严格未来），供『下次执行』显示与推算；
    future=False -> 返回当前时刻所在周期区间的起点（≤ now），供调度循环判定到点触发。
    例：period=2h、now=17:30 -> 18:00（future=True）/ 16:00（future=False）；
        period=30min、now=23:50 -> 次日 00:00（future=True）/ 23:30（future=False）。
    """
    day_start = datetime(now.year, now.month, now.day, 0, 0, 0)
    k = int((now - day_start).total_seconds() // period.total_seconds())
    if future:
        k += 1
    return day_start + timedelta(seconds=k * period.total_seconds())


def compute_next_scheduled(task: dict, now: datetime | None = None) -> datetime | None:
    """计算任务的下一个执行时间（本地时间），用于列表『下次执行』列显示。

    返回 None 的场景：任务未启用、时间无效、已无未来执行（超过有效期或一次性已过期）。
    """
    if not task.get("enabled", True):
        return None
    now = now or datetime.now()
    parsed = _parse_time(task.get("time", "00:00"))
    if parsed is None:
        return None
    hh, mm = parsed

    until = task.get("until", "").strip()
    until_date = None
    if until:
        try:
            until_date = datetime.strptime(until, "%Y-%m-%d").date()
        except ValueError:
            until_date = None

    repeat = task.get("repeat", "once")

    # 『每 N 分钟/小时』：从 start_date 的 HH:MM 起按固定周期连续重复；
    # V1.0.18 支持『对齐整点』：以当天 00:00 为锚点对齐周期边界，忽略时间字段的分钟偏移。
    subday = _subday_period(task)
    if repeat == "interval" and subday is not None:
        if task.get("align", False):
            nxt = _aligned_time(now, subday, future=True)
        else:
            start_str = task.get("start_date") or now.date().isoformat()
            try:
                sd = datetime.strptime(start_str, "%Y-%m-%d").date()
            except ValueError:
                sd = now.date()
            anchor = datetime(sd.year, sd.month, sd.day, hh, mm)
            if now < anchor:
                nxt = anchor
            else:
                period_s = subday.total_seconds()
                k = int((now - anchor).total_seconds() // period_s) + 1
                nxt = anchor + timedelta(seconds=k * period_s)
        for _ in range(2000):
            if until_date and nxt.date() > until_date:
                return None
            if (not _is_skipped(task, nxt.date())
                    and not _in_exclude_window(nxt, task)):
                return nxt
            nxt = nxt + timedelta(seconds=period_s)
        return None

    for offset in range(0, 400):
        d = (now.date() + timedelta(days=offset))
        if until_date and d > until_date:
            return None
        if not matches_on_date(task, d):
            continue

        # 跳过下一次 / 跳过节假日：该日期若命中跳过列表或节假日，则继续搜索下一次
        if _is_skipped(task, d):
            continue

        target = datetime(d.year, d.month, d.day, hh, mm)
        # 当天的时间若已过去，则从明天起算
        if offset == 0 and target <= now:
            continue
        # 构建修订 29：日级也套用「排除时间段」。落在排除窗口内的时刻运行时会被
        # is_due_now 抑制（不会真执行），列表「下次执行」不应显示它——继续找下一个
        # 命中日（与子日级 interval 分支 :408-414 的处理保持一致）。
        if _in_exclude_window(target, task):
            continue
        return target
    return None


# ---------- 节假日日历（V1.0.43 新增） ----------
# 全局一份日历 + 每任务开关 opt-in（task["skip_holidays"]）。
# 由主程序 _load_config 启动时注入一次；设置对话框保存后调用刷新。
_HOLIDAY_SET: set = set()
_MAKEUP_SET: set = set()


def _coerce_date(s: str):
    """解析 20260101 / 2026-01-01 为 date；失败返回 None。"""
    s = (s or "").strip()
    for fmt in ("%Y%m%d", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def parse_holiday_calendar(raw: list | None = None):
    """解析 settings["holidays"] 的若干 token，展开为日期集合。

    返回 (good_set, bad_lines)：
      - good_set: 合法日期字符串集合（YYYY-MM-DD）；区间含端点、自动交换先后；
      - bad_lines: [(行号(从0), 原始token)] 无法解析的 token，供 UI 标红。

    单 token（无分隔符）= 1 天；两 token 用 ~ 或 , 分隔 = 闭区间。空行忽略。
    """
    good: set = set()
    bad: list = []
    for idx, tok in enumerate(raw or []):
        s = (tok or "").strip()
        if not s:
            continue  # 空行忽略
        if "~" in s:
            parts = s.split("~")
        elif "," in s:
            parts = s.split(",")
        else:
            parts = [s]
        if len(parts) >= 2:
            a = _coerce_date(parts[0].strip())
            b = _coerce_date(parts[1].strip())
            if a is None or b is None:
                bad.append((idx, s))
                continue
            if a > b:
                a, b = b, a
            cur = a
            while cur <= b:
                good.add(cur.isoformat())
                cur = cur + timedelta(days=1)
        else:
            d = _coerce_date(parts[0].strip())
            if d is None:
                bad.append((idx, s))
                continue
            good.add(d.isoformat())
    return good, bad


def set_holiday_calendar(raw_holidays: list | None = None,
                         raw_makeup: list | None = None) -> None:
    """注入全局节假日日历与调休工作日（P2，可选反向覆盖）。

    日历为空（缺省）= 所有任务等价于不跳过，升级无感。
    """
    global _HOLIDAY_SET, _MAKEUP_SET
    _HOLIDAY_SET, _ = parse_holiday_calendar(raw_holidays)
    _MAKEUP_SET, _ = parse_holiday_calendar(raw_makeup)


def _is_holiday(d) -> bool:
    """d 为 date；命中日历且非调休工作日返回 True。"""
    ds = d.isoformat() if hasattr(d, "isoformat") else str(d)
    if ds in _MAKEUP_SET:
        return False
    return ds in _HOLIDAY_SET


def _is_skipped(task: dict, d) -> bool:
    """共享『跳过』判定：命中单次跳过列表 或 命中节假日（且任务开启跳过）。

    替换 is_due_now / compute_next_scheduled / collect_backlog / _is_missed
    四处原本的 skip_dates 直查，统一感知节假日（见设计稿 §12 护栏）。
    """
    ds = d.isoformat() if hasattr(d, "isoformat") else str(d)
    skip = task.get("skip_dates", [])
    if isinstance(skip, list) and ds in skip:
        return True
    if task.get("skip_holidays", False) and _is_holiday(d):
        return True
    return False


# _is_missed 内用到 os.path.exists（仅对 启动/停止/终止进程 动作校验路径）
import os  # noqa: E402  (放末尾以保持纯逻辑函数靠前可读)
