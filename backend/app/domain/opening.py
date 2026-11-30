"""Conservative interpretation of provider-attributed local opening hours."""

import re
import unicodedata
from datetime import date, datetime
from zoneinfo import ZoneInfo

_BEIJING = ZoneInfo("Asia/Shanghai")
_WEEK = "一二三四五六日"
_CLOCK = r"(?:[01]?\d|2[0-4]):[0-5]\d"
_ISO = r"\d{4}-\d{2}-\d{2}"
_CLOSED = {"闭馆", "闭园", "休息", "不营业"}
Intervals = tuple[tuple[int, int], ...]


def _minutes(value: str) -> int:
    hour, minute = map(int, value.split(":"))
    if hour == 24 and minute:
        raise ValueError
    return hour * 60 + minute


def _windows(value: str) -> Intervals:
    if value in _CLOSED:
        return ()
    if value in {"24小时", "24小时营业", "全天开放"}:
        return ((0, 1440),)
    windows = []
    for part in re.split(r"[,、/]", value):
        match = re.fullmatch(rf"({_CLOCK})[-~–—至]({_CLOCK})", part)
        if not match:
            raise ValueError
        begin, end = map(_minutes, match.groups())
        if begin >= end:  # Overnight and invalid ranges are not inferred.
            raise ValueError
        windows.append((begin, end))
    windows.sort()
    merged: list[tuple[int, int]] = []
    for begin, end in windows:
        if merged and begin <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((begin, end))
    return tuple(merged)


def _weekday_applies(selector: str, day: date) -> bool:
    if selector in {"每天", "每日", "天天", "全年每天"}:
        return True
    if selector in {"周末", "星期六、星期日"}:
        return day.weekday() >= 5
    selected: set[int] = set()
    for part in re.split(r"[,、]", selector):
        match = re.fullmatch(
            r"周([一二三四五六日])(?:[-~–—至]周?([一二三四五六日]))?", part
        )
        if not match:
            raise ValueError
        first, last = match.groups()
        start, end = _WEEK.index(first), _WEEK.index(last or first)
        if start > end:
            raise ValueError
        selected.update(range(start, end + 1))
    return day.weekday() in selected


def opening_windows(schedule: str, day: date) -> Intervals | None:
    """Return known windows, closed (empty), or unknown for a Beijing date."""
    value = unicodedata.normalize("NFKC", schedule)
    value = re.sub(
        r"([日天末一二三四五六]|\d)\s+(?=\d{1,2}:|闭馆|闭园|不营业)", r"\1:", value
    )
    value = re.sub(r"\s+", "", value)
    value = value.replace("星期", "周").replace("周天", "周日")
    if not value or len(value) > 500:
        return None
    weekly = set()
    dated = set()
    try:
        for clause in value.split(";"):
            match = re.fullmatch(
                rf"(?P<selector>(?:{_ISO}(?:至{_ISO})?|[每天日周一二三四五六末全年、,至~–—-]+))"
                r":(?P<windows>.+)",
                clause,
            )
            if not match:
                return None
            selector = match["selector"]
            windows = _windows(match["windows"])
            if re.fullmatch(rf"{_ISO}(?:至{_ISO})?", selector):
                first, _, last = selector.partition("至")
                start, end = (
                    date.fromisoformat(first),
                    date.fromisoformat(last or first),
                )
                if start > end:
                    return None
                if start <= day <= end:
                    dated.add(windows)
            elif _weekday_applies(selector, day):
                weekly.add(windows)
    except ValueError:
        return None
    matches = dated or weekly
    return next(iter(matches)) if len(matches) == 1 else None


def visit_within_opening(
    schedule: str | None,
    start: datetime,
    end: datetime,
) -> bool | None:
    if schedule is None or start.utcoffset() is None or end.utcoffset() is None:
        return None
    start, end = start.astimezone(_BEIJING), end.astimezone(_BEIJING)
    windows = opening_windows(schedule, start.date())
    if windows is None:
        return None
    midnight = datetime.combine(start.date(), datetime.min.time(), _BEIJING)
    start_seconds = (start - midnight).total_seconds()
    end_seconds = (end - midnight).total_seconds()
    return any(a * 60 <= start_seconds < end_seconds <= b * 60 for a, b in windows)
