# -*- coding: utf-8 -*-
"""P0-2 调度边界不变量测试（2026-09-13 新增）。

聚焦「最容易静默算错」的边界场景，作为 CI 闸门的一部分挡住回归：

  - 跨午夜：排除窗口 [22:00, 06:00)、子日对齐 23:50 -> 次日 00:00
  - 跨月：每 N 天 / 每 N 月 / 每 N 周 在月末->月初的正确落点
  - 排除窗口边界：半开区间语义 [start, end)（start 命中、end 不命中）
  - 一次性(once) 跨日：未来命中 / 过去返回 None
  - 对齐(_aligned_time) 在整点倍数与跨午夜的落点
  - 错过补跑(_is_missed) 在「已过目标时刻 / 排除窗口 / 跳过列表 / 超期」的边界
  - DST/时区：文档化当前「naive 本地时间」契约——日级用日历算术故 DST 安全，
    子日用固定时长 timedelta 故跨 DST 会发生墙钟漂移（已知限制，未来可改 tz-aware）。

所有用例为纯函数、无 GUI、无外部依赖，可在 windows-latest 正常跑。
"""
from datetime import date, datetime, time, timedelta

from scheduler_core import (
    _aligned_time,
    _in_exclude_window,
    _is_missed,
    _interval_day_matches,
    compute_next_scheduled,
    is_due_now,
    matches_on_date,
)


# ---------- 任务构造助手 ----------

def _day_task(**kw):
    """日级（每 N 天/周/月）间隔任务基线。"""
    base = {
        "id": 1, "name": "t", "enabled": True, "action": "显示提醒",
        "time": "08:00", "repeat": "interval",
        "every_n": 1, "every_unit": "days", "start_date": "2026-01-01",
    }
    base.update(kw)
    return base


def _weekly_task(days, **kw):
    return _day_task(repeat="weekly", every_unit=None, days=days, **kw)


def _once_task(once_date, **kw):
    return _day_task(repeat="once", every_unit=None, once_date=once_date, **kw)


def _subday_task(every_n, unit, **kw):
    return _day_task(every_unit=unit, every_n=every_n, **kw)


# =====================================================================
# 不变量：compute_next_scheduled 永远严格晚于 now（日级）
# =====================================================================

def test_next_strictly_after_now_daylevel():
    now = datetime(2026, 1, 29, 12, 0, 0)
    specs = [
        _day_task(every_unit="days", every_n=3, start_date="2026-01-01"),
        _weekly_task([3]),                       # 周四
        _day_task(every_unit="months", every_n=1, start_date="2026-01-15"),
        _once_task("2026-02-10"),
    ]
    for task in specs:
        nxt = compute_next_scheduled(task, now)
        assert nxt is not None, f"应能在 400 天视界内算出下一次: {task}"
        assert nxt > now, f"下一次必须严格晚于 now: nxt={nxt}, now={now}"


def test_next_daylevel_preserves_configured_time_and_date():
    now = datetime(2026, 1, 29, 12, 0, 0)
    task = _day_task(every_unit="days", every_n=2, start_date="2026-01-30", time="08:30")
    nxt = compute_next_scheduled(task, now)
    assert nxt is not None
    assert nxt.time() == time(8, 30), "日级下次执行时间应等于配置 time"
    assert matches_on_date(task, nxt.date()), "落点日期应命中周期"


# =====================================================================
# 跨午夜：排除窗口 + 子日对齐
# =====================================================================

def test_exclude_window_cross_midnight_boundaries():
    task = {"exclude_start": "22:00", "exclude_end": "06:00"}
    cases = {
        datetime(2026, 1, 29, 23, 30): True,    # 深夜，窗口内
        datetime(2026, 1, 29, 5, 30): True,     # 凌晨，窗口内
        datetime(2026, 1, 29, 6, 0): False,     # 恰好 end -> 半开，不在内
        datetime(2026, 1, 29, 22, 0): True,     # 恰好 start -> 在内
        datetime(2026, 1, 29, 21, 59): False,   # start 之前
        datetime(2026, 1, 29, 0, 0): True,      # 恰好 00:00 < end
        datetime(2026, 1, 29, 12, 0): False,    # 白天，不在内
    }
    for tgt, expected in cases.items():
        assert _in_exclude_window(tgt, task) is expected, tgt


