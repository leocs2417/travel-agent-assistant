"""Read-only, task-scoped revision graph over a formal itinerary."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine
from datetime import UTC, date, datetime
from decimal import Decimal
from time import monotonic
from typing import Protocol, cast

from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError

from app.agent.planning import (
    UNAVAILABLE,
    NodeEvent,
    Progress,
    ask_structured,
    routed_leg,
)
from app.domain.planning import (
    BEIJING,
    DayDraft,
    EffectiveConstraints,
    Itinerary,
    ItineraryDraft,
    Pace,
    Suggestions,
    TravelRequirements,
    ValidationIssue,
    VisitDraft,
    budget_for,
    draft_issues,
    issue,
    itinerary_issues,
    matches_place,
    permitted_modes,
    schedule_day,
    valid_poi,
)
from app.domain.revision import (
    AffectedScope,
    ConversationTurn,
    QueryTopic,
    RevisionConstraints,
    RevisionIntent,
    RevisionPatch,
    RevisionResult,
    RevisionReview,
)
from app.llm.client import ModelClient, ModelTask
from app.tool_resources import AdapterError, ErrorCode, remaining
from app.tools.executor import DomainTools, ToolExecutor
from app.tools.models import POI, RouteResult, same_city

log = logging.getLogger(__name__)
MAX_REPAIRS = 2
MAX_SECONDS = 120
Update = dict[str, object]


class RevisionState(BaseModel):
    current: Itinerary
    constraints: RevisionConstraints
    original_constraints: RevisionConstraints
    message: str
    context: tuple[ConversationTurn, ...] = ()
    intent: RevisionIntent | None = None
    scope: AffectedScope | None = None
    patch: RevisionPatch | None = None
    pool: dict[str, POI] = Field(default_factory=dict)
    routes: dict[tuple[str, str], RouteResult] = Field(default_factory=dict)
    candidate: Itinerary | None = None
    issues: tuple[ValidationIssue, ...] = ()
    warnings: tuple[ValidationIssue, ...] = ()
    repairs: int = 0
    reused: int = 0
    result: RevisionResult | None = None


class RevisionNode(Protocol):
    def __call__(self, state: RevisionState) -> Coroutine[None, None, Update]: ...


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


def _summaries(state: RevisionState) -> object:
    return [
        {
            "date": day.date,
            "theme": day.theme,
            "visits": [
                {
                    "id": item.poi.id,
                    "name": item.poi.name,
                    "start": item.start,
                    "end": item.end,
                }
                for item in day.items
                if item.poi
            ],
        }
        for day in state.current.days
    ]


def _answer(state: RevisionState) -> str:
    assert state.intent
    days = tuple(
        day
        for day in state.current.days
        if not state.intent.dates or day.date in state.intent.dates
    )
    selected: tuple[QueryTopic, ...] = state.intent.query_topics or ("visits",)
    if not days:
        return "当前正式行程中没有对应日期。"
    result = []
    for topic in dict.fromkeys(selected):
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


def _day_paces(state: RevisionState) -> dict[date, Pace]:
    paces = dict(state.constraints.day_paces)
    if state.patch:
        paces.update(
            {day.date: day.pace for day in state.patch.days if day.pace is not None}
        )
    return paces


def _advice(
    current: Itinerary, ids: set[str], requirements: TravelRequirements
) -> Suggestions:
    cost, req = current.budget, current.requirements
    person_days = req.travelers * req.days

    def rate(total: Decimal | None, units: int) -> Decimal | None:
        return total / units if total is not None and units else None

    lodging = current.accommodation
    return Suggestions(
        accommodation=lodging if lodging and lodging.nearby_poi_id in ids else None,
        food=current.food,
        notices=current.notices,
        daily_meals_per_person_cny=rate(cost.meals_total_cny, person_days),
        nightly_room_cny=rate(cost.lodging_total_cny, cost.rooms * cost.lodging_nights),
        daily_local_transport_per_person_cny=(
            rate(cost.city_transport_total_cny, person_days)
            if req.transport == requirements.transport
            else None
        ),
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
        self.task_id, self.model, self.task, self.tools = task_id, model, task, tools
        self.progress = progress
        self.latest: RevisionState | None = None

    def result(self, state: RevisionState, payload: RevisionResult) -> RevisionResult:
        data = payload.model_dump()
        data.update(
            repairs=state.repairs,
            model_calls=self.task.calls,
            tool_calls=self.tools.stats.business_calls,
            format_repairs=self.task.format_repairs,
            model_tokens_charged=self.task.charged_tokens,
            routes_reused=state.reused,
        )
        return RevisionResult.model_validate(data)

    def failed(self, state: RevisionState, code: str) -> RevisionResult:
        return self.result(
            state,
            RevisionResult(
                kind="FAILED",
                reply="未能完成本次修改或问答，原行程保持不变。",
                failure_code=code,
                issues=state.issues,
                warnings=state.warnings,
                scope=state.scope,
            ),
        )

    def tracked(
        self, node: Callable[[RevisionState], Awaitable[Update]]
    ) -> RevisionNode:
        async def run(state: RevisionState) -> Update:
            if node.__name__ == "repair_revision":
                state = state.model_copy(update={"repairs": state.repairs + 1})
            self.latest = state

            def emit(status: str, current: RevisionState) -> None:
                event = NodeEvent(
                    task_id=self.task_id,
                    node=node.__name__,
                    status=status,
                    timestamp=datetime.now(UTC),
                    model_calls=self.task.calls,
                    model_tokens_charged=self.task.charged_tokens,
                    format_repairs=self.task.format_repairs,
                    tool_calls=self.tools.stats.business_calls,
                    keyword_searches=self.tools.stats.keyword_searches,
                    tool_cache_hits=self.tools.stats.cache_hits,
                    validation_errors=len(current.issues),
                    warnings=len(current.warnings),
                    repairs=current.repairs,
                    failure_code=current.result.failure_code
                    if current.result
                    else None,
                )
                log.info(
                    "revision node", extra={"revision": event.model_dump(mode="json")}
                )
                if self.progress:
                    self.progress(event)

            emit("started", state)
            try:
                update = await node(state)
            except asyncio.CancelledError:
                emit("cancelled", state)
                raise
            except AdapterError as error:
                update = {"result": self.failed(state, error.code.value)}
            except (ValidationError, OverflowError, ValueError):
                update = {"result": self.failed(state, "INVALID_REVISION_DATA")}
            self.latest = state.model_copy(update=update)
            emit(
                "failed"
                if self.latest.result and self.latest.result.failure_code
                else "finished",
                self.latest,
            )
            return update

        return run

    async def classify_intent(self, state: RevisionState) -> Update:
        proposal = await ask_structured(
            self.model,
            self.task,
            "classify_intent",
            {
                "message": state.message,
                "history": [t.model_dump() for t in state.context],
                "requirements": state.current.requirements.model_dump(mode="json"),
                "days": _summaries(state),
            },
            RevisionIntent,
        )
        if proposal.fixed_fields or proposal.kind == "UNSUPPORTED":
            return {
                "intent": proposal,
                "result": self.result(
                    state,
                    RevisionResult(
                        kind="UNSUPPORTED",
                        reply="目的地、出发日期、旅行天数或出行人数需要通过新建行程调整。",
                    ),
                ),
            }
        if proposal.kind == "CLARIFY":
            return {
                "intent": proposal,
                "result": self.result(
                    state, RevisionResult(kind="CLARIFY", reply=proposal.question)
                ),
            }
        return {"intent": proposal}

    async def answer_query(self, state: RevisionState) -> Update:
        return {
            "result": self.result(
                state, RevisionResult(kind="QUERY", reply=_answer(state))
            )
        }

    async def resolve_scope(self, state: RevisionState) -> Update:
        intent = state.intent
        assert intent is not None
        old = state.constraints
        if old.extracted.conflict:
            return {"result": self.failed(state, "CONSTRAINT_CONFLICT")}
        fields = intent.requirements.model_dump(exclude_none=True)
        request = TravelRequirements.model_validate(
            state.current.requirements.model_dump() | fields
        )
        requested = set(intent.dates)
        global_schedule = (
            request.pace != old.request.pace
            or request.transport != old.request.transport
        )
        if (
            not requested.issubset(old.dates)
            or len(requested) != len(intent.dates)
            or (global_schedule and requested != set(old.dates))
        ):
            return {"result": self.failed(state, "INVALID_SCOPE")}
        if not requested and not fields and intent.hard_budget_cny is None:
            return {"result": self.failed(state, "INVALID_SCOPE")}
        prior = old.extracted
        caps = [
            value
            for value in (prior.hard_budget_cny, intent.hard_budget_cny)
            if value is not None
        ]
        constraints = RevisionConstraints.model_validate(
            old.model_dump()
            | {
                "request": request,
                "extracted": prior.model_dump()
                | {
                    "required_places": tuple(
                        dict.fromkeys(prior.required_places + intent.required_places)
                    ),
                    "avoided_places": tuple(
                        dict.fromkeys(prior.avoided_places + intent.avoided_places)
                    ),
                    "hard_needs": tuple(
                        dict.fromkeys(prior.hard_needs + intent.hard_needs)
                    ),
                    "hard_budget_cny": min(caps) if caps else None,
                },
                "day_paces": () if request.pace != old.request.pace else old.day_paces,
            }
        )
        scope = AffectedScope(
            dates=tuple(d for d in old.dates if d in requested),
            reason=intent.reason,
            recalculate_budget=True,
        )
        pool = {
            item.poi.id: item.poi
            for day in state.current.days
            for item in day.items
            if item.poi
        }
        routes = {
            (leg.route.origin_id, leg.route.destination_id): leg.route
            for day in state.current.days
            for leg in day.transport
            if request.transport == old.request.transport
        }
        return {
            "constraints": constraints,
            "scope": scope,
            "pool": pool,
            "routes": routes,
        }

    async def propose(self, state: RevisionState, *, repair: bool = False) -> Update:
        assert state.scope is not None and state.intent is not None
        pool = dict(state.pool)
        if not repair and state.scope.dates:
            inspected = set(pool)
            for keyword in dict.fromkeys(state.intent.keywords):
                try:
                    candidates = await self.tools.search_pois(
                        keyword, state.constraints.request.city
                    )
                except AdapterError as error:
                    if error.code not in UNAVAILABLE:
                        raise
                    continue
                ranked = sorted(
                    candidates,
                    key=lambda candidate: not matches_place(candidate.name, keyword),
                )
                distinct = dict.fromkeys(
                    candidate.id
                    for candidate in ranked
                    if candidate.id not in inspected
                    and (
                        candidate.city is None
                        or same_city(candidate.city, state.constraints.request.city)
                    )
                )
                for identity in list(distinct)[:3]:
                    inspected.add(identity)
                    try:
                        poi = await self.tools.get_poi_detail(
                            identity, state.constraints.request.city
                        )
                    except AdapterError as error:
                        if error.code not in UNAVAILABLE:
                            raise
                        continue
                    if valid_poi(poi, identity, state.constraints.request.city):
                        pool[identity] = poi
        patch = await ask_structured(
            self.model,
            self.task,
            "repair_revision" if repair else "revise_itinerary",
            {
                "message": state.message,
                "history": [turn.model_dump() for turn in state.context],
                "constraints": state.constraints.model_dump(mode="json"),
                "scope": state.scope.model_dump(mode="json"),
                "current": _summaries(state),
                "verified_pois": [
                    {"id": poi.id, "name": poi.name} for poi in pool.values()
                ],
                "previous": state.patch.model_dump(mode="json")
                if state.patch
                else None,
                "issues": [issue.model_dump(mode="json") for issue in state.issues],
            },
            RevisionPatch,
        )
        if (
            repair
            and state.patch
            and state.issues
            and all(item.date for item in state.issues)
        ):
            repairs = {item.date for item in state.issues}
            if tuple(day.date for day in patch.days) == state.scope.dates:
                previous = {day.date: day for day in state.patch.days}
                patch = RevisionPatch(
                    days=tuple(
                        day if day.date in repairs else previous.get(day.date, day)
                        for day in patch.days
                    )
                )
        return {
            "patch": patch,
            "pool": pool,
            "candidate": None,
            "issues": (),
            "warnings": (),
            "repairs": state.repairs,
        }

    async def revise_itinerary(self, state: RevisionState) -> Update:
        return await self.propose(state)

    async def repair_revision(self, state: RevisionState) -> Update:
        return await self.propose(state, repair=True)

    async def enrich_changes(self, state: RevisionState) -> Update:
        assert state.patch is not None and state.scope is not None
        if tuple(day.date for day in state.patch.days) != state.scope.dates:
            return {
                "issues": (issue("DATES", "Revise only the approved dates, in order"),)
            }
        proposed = {day.date: day for day in state.patch.days}
        day_paces = _day_paces(state)
        draft = ItineraryDraft(
            days=tuple(
                proposed[day.date]
                if day.date in proposed
                else DayDraft(
                    date=day.date,
                    theme=day.theme,
                    start_hour=10,
                    meal_after=0,
                    visits=tuple(
                        VisitDraft(
                            poi_id=item.poi.id,
                            minutes=round((item.end - item.start).total_seconds() / 60),
                        )
                        for item in day.items
                        if item.poi
                    ),
                )
                for day in state.current.days
            )
        )
        issues = draft_issues(draft, state.constraints, state.pool, day_paces=day_paces)
        if issues:
            return {"issues": issues}
        req = state.constraints.request
        routes = dict(state.routes)
        days = []
        reused = 0
        for old in state.current.days:
            day = proposed.get(old.date)
            if day is None:
                days.append(old)
                continue
            ids = [visit.poi_id for visit in day.visits]
            arrivals = {entry.poi_id: entry.at for entry in day.arrivals}
            if (
                len(arrivals) != len(day.arrivals)
                or not arrivals.keys() <= set(ids)
                or any(
                    at.tzinfo is not None or at.second or at.microsecond
                    for at in arrivals.values()
                )
            ):
                return {
                    "issues": (
                        issue(
                            "TIME_CONFLICT",
                            "Use one local arrival time per selected visit",
                            day=day.date,
                        ),
                    )
                }
            for first, second in zip(ids, ids[1:]):
                cached = routes.get((first, second))
                if cached and cached.mode in permitted_modes(req):
                    reused += 1
                    continue
                leg = await routed_leg(
                    self.tools, req, state.pool[first], state.pool[second]
                )
                if leg is None:
                    return {
                        "issues": (
                            issue(
                                "ROUTE_UNAVAILABLE",
                                "No valid adjacent route",
                                day=day.date,
                                route_ids=(first, second),
                            ),
                        ),
                        "routes": routes,
                    }
                routes[first, second] = leg
            scheduled = schedule_day(
                day, state.pool, routes, old.weather, arrivals=arrivals
            )
            if any(
                item.poi is not None
                and item.poi.id in arrivals
                and item.start.time() != arrivals[item.poi.id]
                for item in scheduled.items
            ):
                return {
                    "issues": (
                        issue(
                            "TIME_CONFLICT",
                            "Requested arrival is incompatible with measured routes",
                            day=day.date,
                        ),
                    ),
                    "routes": routes,
                }
            days.append(scheduled)
        selected = {item.poi.id for day in days for item in day.items if item.poi}
        advice = _advice(state.current, selected, state.constraints.request)
        candidate = Itinerary(
            requirements=req,
            days=tuple(days),
            budget=budget_for(req, advice),
            accommodation=advice.accommodation,
            food=advice.food,
            notices=advice.notices,
        )
        return {"candidate": candidate, "routes": routes, "reused": reused}

    async def validate_revision(self, state: RevisionState) -> Update:
        if state.issues:
            return {}
        assert state.candidate and state.scope
        candidate = state.candidate
        selected = {
            item.poi.id for day in candidate.days for item in day.items if item.poi
        }
        issues = itinerary_issues(
            candidate,
            state.constraints,
            _advice(state.current, selected, state.constraints.request),
            day_paces=_day_paces(state),
        )
        fixed = ("city", "departure", "days", "travelers")
        if any(
            getattr(candidate.requirements, field)
            != getattr(state.current.requirements, field)
            for field in fixed
        ):
            issues += (
                issue("FIXED_CONDITIONS", "Keep the original fixed travel conditions"),
            )
        if any(
            day != old
            for old, day in zip(state.current.days, candidate.days)
            if old.date not in state.scope.dates
        ):
            issues += (issue("DATES", "Preserve all days outside the approved scope"),)
        blocking = tuple(item for item in issues if item.severity == "blocking")
        warnings = tuple(item for item in issues if item.severity == "warning")
        if candidate.budget.total_cny is None:
            warnings += (
                issue(
                    "COSTS_UNKNOWN",
                    "Some estimated costs are unavailable",
                    warning=True,
                ),
            )
        if state.current.accommodation and not candidate.accommodation:
            warnings += (
                issue(
                    "ACCOMMODATION_UNKNOWN",
                    "The previous lodging anchor was removed",
                    warning=True,
                ),
            )
        if blocking:
            return {"issues": blocking, "warnings": warnings}
        review = await ask_structured(
            self.model,
            self.task,
            "revision_validation",
            {
                "message": state.message,
                "history": [turn.model_dump() for turn in state.context],
                "prior": _summaries(state),
                "candidate": candidate.model_dump(mode="json"),
                "constraints": state.constraints.model_dump(mode="json"),
            },
            RevisionReview,
        )
        return {
            "issues": ()
            if review.satisfied
            else (issue("SEMANTIC", review.explanation),),
            "warnings": warnings,
        }

    async def finalize_revision(self, state: RevisionState) -> Update:
        assert state.scope and state.candidate
        candidate = state.candidate
        changes = [
            (before, after)
            for before, after in zip(state.current.days, candidate.days)
            if before != after
        ]
        changed_dates = {after.date for _, after in changes}
        old_paces = dict(state.original_constraints.day_paces)
        new_paces = _day_paces(state)
        changed_dates.update(
            d
            for d in old_paces.keys() | new_paces.keys()
            if old_paces.get(d) != new_paces.get(d)
        )
        actual_dates = tuple(
            day.date for day in candidate.days if day.date in changed_dates
        )
        poi_ids = tuple(
            dict.fromkeys(
                item.poi.id
                for pair in changes
                for day in pair
                for item in day.items
                if item.poi
            )
        )
        route_ids = tuple(
            dict.fromkeys(
                (leg.route.origin_id, leg.route.destination_id)
                for pair in changes
                for day in pair
                for leg in day.transport
            )
        )
        activities = tuple(
            dict.fromkeys(
                item.kind for pair in changes for day in pair for item in day.items
            )
        )
        scope = state.scope.model_copy(
            update={
                "dates": actual_dates,
                "poi_ids": poi_ids,
                "route_ids": route_ids,
                "activity_kinds": activities,
            }
        )
        constraints = state.constraints.model_copy(
            update={"day_paces": tuple(sorted(_day_paces(state).items()))}
        )
        if candidate == state.current and constraints == state.original_constraints:
            return {"result": self.failed(state, "NO_CHANGE")}
        reply = "已生成待提交的修改。"
        for before, after in changes:
            old = [item.poi.name for item in before.items if item.poi]
            new = [item.poi.name for item in after.items if item.poi]
            if old != new:
                reply += f"{after.date} 游览顺序：" + " → ".join(new) + "。"
            else:
                visits = [
                    f"{item.poi.name} {item.start.astimezone(BEIJING):%H:%M}"
                    "（停留 "
                    f"{round((item.end - item.start).total_seconds() / 60)} 分钟）"
                    for item in after.items
                    if item.poi
                ]
                reply += f"{after.date}：" + "、".join(visits) + "。"
        if candidate.requirements != state.current.requirements:
            reply += "已更新旅行需求。"
        if constraints.day_paces != state.original_constraints.day_paces:
            reply += "已更新指定日期的行程节奏。"
        if candidate.budget.total_cny is None:
            reply += "部分费用未知。"
        return {
            "result": self.result(
                state,
                RevisionResult(
                    kind="MODIFY",
                    reply=reply,
                    itinerary=candidate,
                    requirements=candidate.requirements,
                    constraints=constraints,
                    scope=scope,
                    warnings=state.warnings,
                ),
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
    """Return a candidate only. Caller owns the formal workspace and lifecycle."""
    if tools.limits.revision_calls > 20 or tools.limits.search_calls > 8 or not task_id:
        raise ValueError("Revision exceeds task limits or is missing its identity")
    model_task.deadline = min(model_task.deadline, monotonic() + MAX_SECONDS)
    baseline = RevisionConstraints.model_validate(constraints.model_dump())
    state = RevisionState(
        current=current,
        constraints=baseline,
        original_constraints=baseline,
        message=message.strip(),
        context=_context(context),
    )
    async with tools.task(
        model_task.user_id, "revision", model_task.deadline
    ) as domain:
        nodes = RevisionNodes(task_id, model, model_task, domain, progress)
        if not state.message or len(state.message) > 2000:
            return nodes.failed(state, "INVALID_MESSAGE")
        if (
            state.constraints.request != current.requirements
            or state.constraints.dates != tuple(day.date for day in current.days)
        ):
            return nodes.failed(state, "INVALID_BASELINE")
        graph = StateGraph(RevisionState)
        for node in (
            nodes.classify_intent,
            nodes.answer_query,
            nodes.resolve_scope,
            nodes.revise_itinerary,
            nodes.enrich_changes,
            nodes.validate_revision,
            nodes.repair_revision,
            nodes.finalize_revision,
        ):
            graph.add_node(node.__name__, nodes.tracked(node))

        async def failed(current_state: RevisionState) -> Update:
            code = (
                current_state.issues[0].code
                if current_state.issues
                else "REVISION_VALIDATION_FAILED"
            )
            return {"result": nodes.failed(current_state, code)}

        def classify(state: RevisionState) -> str:
            if state.result:
                return END
            assert state.intent
            return "answer_query" if state.intent.kind == "QUERY" else "resolve_scope"

        def validate(state: RevisionState) -> str:
            if state.result:
                return END
            if not state.issues:
                return "finalize_revision"
            if state.repairs >= MAX_REPAIRS or any(
                item.code
                in {
                    "FIXED_CONDITIONS",
                    "BUDGET_UNVERIFIABLE",
                    "BUDGET_EXCEEDED",
                    "BUDGET_SUM",
                }
                for item in state.issues
            ):
                return "failed"
            return "repair_revision"

        graph.add_node("failed", nodes.tracked(failed))
        graph.add_edge(START, "classify_intent")
        graph.add_conditional_edges(
            "classify_intent", classify, [END, "answer_query", "resolve_scope"]
        )
        graph.add_edge("answer_query", END)
        for stage, successor in (
            ("resolve_scope", "revise_itinerary"),
            ("revise_itinerary", "enrich_changes"),
            ("enrich_changes", "validate_revision"),
            ("repair_revision", "enrich_changes"),
        ):

            def advance(state: RevisionState, target: str = successor) -> str:
                return END if state.result else target

            graph.add_conditional_edges(stage, advance, [END, successor])
        graph.add_conditional_edges(
            "validate_revision",
            validate,
            [END, "finalize_revision", "failed", "repair_revision"],
        )
        graph.add_edge("finalize_revision", END)
        graph.add_edge("failed", END)
        try:
            async with asyncio.timeout(
                remaining(model_task.deadline, ErrorCode.TIMEOUT)
            ):
                output = await graph.compile().ainvoke(state, {"recursion_limit": 22})
        except TimeoutError:
            return nodes.failed(nodes.latest or state, "TIMEOUT")
        except AdapterError as error:
            return nodes.failed(nodes.latest or state, error.code.value)
        except GraphRecursionError:
            return nodes.failed(nodes.latest or state, "GRAPH_LIMIT_EXCEEDED")
        return cast(RevisionResult, output["result"])
