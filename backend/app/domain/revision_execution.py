"""Pure timeline updates over existing visits, stops and verified routes."""

from datetime import datetime, timedelta

from app.domain.planning import DailyItinerary, ItineraryItem, TransportSegment
from app.tools.models import RouteResult


class TimelineConflict(ValueError):
    pass


def adjust_duration(day: DailyItinerary, poi_id: str, minutes: int) -> DailyItinerary:
    target = next(
        (item for item in day.items if item.poi and item.poi.id == poi_id), None
    )
    if target is None:
        raise TimelineConflict("找不到要调整的景点。")
    end = target.end + timedelta(minutes=minutes)
    if not 15 <= (end - target.start).total_seconds() / 60 <= 360:
        raise TimelineConflict("调整后停留时间须在 15 至 360 分钟之间。")

    original_end, current_end = target.end, end
    moved: list[ItineraryItem | TransportSegment] = []
    timeline: list[ItineraryItem | TransportSegment] = [*day.items, *day.transport]
    timeline.sort(key=lambda entry: entry.start)
    for entry in timeline:
        if entry.start < target.start:
            moved.append(entry)
        elif entry is target:
            moved.append(target.model_copy(update={"end": end}))
        else:
            if entry.start > original_end or (
                isinstance(entry, ItineraryItem) and entry.kind in {"meal", "rest"}
            ):
                # Explicit or otherwise unexplained time gaps are existing anchors.
                if current_end > entry.start:
                    raise TimelineConflict("调整后会冲突既有时间锚点。")
                start = entry.start
            else:
                start = current_end
            current_end = start + (entry.end - entry.start)
            original_end = entry.end
            moved.append(entry.model_copy(update={"start": start, "end": current_end}))
    return day.model_copy(
        update={
            "items": tuple(x for x in moved if isinstance(x, ItineraryItem)),
            "transport": tuple(x for x in moved if isinstance(x, TransportSegment)),
        }
    )


def visit_anchors(day: DailyItinerary) -> dict[str, datetime]:
    anchors: dict[str, datetime] = {}
    previous_end = None
    timeline: list[ItineraryItem | TransportSegment] = [*day.items, *day.transport]
    for event in sorted(timeline, key=lambda entry: entry.start):
        if (
            isinstance(event, ItineraryItem)
            and event.poi
            and previous_end is not None
            and event.start > previous_end
        ):
            anchors[event.poi.id] = event.start
        previous_end = event.end
    return anchors


def assemble_day(
    day: DailyItinerary,
    visits: list[ItineraryItem],
    routes: list[RouteResult],
) -> DailyItinerary:
    """Keep meal/rest slots by ordinal and enforce existing visit/wait anchors."""
    stops: dict[int, list[ItineraryItem]] = {}
    anchors = visit_anchors(day)
    seen = 0
    for event in day.items:
        if event.poi:
            seen += 1
        else:
            stops.setdefault(min(seen, len(visits)), []).append(event)

    cursor = min(item.start for item in day.items)
    items: list[ItineraryItem] = []
    legs: list[TransportSegment] = []
    for index in range(len(visits) + 1):
        for stop in stops.get(index, []):
            if cursor > stop.start:
                raise TimelineConflict("新安排与既有餐休时段冲突。")
            items.append(stop)
            cursor = stop.end
        if index == len(visits):
            break
        if index:
            route = routes[index - 1]
            arrival = cursor + timedelta(seconds=route.duration_seconds)
            legs.append(TransportSegment(route=route, start=cursor, end=arrival))
            cursor = arrival
        item = visits[index]
        assert item.poi
        anchor = anchors.get(item.poi.id)
        if anchor is not None:
            if cursor > anchor:
                raise TimelineConflict("新安排与既有到达时间冲突。")
            cursor = anchor
        end = cursor + (item.end - item.start)
        items.append(item.model_copy(update={"start": cursor, "end": end}))
        cursor = end
    return day.model_copy(update={"items": tuple(items), "transport": tuple(legs)})
