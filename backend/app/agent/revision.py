"""One typed revision operation over an immutable formal itinerary."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from time import monotonic
from typing import Literal, Protocol

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ValidationError

from app.agent.planning import (
    UNAVAILABLE,
    NodeEvent,
    Progress,
    ask_structured,
    routed_leg,
)
from app.domain.planning import (
    BEIJING,
    PACES,
    DailyItinerary,
    EffectiveConstraints,
    Itinerary,
    ItineraryItem,
    Suggestions,
    budget_for,
    is_avoided,
    itinerary_issues,
    matches_place,
    permitted_modes,
    valid_poi,
)
from app.domain.revision import (
    AffectedScope,
    ConversationTurn,
    RevisionConstraints,
    RevisionOperation,
    RevisionResult,
    insertion_index,
)
from app.domain.revision_execution import (
    TimelineConflict,
    adjust_duration,
    assemble_day,
    visit_anchors,
)
from app.llm.client import ModelClient, ModelTask
from app.observation import count, graph_node, node_event, record
from app.tool_resources import AdapterError
from app.tools.executor import DomainTools, ToolExecutor
from app.tools.models import POI, RouteResult

Update = dict[str, object]


class RevisionState(BaseModel):
    current: Itinerary
    constraints: RevisionConstraints
    message: str
    context: tuple[ConversationTurn, ...]
    operation: RevisionOperation | None = None
    day: DailyItinerary | None = None
    candidate: Itinerary | None = None
    advice: Suggestions | None = None
    result: RevisionResult | None = None


class RevisionNode(Protocol):
    def __call__(self, state: RevisionState) -> Awaitable[Update]: ...


def _context(turns: tuple[ConversationTurn, ...]) -> tuple[ConversationTurn, ...]:
    # UTF-8 bytes are a conservative input allowance for recent conversation data.
    taken = []
    remaining_bytes = 3000
    for turn in reversed(turns[-6:]):
        size = len(turn.model_dump_json().encode())
        if size > remaining_bytes:
            break
        remaining_bytes -= size
        taken.append(turn)
    return tuple(reversed(taken))


def _answer(state: RevisionState) -> str:
    assert state.operation
    operation = state.operation
    requirements = state.current.requirements
    fixed = operation.topic
    if fixed in {"city", "departure", "days", "travelers"}:
        return {
            "city": f"当前行程的目的地是{requirements.city}。",
            "departure": f"当前行程的出发日期为 {requirements.departure}。",
            "days": f"当前行程共 {requirements.days} 天。",
            "travelers": f"当前行程共 {requirements.travelers} 人。",
        }[fixed]
    days = tuple(
        day
        for day in state.current.days
        if operation.date is None or day.date == operation.date
    )
    selected = (operation.topic,)
    if not days:
        return "当前正式行程中没有对应日期。"
    result = []
    for topic in selected:
        if topic == "budget":
            b = state.current.budget

            def amount(value: Decimal | None) -> str:
                return "未知" if value is None else f"约 {value} 元"

            result.append(
                f"费用估算：门票 {amount(b.ticket_total_cny)}，"
                f"餐饮 {amount(b.meals_total_cny)}，"
                f"住宿 {amount(b.lodging_total_cny)}，"
                f"市内交通 {amount(b.city_transport_total_cny)}。"
                f"已知小计 {amount(b.known_subtotal_cny)}，总额 {amount(b.total_cny)}。"
            )
        elif topic == "accommodation":
            lodging = state.current.accommodation
            result.append(
                f"建议住在{lodging.area}，{lodging.reason}。"
                if lodging
                else "当前行程没有住宿区域建议。"
            )
        else:
            for day in days:
                visits = [item for item in day.items if item.poi]
                points = {item.poi.id: item.poi for item in visits if item.poi}
                if topic == "weather":
                    value = (
                        (day.weather.day_weather or "天气状况未知")
                        if day.weather
                        else "暂无该日期天气预报"
                    )
                elif topic == "opening":
                    value = "、".join(
                        f"{poi.name}：{poi.opening_hours or '开放时间未知'}"
                        for poi in points.values()
                    )
                elif topic == "transport":
                    modes = {
                        "walking": "步行",
                        "driving": "自驾",
                        "transit": "公共交通",
                    }
                    value = (
                        "、".join(
                            f"{points[leg.route.origin_id].name}至{points[leg.route.destination_id].name}"
                            f"{modes[leg.route.mode]}预计 "
                            f"{(leg.route.duration_seconds + 59) // 60} 分钟"
                            for leg in day.transport
                        )
                        or "当天没有景点间交通段"
                    )
                    if day.transport:
                        value += "。这些时段按当前行程估算，实际交通情况可能变化"
                else:
                    value = "、".join(
                        f"{item.start.astimezone(BEIJING):%H:%M} {item.poi.name}"
                        for item in visits
                        if item.poi
                    )
                result.append(f"{day.date}：{value}。")
    return "\n".join(result)


def _advice(
    current: Itinerary, day: DailyItinerary, *, changed_places: bool
) -> Suggestions:
    cost, req = current.budget, current.requirements

    def rate(total: Decimal | None, units: int) -> Decimal | None:
        return total / units if total is not None and units else None

    ids = {
        item.poi.id
        for other in current.days
        for item in (day.items if other.date == day.date else other.items)
        if item.poi
    }
    lodging = current.accommodation
    return Suggestions(
        accommodation=lodging if lodging and lodging.nearby_poi_id in ids else None,
        food=current.food,
        notices=current.notices,
        daily_meals_per_person_cny=rate(cost.meals_total_cny, req.days * req.travelers),
        nightly_room_cny=rate(cost.lodging_total_cny, cost.rooms * cost.lodging_nights),
        daily_local_transport_per_person_cny=(
            None
            if changed_places
            else rate(cost.city_transport_total_cny, req.days * req.travelers)
        ),
    )


def _district(poi: POI) -> str | None:
    _, separator, tail = poi.address.partition(poi.city)
    address = tail if separator else poi.address
    match = re.match(r"^([\u3400-\u9fff]{1,9}?(?:区|县|旗))", address)
    if match and not match[1].endswith(("景区", "小区", "园区", "开发区")):
        return match[1]
    return None


def _area_conflict(anchor: POI, candidate: POI) -> bool | None:
    """Compare structured adcodes when both sides carry trustworthy evidence.

    GB/T 2260 layout: digits 1-2 province, 3-4 prefecture (00 = province- or
    prefecture-level aggregate), 5-6 county/district (00 = aggregate, 81-99
    county-level cities, 01-20 districts). Returns True on a definitive
    cross-district contradiction, False on a definitive same-district
    confirmation, and None when evidence cannot decide (never guesses).
    Identical aggregate codes (county part 00) prove only a shared city, not
    a shared district, so they stay undecided here as well.
    """
    if not (anchor.adcode and candidate.adcode):
        return None
    # City membership has already been enforced by admission before here.
    if anchor.adcode == candidate.adcode:
        if anchor.adcode[4:6] == "00":
            # Identical aggregate codes (county part 00) prove only a shared
            # city, which cannot decide a same-district request.
            return None
        return False  # Identical concrete county codes prove a shared district.
    province, prefecture, county = (
        anchor.adcode[:2],
        anchor.adcode[2:4],
        anchor.adcode[4:6],
    )
    same_prefecture = (
        province == candidate.adcode[:2]
        and prefecture == candidate.adcode[2:4]
        and prefecture != "90"  # province-administered county group
    )
    if not same_prefecture:
        return None
    # Both must resolve to concrete districts; aggregate 00 codes cannot
    # prove or disprove a shared district.
    if county == "00" or candidate.adcode[4:6] == "00":
        return None
    return county != candidate.adcode[4:6]


# Guard clear mutation/composition signals without trying to parse arbitrary prose.
_FIXED_EDIT = re.compile(
    r"(?:目的地|出发日期|天数|人数)(?:改[成为到]|换[成到]|调整[为到])"
)
_COMBINATION = re.compile(
    r"(?:同时|并且|然后|顺便|另外|再|并|和)\s*(?:把|将|改|延长|缩短|增加|新增|加入|"
    r"加上|移除|删除|删掉|替换|换成|调整|重新安排)"
)
_WRITE_SIGNAL = re.compile(
    r"^(?:请|帮我|能否|可以)?(?:把|将|延长|缩短|增加|新增|删除|移除|替换|调整|改成|换成)"
)
_DURATION_SIGNAL = re.compile(
    r"(?P<direction>延长|缩短|增加|减少|多停留|少停留|多留|少留)"
    r"(?P<target>[^，。；！？、,;!?]{0,48}?)"
    r"(?P<amount>[0-9]+\s*分钟|半(?:个)?小时|[一1](?:个)?小时)"
    r"(?=$|[，。；！、,;]|\s*$)"
)
_VAGUE_DURATION = re.compile(
    r"(?:延长|缩短|多停留|少停留|多留|少留)(?:一会儿?|一点|一些|一下)\s*[。！]?$"
)
_NEGATED_OR_CONDITIONAL = re.compile(
    r"(?:不要|不用|无需|不是|别(?:再|把|将|延长|缩短|多留|少留)|如果|是否|还是|或者|能不能|吗[？?]?$)"
)


def _minutes(amount: str) -> int:
    if amount.endswith("分钟"):
        return int(amount.removesuffix("分钟").strip())
    return 30 if amount.startswith("半") else 60


_DAY_REFERENCE = re.compile(r"第([一二三四五六七1-7])天")
_BOUNDARY_EDIT = re.compile(r"(?:预算|偏好|节奏)(?:改|调|增加|降低|设|提高)")


async def parse_revision_operation(
    model: ModelClient,
    task: ModelTask,
    current: Itinerary,
    message: str,
    context: tuple[ConversationTurn, ...] = (),
) -> RevisionOperation:
    return await ask_structured(
        model,
        task,
        "parse_operation",
        {
            "message": message,
            "history": [turn.model_dump() for turn in _context(context)],
            "requirements": current.requirements.model_dump(mode="json"),
            "days": [
                {
                    "date": day.date,
                    "visits": [
                        {
                            "id": item.poi.id,
                            "name": item.poi.name,
                            "minutes": (item.end - item.start).total_seconds() // 60,
                        }
                        for item in day.items
                        if item.poi
                    ],
                }
                for day in current.days
            ],
        },
        RevisionOperation,
    )


class RevisionNodes:
    def __init__(
        self,
        task_id: str,
        model: ModelClient,
        task: ModelTask,
        tools: DomainTools,
        progress: Progress | None,
    ) -> None:
        self.task_id, self.model, self.task = task_id, model, task
        self.tools, self.progress = tools, progress
        self.reused = 0

    @staticmethod
    def failed(code: str, reply: str = "未能安全修改当前行程。") -> Update:
        return {"result": RevisionResult(kind="FAILED", reply=reply, failure_code=code)}

    @staticmethod
    def clarify(question: str = "请明确要调整的一天、景点及单项操作。") -> Update:
        return {"result": RevisionResult(kind="CLARIFY", reply=question)}

    def emit(
        self, node: str, status: str, result: RevisionResult | None = None
    ) -> None:
        node_event(
            node, status, repairs=0, failure=result.failure_code if result else None
        )
        if self.progress:
            self.progress(
                NodeEvent(
                    task_id=self.task_id,
                    node=node,
                    status=status,
                    timestamp=datetime.now(UTC),
                    model_calls=self.task.calls,
                    model_tokens_charged=self.task.charged_tokens,
                    tool_calls=self.tools.stats.business_calls,
                    keyword_searches=self.tools.stats.keyword_searches,
                    tool_cache_hits=self.tools.stats.cache_hits,
                    format_repairs=self.task.format_repairs,
                    validation_errors=sum(
                        i.severity == "blocking" for i in result.issues
                    )
                    if result
                    else 0,
                    warnings=len(result.warnings) if result else 0,
                    repairs=0,
                    failure_code=result.failure_code if result else None,
                )
            )

    def tracked(
        self, node: Callable[[RevisionState], Awaitable[Update]]
    ) -> RevisionNode:
        async def run(state: RevisionState) -> Update:
            name = node.__name__
            self.emit(name, "started")
            token = graph_node.set(name)
            try:
                update = await node(state)
            except asyncio.CancelledError:
                self.emit(name, "cancelled")
                raise
            except AdapterError as error:
                update = self.failed(error.code.value)
            except TimelineConflict as error:
                update = self.failed("TIME_CONFLICT", str(error))
            except (ValidationError, OverflowError):
                update = self.failed("INVALID_REVISION_DATA")
            finally:
                graph_node.reset(token)
            result = update.get("result")
            self.emit(
                name,
                "failed"
                if isinstance(result, RevisionResult) and result.kind == "FAILED"
                else "finished",
                result if isinstance(result, RevisionResult) else None,
            )
            return update

        return run

    async def parse_operation(self, state: RevisionState) -> Update:
        operation = await parse_revision_operation(
            self.model, self.task, state.current, state.message, state.context
        )
        record("revision_operation", operation=operation.kind)
        return {"operation": operation}

    @classmethod
    async def validate_operation(cls, state: RevisionState) -> Update:
        op = state.operation
        assert op
        if _FIXED_EDIT.search(state.message) or op.reason == "fixed_conditions":
            reply = "目的地、出发日期、旅行天数或出行人数需要通过新建行程调整。"
        elif _COMBINATION.search(state.message) or op.reason == "multiple_operations":
            reply = "每次只支持一项操作，请逐项提出修改。"
        elif op.kind == "UNSUPPORTED" or _BOUNDARY_EDIT.search(state.message):
            reply = "当前支持单项景点调整；预算、节奏或偏好请通过新建行程修改。"
        else:
            reply = None
        if reply:
            return {"result": RevisionResult(kind="UNSUPPORTED", reply=reply)}
        if op.kind == "CLARIFY":
            assert op.question
            return cls.clarify(op.question)
        day_reference = _DAY_REFERENCE.search(state.message)
        if day_reference:
            ordinal = day_reference[1]
            index = (
                int(ordinal) - 1
                if ordinal.isascii()
                else "一二三四五六七".index(ordinal)
            )
            dates = state.constraints.dates
            if index >= len(dates) or (op.date != dates[index] and op.kind != "QUERY"):
                return cls.clarify("请确认要修改或查看的日期。")
            if op.kind == "QUERY":
                if op.date is not None and op.date != dates[index]:
                    return cls.clarify("请确认要查看的日期。")
                op = op.model_copy(update={"date": dates[index]})
        if op.kind == "QUERY":
            if _WRITE_SIGNAL.search(state.message):
                return cls.clarify()
            return {
                "result": RevisionResult(
                    kind="QUERY",
                    reply=_answer(state.model_copy(update={"operation": op})),
                )
            }
        # Generic increases/decreases can refer to other quantities.
        duration = [
            match
            for match in _DURATION_SIGNAL.finditer(state.message)
            if match["direction"] not in {"增加", "减少"}
            or "停留" in state.message[: match.end()]
            or op.kind == "ADJUST_DURATION"
        ]
        if duration:
            signal = duration[0]
            sign = (
                -1 if signal["direction"] in {"缩短", "减少", "少停留", "少留"} else 1
            )
            if (
                len(duration) != 1
                or _NEGATED_OR_CONDITIONAL.search(state.message)
                or re.search(r"(?:至|为|到)\s*$", signal["target"])
                or op.kind != "ADJUST_DURATION"
                or op.delta_minutes != sign * _minutes(signal["amount"])
            ):
                return cls.clarify("请确认是延长还是缩短停留，以及要增减多少分钟。")
        elif op.kind == "ADJUST_DURATION" and _VAGUE_DURATION.search(state.message):
            return cls.clarify("请确认要增减多少分钟。")
        # An opaque hard requirement cannot be proven after a proposed change.
        constraints = state.constraints.extracted
        if constraints.conflict or constraints.hard_needs:
            return cls.failed(
                "CONSTRAINT_CONFLICT", "无法确认此次修改仍满足现有硬约束。"
            )
        day = next((item for item in state.current.days if item.date == op.date), None)
        if day is None:
            return cls.clarify("所选日期不在当前行程内，请确认要修改哪一天。")
        ids = [item.poi.id for item in day.items if item.poi]
        if (op.poi_id and op.poi_id not in ids) or (
            op.after_poi_id and op.after_poi_id not in ids
        ):
            return cls.clarify("所选景点不在指定日期，请确认要修改的景点。")
        if duration and op.kind == "ADJUST_DURATION":
            signal = duration[0]
            prefix = state.message[: signal.start()]
            target = signal["target"]
            named = {
                item.poi.id
                for scheduled_day in state.current.days
                for item in scheduled_day.items
                if item.poi
                and (
                    prefix.endswith(
                        (
                            item.poi.name,
                            f"{item.poi.name}的停留",
                            f"{item.poi.name}停留",
                        )
                    )
                    or f"{item.poi.name}的停留" in target
                )
            }
            if len(named) == 1 and op.poi_id not in named:
                return cls.clarify("请选择要调整停留时间的景点。")
        position = re.search(
            r"(第一个|首个|最后一个|最后一处)(?:的)?景点", state.message
        )
        if position and op.poi_id and ids:
            index = -1 if position[1].startswith("最后") else 0
            if op.poi_id != ids[index]:
                return cls.clarify("请确认要操作的景点。")
        if op.kind in {"REMOVE_POI", "REPLACE_POI"} and op.poi_id in visit_anchors(day):
            return cls.failed(
                "TIME_CONFLICT", "该景点已有时间锚点，无法安全移除或替换。"
            )
        if op.kind == "REMOVE_POI" and len(ids) == 1:
            return cls.failed("LAST_POI", "不能删除当天最后一个景点。")
        if op.kind == "REORDER_POI":
            assert op.poi_ids
            if sorted(op.poi_ids) != sorted(ids):
                return cls.clarify("请只对当天已有景点重新排序。")
            if list(op.poi_ids) == ids:
                return cls.failed("NO_CHANGE", "景点已经按该顺序排列。")
        return {"day": day}

    async def new_poi(self, state: RevisionState, anchor: POI) -> POI | None:
        op = state.operation
        assert op and op.kind in {"ADD_POI", "REPLACE_POI"}
        same_area = (op.kind == "REPLACE_POI" and op.target_name is None) or bool(
            re.search(r"同(?:一)?(?:个)?(?:行政区|区域|片区|区)", state.message)
        )
        district = _district(anchor) if same_area else None
        # Same-district needs a trustworthy basis. Structured adcodes on both
        # sides take precedence over the address-text heuristic — but only a
        # concrete county code (aggregate x00 proves at most a shared city);
        # when neither exists the request is clarified before any search.
        adcode_basis = (
            same_area and anchor.adcode is not None and anchor.adcode[4:6] != "00"
        )
        if same_area and district is None and not adcode_basis:
            return None
        city = state.current.requirements.city
        keyword = op.target_name or op.category
        assert keyword
        try:
            matches = await self.tools.search_pois(keyword, city)
        except AdapterError as error:
            if error.code not in UNAVAILABLE:
                raise
            return None
        occupied = {i.poi.id for d in state.current.days for i in d.items if i.poi}
        valid: list[POI] = []
        inspected = 0
        for hit in matches:
            if hit.id in occupied or (
                op.target_name and not matches_place(hit.name, op.target_name)
            ):
                continue
            occupied.add(hit.id)
            inspected += 1
            try:
                poi = await self.tools.get_poi_detail(hit.id, city)
            except AdapterError as error:
                if error.code not in UNAVAILABLE:
                    raise
            else:
                conflict = _area_conflict(anchor, poi)
                if (
                    valid_poi(poi, hit.id, city)
                    and not is_avoided(
                        poi.name, state.constraints.extracted.avoided_places
                    )
                    and (not op.target_name or matches_place(poi.name, op.target_name))
                    # Same-district basis: structured adcodes when both sides
                    # carry them (definitive cross-district contradiction
                    # rejects; missing or undecided adcode evidence alone
                    # never admits), otherwise the address-prefix rule. With
                    # neither basis the request has already been clarified.
                    and (
                        conflict is False
                        if adcode_basis
                        else not district or _district(poi) == district
                    )
                    and (not op.category or op.category in (poi.category or ""))
                ):
                    valid.append(poi)
            # Bounded detail checks; never expand the query automatically.
            if inspected == 3:
                break
        if not valid or (op.target_name and len(valid) > 1):
            return None
        return min(
            valid,
            key=lambda poi: (
                (poi.coordinate.longitude - anchor.coordinate.longitude) ** 2
                + (poi.coordinate.latitude - anchor.coordinate.latitude) ** 2,
                poi.id,
            ),
        )

    async def execute_operation(self, state: RevisionState) -> Update:
        op, day = state.operation, state.day
        assert op and day
        changed_places = op.kind != "ADJUST_DURATION"
        if not changed_places:
            assert op.poi_id and op.delta_minutes
            updated = adjust_duration(day, op.poi_id, op.delta_minutes)
            self.reused = len(day.transport)
        else:
            visits = [item for item in day.items if item.poi]
            by_id = {item.poi.id: item for item in visits if item.poi}
            if op.kind == "REMOVE_POI":
                assert op.poi_id
                visits.remove(by_id[op.poi_id])
            elif op.kind == "REORDER_POI":
                assert op.poi_ids
                visits = [by_id[identity] for identity in op.poi_ids]
            elif op.kind in {"ADD_POI", "REPLACE_POI"}:
                original = by_id[op.poi_id] if op.poi_id else None
                base = original or (
                    by_id[op.after_poi_id] if op.after_poi_id else visits[-1]
                )
                assert base.poi
                poi = await self.new_poi(state, base.poi)
                if poi is None:
                    return self.clarify(
                        "无法核实符合要求的新景点，请指定更明确的景点或区域。"
                    )
                if original:
                    visits[visits.index(original)] = original.model_copy(
                        update={"poi": poi}
                    )
                else:
                    assert op.minutes
                    position = insertion_index(list(by_id), op.after_poi_id)
                    visits.insert(
                        position,
                        ItineraryItem(
                            kind="visit",
                            poi=poi,
                            start=base.start,
                            end=base.start + timedelta(minutes=op.minutes),
                        ),
                    )
            else:
                raise AssertionError("Unhandled write operation")
            if (
                len(visits)
                > PACES[
                    dict(state.constraints.day_paces).get(
                        day.date, state.current.requirements.pace
                    )
                ][1]
            ):
                return self.failed("PACE", "当天景点数量会超出当前行程节奏。")
            if any(
                not any(
                    item.poi and matches_place(item.poi.name, name)
                    for other in state.current.days
                    for item in (visits if other.date == day.date else other.items)
                )
                for name in state.constraints.extracted.required_places
            ):
                return self.failed("REQUIRED_POI", "修改将移除已有必去景点。")
            cached = {
                (leg.route.origin_id, leg.route.destination_id): leg.route
                for leg in day.transport
            }
            routes: list[RouteResult] = []
            req = state.current.requirements
            for first, second in zip(visits, visits[1:]):
                assert first.poi and second.poi
                route = cached.get((first.poi.id, second.poi.id))
                if route and route.mode in permitted_modes(req):
                    self.reused += 1
                else:
                    route = await routed_leg(self.tools, req, first.poi, second.poi)
                    if route is None:
                        return self.failed(
                            "ROUTE_UNAVAILABLE", "无法核实修改后的相邻路线。"
                        )
                routes.append(route)
            updated = assemble_day(day, visits, routes)
        count("revision_routes_reused", self.reused)
        advice = _advice(state.current, updated, changed_places=changed_places)
        candidate = state.current.model_copy(
            update={
                "days": tuple(
                    updated if d.date == day.date else d for d in state.current.days
                ),
                "budget": budget_for(state.current.requirements, advice),
                "accommodation": advice.accommodation,
            }
        )
        return {"candidate": candidate, "advice": advice}

    async def validate_candidate(self, state: RevisionState) -> Update:
        candidate, day, advice = state.candidate, state.day, state.advice
        assert candidate and day and advice
        if (
            candidate.requirements != state.current.requirements
            or tuple(d.date for d in candidate.days) != state.constraints.dates
            or any(
                old != new
                for old, new in zip(state.current.days, candidate.days)
                if old.date != day.date
            )
        ):
            return self.failed("INVALID_REVISION_DATA")
        seen = set()
        for d in candidate.days:
            for item in d.items:
                if not item.poi:
                    continue
                if item.poi.id in seen or not valid_poi(
                    item.poi, item.poi.id, candidate.requirements.city
                ):
                    return self.failed(
                        "INVALID_REVISION_DATA", "候选行程含重复或无效景点。"
                    )
                if is_avoided(
                    item.poi.name, state.constraints.extracted.avoided_places
                ):
                    return self.failed("AVOIDED_POI", "修改违反已有避开景点约束。")
                seen.add(item.poi.id)
        issues = itinerary_issues(
            candidate,
            state.constraints,
            advice,
            day_paces=dict(state.constraints.day_paces),
        )
        blocking = tuple(issue for issue in issues if issue.severity == "blocking")
        if blocking:
            messages = {
                "TIME_CONFLICT": "修改会与现有时间或餐休安排冲突。",
                "OPENING_CONFLICT": "修改后的访问时间不在已核实的营业时段内。",
                "BUDGET_UNVERIFIABLE": "修改后的费用未知，无法确认满足硬预算。",
                "BUDGET_EXCEEDED": "修改后超出硬预算。",
            }
            code = blocking[0].code
            return {
                "result": RevisionResult(
                    kind="FAILED",
                    failure_code=code,
                    issues=blocking,
                    reply=messages.get(code, "该修改未通过行程校验。"),
                )
            }
        return {
            "result": RevisionResult(
                kind="MODIFY",
                reply="已调整指定日期的行程。",
                itinerary=candidate,
                requirements=candidate.requirements,
                constraints=state.constraints,
                scope=AffectedScope(
                    dates=(day.date,), reason="单日操作", recalculate_budget=True
                ),
                warnings=tuple(i for i in issues if i.date in {None, day.date}),
            )
        }

    async def finalize_result(self, state: RevisionState) -> Update:
        assert state.result
        return {
            "result": state.result.model_copy(
                update={
                    "model_calls": self.task.calls,
                    "tool_calls": self.tools.stats.business_calls,
                    "format_repairs": self.task.format_repairs,
                    "model_tokens_charged": self.task.charged_tokens,
                    "routes_reused": self.reused,
                }
            )
        }


async def revise_trip(
    current: Itinerary,
    constraints: EffectiveConstraints,
    message: str,
    *,
    task_id: str,
    model: ModelClient,
    model_task: ModelTask,
    tools: ToolExecutor,
    context: tuple[ConversationTurn, ...] = (),
    progress: Progress | None = None,
) -> RevisionResult:
    if tools.limits.revision_calls > 20 or tools.limits.search_calls > 8 or not task_id:
        raise ValueError("Revision exceeds task limits or is missing its identity")
    model_task.deadline = min(model_task.deadline, monotonic() + 120)
    model_task.limits = replace(model_task.limits, calls=1, retries=0, format_repairs=0)
    baseline = RevisionConstraints.model_validate(constraints.model_dump())
    state = RevisionState(
        current=current,
        constraints=baseline,
        message=message.strip(),
        context=_context(context),
    )
    async with tools.task(
        model_task.user_id, "revision", model_task.deadline
    ) as domain:
        nodes = RevisionNodes(task_id, model, model_task, domain, progress)
        if not state.message or len(state.message) > 2000:
            return RevisionResult(
                kind="FAILED", reply="消息为空或过长。", failure_code="INVALID_MESSAGE"
            )
        if baseline.request != current.requirements or baseline.dates != tuple(
            day.date for day in current.days
        ):
            return RevisionResult(
                kind="FAILED",
                reply="工作区状态不一致。",
                failure_code="INVALID_BASELINE",
            )
        graph = StateGraph(RevisionState)
        flow = (
            nodes.parse_operation,
            nodes.validate_operation,
            nodes.execute_operation,
            nodes.validate_candidate,
            nodes.finalize_result,
        )
        for node in flow:
            graph.add_node(node.__name__, nodes.tracked(node))
        graph.add_edge(START, "parse_operation")

        def route(state: RevisionState) -> Literal["stop", "continue"]:
            return "stop" if state.result else "continue"

        for before, after in zip(flow[:3], flow[1:4]):
            graph.add_conditional_edges(
                before.__name__,
                route,
                {
                    "stop": "finalize_result",
                    "continue": after.__name__,
                },
            )
        graph.add_edge("validate_candidate", "finalize_result")
        graph.add_edge("finalize_result", END)
        end = RevisionState.model_validate(await graph.compile().ainvoke(state))
        assert end.result
        return end.result
