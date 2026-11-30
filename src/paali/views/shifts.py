"""Shift instances, computed from the plant's shift pattern. No shift is ever stored.

A plant runs a repeating pattern (06:00 A, 14:00 B, 22:00 C). An instance is one day's
occurrence of a shift, identified as `2026-12-01-A`; a night shift is named by the local
date it starts on.
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from paali.domain.model import ShiftDef, ShiftInstance


def instances(
    shifts: tuple[ShiftDef, ...], tz_name: str, around: datetime, days: int = 1
) -> list[ShiftInstance]:
    """Every instance starting within `days` local days either side of `around`, in order."""
    tz = ZoneInfo(tz_name)
    local_day = around.astimezone(tz).date()
    out: list[ShiftInstance] = []
    for offset in range(-days, days + 1):
        day = local_day + timedelta(days=offset)
        out.extend(_on(day, shift, tz) for shift in shifts)
    return sorted(out, key=lambda s: s.starts_at)


def _on(day: date, shift: ShiftDef, tz: ZoneInfo) -> ShiftInstance:
    hour, minute = (int(part) for part in shift.start.split(":"))
    starts = datetime.combine(day, time(hour, minute), tzinfo=tz)
    return ShiftInstance(
        id=f"{day.isoformat()}-{shift.name}",
        name=shift.name,
        starts_at=starts,
        ends_at=starts + timedelta(hours=shift.hours),
    )


def current(shifts: tuple[ShiftDef, ...], tz_name: str, now: datetime) -> ShiftInstance:
    """The shift in progress: the latest one that has started."""
    started = [s for s in instances(shifts, tz_name, now) if s.starts_at <= now]
    return started[-1]


def following(shifts: tuple[ShiftDef, ...], tz_name: str, now: datetime) -> ShiftInstance:
    """The next shift to start after `now`."""
    return next(s for s in instances(shifts, tz_name, now) if s.starts_at > now)


def incoming(
    shifts: tuple[ShiftDef, ...], tz_name: str, now: datetime, handover_window: timedelta
) -> ShiftInstance:
    """The shift that people arriving now are taking over.

    Inside the handover window before a shift starts, that is the next shift (early arrivals
    acknowledge for it); otherwise it is the shift in progress.
    """
    nxt = following(shifts, tz_name, now)
    if nxt.starts_at - now <= handover_window:
        return nxt
    return current(shifts, tz_name, now)