def test_exclude_window_normal_half_open():
    task = {"exclude_start": "09:00", "exclude_end": "17:00"}
    assert _in_exclude_window(datetime(2026, 1, 29, 8, 59), task) is False
    assert _in_exclude_window(datetime(2026, 1, 29, 9, 0), task) is True   # start 命中
    assert _in_exclude_window(datetime(2026, 1, 29, 10, 59), task) is True
    assert _in_exclude_window(datetime(2026, 1, 29, 17, 0), task) is False  # end 不命中
    assert _in_exclude_window(datetime(2026, 1, 29, 0, 0), task) is False
    assert _in_exclude_window(datetime(2026, 1, 29, 23, 59), task) is False


def test_exclude_window_equal_bounds_always_false():
    task = {"exclude_start": "09:00", "exclude_end": "09:00"}
    for hh in (8, 9, 10, 0, 23):
        assert _in_exclude_window(datetime(2026, 1, 29, hh, 0), task) is False


def test_subday_align_crosses_midnight():
    # 每 30 分钟、对齐整点，now=23:50 -> 次日 00:00
    now = datetime(2026, 1, 29, 23, 50, 0)
    task = _subday_task(30, "minutes", align=True, start_date="2026-01-29", time="00:00")
    nxt = compute_next_scheduled(task, now)
    assert nxt == datetime(2026, 1, 30, 0, 0, 0), nxt
    assert nxt.date() == date(2026, 1, 30)


def test_is_due_now_excluded_by_cross_midnight_window():
    # 周四 02:00 落在 [22:00, 06:00) -> 当天不触发；12:00 / 07:00 不在窗口 -> 触发
    base = dict(time="02:00", exclude_start="22:00", exclude_end="06:00")
    due_0200 = is_due_now(_weekly_task([3], **base), datetime(2026, 1, 29, 3, 0))
    assert due_0200 == (False, None), due_0200

    base12 = dict(time="12:00", exclude_start="22:00", exclude_end="06:00")
    due_1200 = is_due_now(_weekly_task([3], **base12), datetime(2026, 1, 29, 13, 0))
    assert due_1200 == (True, datetime(2026, 1, 29, 12, 0)), due_1200

    base07 = dict(time="07:00", exclude_start="22:00", exclude_end="06:00")
    due_0700 = is_due_now(_weekly_task([3], **base07), datetime(2026, 1, 29, 8, 0))
    assert due_0700 == (True, datetime(2026, 1, 29, 7, 0)), due_0700


# =====================================================================
# 跨月：每 N 天 / 每 N 月 / 每 N 周
# =====================================================================

def test_cross_month_every_n_days():
    # 每 2 天，起点 01-30；now=01-30 09:00（已过当天 08:00）-> 02-01 08:00
    now = datetime(2026, 1, 30, 9, 0, 0)
    task = _day_task(every_unit="days", every_n=2, start_date="2026-01-30", time="08:00")
    nxt = compute_next_scheduled(task, now)
    assert nxt == datetime(2026, 2, 1, 8, 0, 0), nxt


def test_cross_month_every_month_on_31st_skips_short_months():
    # 每月 31 号：02 月无 31 号 -> 跳过，落到 03-31
    now = datetime(2026, 2, 1, 0, 0, 0)
    task = _day_task(every_unit="months", every_n=1, start_date="2026-01-31", time="09:00")
    nxt = compute_next_scheduled(task, now)
    assert nxt == datetime(2026, 3, 31, 9, 0, 0), nxt


def test_cross_month_every_2_months():
    # 每 2 月，起点 01-15；01-15 已过 -> 03-15（02-15 隔 1 月不算）
    now = datetime(2026, 1, 16, 0, 0, 0)
    task = _day_task(every_unit="months", every_n=2, start_date="2026-01-15", time="09:00")
    nxt = compute_next_scheduled(task, now)
    assert nxt == datetime(2026, 3, 15, 9, 0, 0), nxt


def test_cross_month_weekly():
    # 每周四，now=01-30(周五) -> 下一周四 02-05
    now = datetime(2026, 1, 30, 12, 0, 0)
    task = _weekly_task([3], time="10:00")
    nxt = compute_next_scheduled(task, now)
    assert nxt == datetime(2026, 2, 5, 10, 0, 0), nxt
    assert nxt.weekday() == 3


# =====================================================================
# 排除窗口在调度中的生效（子日路径会跳过窗口内时刻）
# =====================================================================

def test_subday_next_skips_exclude_window():
    # 每小时，排除 10:00-11:00，now=09:30 -> 跳过 10:00，落到 11:00
    now = datetime(2026, 1, 29, 9, 30, 0)
    task = _subday_task(
        1, "hours", align=False, start_date="2026-01-29", time="09:00",
        exclude_start="10:00", exclude_end="11:00",
    )
    nxt = compute_next_scheduled(task, now)
    assert nxt == datetime(2026, 1, 29, 11, 0, 0), nxt


def test_day_level_next_avoids_exclude_window():
    # 构建修订 29：日级也套用排除窗口。日级任务时刻固定，若它恒落在窗口内
    # （此处 02:00 ∈ [22:00, 06:00)），运行时 is_due_now 永远抑制它 →
    # 「下次执行」应为 None（不再显示一个永远不会执行的窗口内时刻）。
    now = datetime(2026, 1, 29, 0, 30, 0)      # 2026-01-29 为周四，02:00 尚未到
    task = _weekly_task([3], time="02:00", exclude_start="22:00", exclude_end="06:00")
    assert compute_next_scheduled(task, now) is None
    # 反证：去掉排除窗口后即可算出下一次（说明 None 确由排除窗口导致，而非其它原因）
    task.pop("exclude_start")
    task.pop("exclude_end")
    assert compute_next_scheduled(task, now) == datetime(2026, 1, 29, 2, 0, 0)


def test_day_level_next_kept_at_window_edge():
    # 半开区间 [start, end)：end（06:00）本身不在窗口内 -> 保留（不受排除影响）
    now = datetime(2026, 1, 29, 0, 30, 0)
    task = _weekly_task([3], time="06:00", exclude_start="22:00", exclude_end="06:00")
    assert compute_next_scheduled(task, now) == datetime(2026, 1, 29, 6, 0, 0)


def test_day_level_next_unaffected_when_outside_window():
    # 时刻不在排除窗口内 -> 行为不变（当天 12:00）
    now = datetime(2026, 1, 29, 0, 30, 0)
    task = _weekly_task([3], time="12:00", exclude_start="22:00", exclude_end="06:00")
    assert compute_next_scheduled(task, now) == datetime(2026, 1, 29, 12, 0, 0)


def test_once_excluded_returns_none():
    # 一次性任务的时刻落在排除窗口内 -> 运行时永不执行，「下次执行」应为 None
    now = datetime(2026, 1, 29, 0, 0, 0)
    task = _once_task("2026-01-30", time="02:00",
                      exclude_start="22:00", exclude_end="06:00")
    assert compute_next_scheduled(task, now) is None


def test_is_due_now_excluded_by_normal_window():
    base = dict(time="10:00", exclude_start="10:00", exclude_end="11:00")
    due_1000 = is_due_now(_weekly_task([3], **base), datetime(2026, 1, 29, 10, 30))
    assert due_1000 == (False, None), due_1000

    base11 = dict(time="11:00", exclude_start="10:00", exclude_end="11:00")
    due_1100 = is_due_now(_weekly_task([3], **base11), datetime(2026, 1, 29, 11, 30))
    assert due_1100 == (True, datetime(2026, 1, 29, 11, 0)), due_1100

    base09 = dict(time="09:00", exclude_start="10:00", exclude_end="11:00")
    due_0900 = is_due_now(_weekly_task([3], **base09), datetime(2026, 1, 29, 9, 30))
    assert due_0900 == (True, datetime(2026, 1, 29, 9, 0)), due_0900


# =====================================================================
# 一次性(once) 跨日
# =====================================================================

def test_once_future_date_hit():
    now = datetime(2026, 2, 1, 0, 0, 0)
    task = _once_task("2026-02-10", time="09:00")
    nxt = compute_next_scheduled(task, now)
    assert nxt == datetime(2026, 2, 10, 9, 0, 0), nxt


def test_once_past_date_returns_none():
    now = datetime(2026, 2, 1, 0, 0, 0)
    task = _once_task("2026-01-01", time="09:00")
    assert compute_next_scheduled(task, now) is None


# =====================================================================
# 对齐(_aligned_time) 边界
# =====================================================================

def test_aligned_time_multiples_and_cross_midnight():
    period = timedelta(hours=2)
    now = datetime(2026, 1, 29, 16, 0, 0)
    assert _aligned_time(now, period, future=True) == datetime(2026, 1, 29, 18, 0)
    assert _aligned_time(now, period, future=False) == datetime(2026, 1, 29, 16, 0)

    # 23:00 + 1h 跨午夜 -> 次日 00:00
    now_mid = datetime(2026, 1, 29, 23, 0, 0)
    assert _aligned_time(now_mid, timedelta(hours=1), future=True) == datetime(2026, 1, 30, 0, 0)


# =====================================================================
# 错过补跑(_is_missed) 边界
# =====================================================================

def test_is_missed_true_when_past_target():
    now = datetime(2026, 1, 29, 10, 0, 0)
    task = _day_task(
        every_unit="days", every_n=1, start_date="2026-01-29", time="08:00",
        action="启动", path=__file__,
    )
    assert _is_missed(task, now) is True


def test_is_missed_false_in_exclude_window():
    now = datetime(2026, 1, 29, 10, 0, 0)
    task = _day_task(
        every_unit="days", every_n=1, start_date="2026-01-29", time="08:00",
        action="启动", path=__file__, exclude_start="07:00", exclude_end="09:00",
    )
    assert _is_missed(task, now) is False


def test_is_missed_false_in_skip_dates():
    now = datetime(2026, 1, 29, 10, 0, 0)
    task = _day_task(
        every_unit="days", every_n=1, start_date="2026-01-29", time="08:00",
        action="启动", path=__file__, skip_dates=["2026-01-29"],
    )
    assert _is_missed(task, now) is False


def test_is_missed_false_past_until():
    now = datetime(2026, 1, 29, 10, 0, 0)
    task = _day_task(
        every_unit="days", every_n=1, start_date="2026-01-29", time="08:00",
        action="启动", path=__file__, until="2026-01-28",
    )
    assert _is_missed(task, now) is False


# =====================================================================
# DST / 时区：文档化当前 naive 本地时间契约
# =====================================================================

def test_subday_uses_fixed_duration_not_wallclock():
    """子日调度基于『锚点 + 固定时长 timedelta』推算，不做墙钟/时区对齐。

    含义：跨 DST 变更时墙钟时间会发生偏移（如秋令时夜晚多/少一小时）。
    这是已知限制；若未来要『严格墙钟时刻』，需改为 tz-aware 算术。
    此用例锁定当前行为，避免无意中回归为墙钟对齐。
    """
    now = datetime(2026, 1, 29, 10, 0, 0)
    task = _subday_task(1, "hours", align=False, start_date="2026-01-29", time="10:00")
    nxt = compute_next_scheduled(task, now)
    assert nxt == now + timedelta(hours=1), nxt


def test_daylevel_is_dst_safe_wall_clock_preserved():
    """日级调度基于日历日算术（非 24h delta），故跨 DST 墙钟时间保持不变。

    以美国 2026 春令时（3/8 02:00->03:00）前夕为例：每天 08:00 的任务，
    在 3/8 仍落在 08:00（不会因 timedelta 漂移）。这与子日路径形成对照。
    """
    now = datetime(2026, 3, 7, 12, 0, 0)  # 春令时前一天
    task = _day_task(every_unit="days", every_n=1, start_date="2026-01-01", time="08:00")
    nxt = compute_next_scheduled(task, now)
    assert nxt is not None
    assert nxt.date() == date(2026, 3, 8)
    assert nxt.time() == time(8, 0)


def test_matches_on_date_subday_not_in_day_concept():
    # 每 N 分钟/小时为连续触发，不在『日期命中』概念内
    assert matches_on_date(_subday_task(30, "minutes"), date(2026, 1, 29)) is False
    assert matches_on_date(_subday_task(2, "hours"), date(2026, 1, 29)) is False
