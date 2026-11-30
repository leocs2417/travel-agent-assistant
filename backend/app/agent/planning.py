"""Offline-testable LangGraph planning workflow with task-scoped dependencies."""

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable, Coroutine
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from math import hypot, isfinite
from pathlib import Path
from time import monotonic
from typing import Protocol, TypeVar, cast

from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError

from app.domain.planning import (
    BEIJING,
    PACES,
    ConstraintExtraction,
    EffectiveConstraints,
    Itinerary,
    ItineraryDraft,
    PlanningResult,
    SemanticReview,
    Suggestions,
    TravelRequirements,
    ValidationIssue,
    budget_for,
    draft_issues,
    is_avoided,
    issue,
    itinerary_issues,
    matches_place,
    permitted_modes,
    schedule_day,
    valid_poi,
)
from app.llm.client import ModelClient, ModelTask
from app.observation import graph_node, node_event, record
from app.tool_resources import AdapterError, ErrorCode, remaining
from app.tools.executor import DomainTools, ToolExecutor
from app.tools.models import POI, POICandidate, RouteResult, WeatherForecast

log = logging.getLogger(__name__)
PROMPTS = Path(__file__).with_name("prompts")
UNAVAILABLE = {
    ErrorCode.EMPTY_RESULT,
    ErrorCode.INVALID_RESPONSE,
    ErrorCode.INVALID_PARAMS,
    ErrorCode.NETWORK_ERROR,
    ErrorCode.TIMEOUT,
    ErrorCode.RATE_LIMITED,
    ErrorCode.QUOTA_EXCEEDED,
}
NO_REPAIR = {"FIXED_CONDITIONS", "BUDGET_UNVERIFIABLE", "BUDGET_SUM"}
MAX_REPAIRS = 2
HAN_CHARACTER = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")

T = TypeVar("T", bound=BaseModel)


async def ask_structured[T: BaseModel](
    model: ModelClient,
    model_task: ModelTask,
    name: str,
    payload: object,
    schema: type[T],
) -> T:
    prompt = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    return await model.structured(
        model_task,
        [
            {
                "role": "system",
                "content": prompt,
            },
            {
                "role": "user",
                "content": json.dumps(payload, ensure_ascii=False, default=str),
            },
        ],
        schema,
        prompt_id=name,
        prompt_version=sha256(prompt.encode()).hexdigest()[:12],
    )


async def routed_leg(
    tools: DomainTools, requirements: TravelRequirements, origin: POI, destination: POI
) -> RouteResult | None:
    near = (
        hypot(
            origin.coordinate.longitude - destination.coordinate.longitude,
            origin.coordinate.latitude - destination.coordinate.latitude,
        )
        < 0.012
    )
    for mode in permitted_modes(requirements, near):
        try:
            route = await tools.get_route(origin, destination, mode)
        except AdapterError as error:
            if error.code not in UNAVAILABLE:
                raise
            continue
        if (route.origin_id, route.destination_id, route.mode) != (
            origin.id,
            destination.id,
            mode,
        ):
            continue
        if mode != "walking" or route.duration_seconds <= 1800:
            return route
    return None


class PlanningState(BaseModel):
    requirements: TravelRequirements
    constraints: EffectiveConstraints | None = None
    keywords: tuple[str, ...] = ()
    candidates: tuple[POICandidate, ...] = ()
    searched_keywords: tuple[str, ...] = ()
    inspected_ids: frozenset[str] = frozenset()
    replenish: bool = False
    pool: dict[str, POI] = Field(default_factory=dict)
    routes: dict[tuple[str, str], RouteResult] = Field(default_factory=dict)
    weather: WeatherForecast | None = None
    weather_attempted: bool = False
    draft: ItineraryDraft | None = None
    suggestions: Suggestions | None = None
    refresh_suggestions: bool = False
    itinerary: Itinerary | None = None
    issues: tuple[ValidationIssue, ...] = ()
    warnings: tuple[ValidationIssue, ...] = ()
    repairs: int = 0
    result: PlanningResult | None = None


class NodeEvent(BaseModel):
    task_id: str
    node: str
    status: str
    timestamp: datetime
    model_calls: int
    model_tokens_charged: int
    tool_calls: int
    keyword_searches: int
    tool_cache_hits: int
    format_repairs: int
    validation_errors: int
    warnings: int
    repairs: int
    failure_code: str | None = None


class PlanningFailure(Exception):
    pass


Update = dict[str, object]
Progress = Callable[[NodeEvent], None]


class PlanningNode(Protocol):
    def __call__(self, state: PlanningState) -> Coroutine[None, None, Update]: ...


class PlanningNodes:
    def __init__(
        self,
        task_id: str,
        model: ModelClient,
        model_task: ModelTask,
        tools: DomainTools,
        today: date,
        progress: Progress | None,
    ) -> None:
        self.task_id = task_id
        self.model = model
        self.model_task = model_task
        self.tools = tools
        self.today = today
        self.progress = progress
        self.latest: PlanningState | None = None

    async def ask(self, name: str, payload: object, schema: type[T]) -> T:
        return await ask_structured(self.model, self.model_task, name, payload, schema)

    def result(
        self,
        state: PlanningState,
        failure: str | None = None,
        *,
        issues: tuple[ValidationIssue, ...] | None = None,
        repairs: int | None = None,
    ) -> PlanningResult:
        return PlanningResult(
            status="failed" if failure else "success",
            itinerary=None if failure else state.itinerary,
            constraints=None if failure else state.constraints,
            issues=state.issues + state.warnings if issues is None else issues,
            failure_code=failure,
            repairs=state.repairs if repairs is None else repairs,
            model_calls=self.model_task.calls,
            tool_calls=self.tools.stats.business_calls,
            format_repairs=self.model_task.format_repairs,
        )

    def emit(self, name: str, status: str, state: PlanningState) -> None:
        event = NodeEvent(
            task_id=self.task_id,
            node=name,
            status=status,
            timestamp=datetime.now(UTC),
            model_calls=self.model_task.calls,
            model_tokens_charged=self.model_task.charged_tokens,
            tool_calls=self.tools.stats.business_calls,
            keyword_searches=self.tools.stats.keyword_searches,
            tool_cache_hits=self.tools.stats.cache_hits,
            format_repairs=self.model_task.format_repairs,
            validation_errors=sum(item.severity == "blocking" for item in state.issues),
            warnings=sum(
                item.severity == "warning" for item in (*state.issues, *state.warnings)
            ),
            repairs=state.repairs,
            failure_code=state.result.failure_code if state.result else None,
        )
        node_event(
            name,
            status,
            repairs=event.repairs,
            validation_errors=event.validation_errors,
            failure=event.failure_code,
        )
        log.info("planning node", extra={"planning": event.model_dump(mode="json")})
        if self.progress is not None:
            self.progress(event)

    def tracked(
        self,
        node: Callable[[PlanningState], Awaitable[Update]],
    ) -> PlanningNode:
        async def run(state: PlanningState) -> Update:
            name = node.__name__
            self.latest = state
            self.emit(name, "started", state)
            context_token = graph_node.set(name)
            try:
                update = await node(state)
            except asyncio.CancelledError:
                self.emit(name, "cancelled", state)
                raise
            except AdapterError as error:
                update = {"result": self.result(state, error.code.value)}
            except PlanningFailure as error:
                update = {"result": self.result(state, str(error))}
            except (ValidationError, OverflowError):
                update = {"result": self.result(state, "INVALID_PLAN_DATA")}
            finally:
                graph_node.reset(context_token)
            updated = state.model_copy(update=update)
            self.latest = updated
            self.emit(
                name,
                "failed"
                if updated.result and updated.result.status == "failed"
                else "finished",
                updated,
            )
            return update

        return run

    async def normalize_requirements(self, state: PlanningState) -> Update:
        req = state.requirements
        if req.departure < self.today:
            raise PlanningFailure("DEPARTURE_IN_PAST")
        dates = tuple(req.departure + timedelta(days=i) for i in range(req.days))
        empty = ConstraintExtraction(
            required_places=(),
            avoided_places=(),
            hard_needs=(),
            extra_interests=(),
            keywords=(),
            hard_budget_cny=None,
            conflict=False,
        )
        detected = empty
        if req.notes.strip():
            detected = await self.ask(
                "normalize", req.model_dump(mode="json"), ConstraintExtraction
            )
        if detected.conflict or any(
            is_avoided(name, detected.avoided_places)
            for name in detected.required_places
        ):
            raise PlanningFailure("HARD_CONSTRAINT_CONFLICT")
        if detected.hard_budget_cny == 0:
            raise PlanningFailure("HARD_CONSTRAINT_CONFLICT")
        constraints = EffectiveConstraints(request=req, extracted=detected, dates=dates)
        # Reserve a generic keyword even when explicit POIs consume the rest.
        keywords = tuple(
            dict.fromkeys(
                (
                    *detected.required_places,
                    *req.interests,
                    *detected.keywords,
                    "景点",
                    *detected.extra_interests,
                )
            )
        )
        return {"constraints": constraints, "keywords": keywords}

    async def retrieve_pois(self, state: PlanningState) -> Update:
        c = state.constraints
        assert c is not None
        req = c.request
        count, _, _ = PACES[req.pace]
        target = max(
            req.days * count + min(req.days, 3), len(c.extracted.required_places)
        )
        seen = {value.id: value for value in state.candidates}
        pool = dict(state.pool)
        inspected = set(state.inspected_ids)
        searched = list(state.searched_keywords)
        if state.replenish:
            target = max(target, len(pool) + 2)
        search_terms = tuple(dict.fromkeys((*state.keywords, "公园", "博物馆")))
        for keyword in search_terms:
            if keyword in searched:
                continue
            if self.required_met(c, pool) and (
                len(pool) >= target
                or len(pool) >= req.days
                and keyword not in state.keywords
            ):
                break
            if self.tools.remaining_searches <= 0 or self.tools.remaining_calls <= 0:
                break
            searched.append(keyword)
            try:
                rows = await self.tools.search_pois(keyword, req.city)
            except AdapterError as error:
                if error.code not in {
                    ErrorCode.EMPTY_RESULT,
                    ErrorCode.INVALID_RESPONSE,
                }:
                    raise
                continue
            for row in rows:
                if not is_avoided(row.name, c.extracted.avoided_places):
                    seen.setdefault(row.id, row)
            ordered = sorted(
                seen.values(),
                key=lambda value: (
                    not any(
                        matches_place(value.name, name)
                        for name in c.extracted.required_places
                    ),
                    not any(
                        term in value.name
                        for term in (*req.interests, *c.extracted.extra_interests)
                    ),
                ),
            )
            # Reserve calls for enrichment unless more verified POIs are required.
            reserved = req.days * (count - 1) + 1
            for row in ordered:
                if row.id in inspected:
                    continue
                need = any(
                    matches_place(row.name, name)
                    for name in c.extracted.required_places
                )
                if len(pool) >= target and not need:
                    break
                if self.tools.remaining_calls <= (
                    0 if need or len(pool) < req.days else reserved
                ):
                    break
                inspected.add(row.id)
                try:
                    detail = await self.tools.get_poi_detail(row.id, req.city)
                except AdapterError as error:
                    if error.code not in {
                        ErrorCode.EMPTY_RESULT,
                        ErrorCode.INVALID_RESPONSE,
                    }:
                        raise
                    continue
                if valid_poi(detail, row.id, req.city) and not is_avoided(
                    detail.name, c.extracted.avoided_places
                ):
                    pool[row.id] = detail
        if len(pool) < req.days or not self.required_met(c, pool):
            reason = (
                ErrorCode.TOOL_BUDGET_EXCEEDED
                if self.tools.remaining_calls <= 0
                else "INSUFFICIENT_VERIFIED_POIS"
            )
            return {
                "candidates": tuple(seen.values()),
                "pool": pool,
                "result": self.result(state, reason),
            }
        return {
            "candidates": tuple(seen.values()),
            "pool": pool,
            "searched_keywords": tuple(searched),
            "inspected_ids": frozenset(inspected),
        }

    @staticmethod
    def required_met(c: EffectiveConstraints, pool: dict[str, POI]) -> bool:
        return all(
            any(matches_place(point.name, name) for point in pool.values())
            for name in c.extracted.required_places
        )

    def pool_input(self, state: PlanningState) -> list[dict[str, object]]:
        return [
            p.model_dump(mode="json", include={"id", "name", "address", "coordinate"})
            for p in state.pool.values()
        ]

    async def draft_for(
        self,
        state: PlanningState,
        dates: tuple[date, ...],
        excluded: set[str] | None = None,
    ) -> ItineraryDraft:
        c = state.constraints
        assert c is not None
        return await self.ask(
            "draft",
            {
                "constraints": c.model_dump(mode="json"),
                "dates": dates,
                "verified_pois": self.pool_input(state),
                "excluded_ids": sorted(excluded or set()),
                "issues": [i.model_dump(mode="json") for i in state.issues],
                "previous_draft": {
                    "days": [
                        day.model_dump(mode="json")
                        for day in state.draft.days
                        if day.date in dates
                    ]
                }
                if state.draft
                else None,
            },
            ItineraryDraft,
        )

    async def draft_itinerary(self, state: PlanningState) -> Update:
        assert state.constraints is not None
        if state.replenish:
            return await self.apply_repair(state, state.repairs)
        return {"draft": await self.draft_for(state, state.constraints.dates)}

    async def enrich_itinerary(self, state: PlanningState) -> Update:
        c, draft = state.constraints, state.draft
        assert c is not None and draft is not None
        issues = draft_issues(draft, c, state.pool)
        if issues:
            return {"issues": issues, "itinerary": None}
        routes = dict(state.routes)
        active_ids: set[str] = set()
        for day in draft.days:
            active_ids.update(x.poi_id for x in day.visits)
            ids = [visit.poi_id for visit in day.visits]
            for first, second in zip(ids, ids[1:]):
                if (first, second) in routes:
                    continue
                origin, destination = state.pool[first], state.pool[second]
                route = await routed_leg(self.tools, c.request, origin, destination)
                if route is not None:
                    routes[first, second] = route
                else:
                    issues += (
                        issue(
                            "ROUTE_UNAVAILABLE",
                            "Replace the leg or regroup the visits",
                            day=day.date,
                            route_ids=(first, second),
                        ),
                    )
        weather = state.weather
        if not state.weather_attempted and not issues:
            try:
                weather = await self.tools.get_weather(c.request.city)
            except AdapterError:
                # Forecast availability is optional; finalization records missing dates.
                pass
        if issues:
            return {"issues": issues, "routes": routes, "itinerary": None}
        advice = state.suggestions
        if advice is None or state.refresh_suggestions:
            advice = await self.ask(
                "suggestions",
                {
                    "city": c.request.city,
                    "dates": c.dates,
                    "interests": c.request.interests,
                    "verified_sites": [
                        p for p in self.pool_input(state) if p["id"] in active_ids
                    ],
                },
                Suggestions,
            )
        # Optional advice can be omitted without affecting the validated itinerary.
        advice = advice.model_copy(
            update={
                "food": tuple(
                    item
                    for item in advice.food
                    if HAN_CHARACTER.search(item.dish)
                    and HAN_CHARACTER.search(item.reason)
                ),
                "notices": tuple(
                    note for note in advice.notices if HAN_CHARACTER.search(note)
                ),
            }
        )
        if advice.accommodation:
            anchor = state.pool.get(advice.accommodation.nearby_poi_id)
            if (
                anchor is None
                or anchor.id not in active_ids
                or advice.accommodation.area not in anchor.address
            ):
                advice = advice.model_copy(update={"accommodation": None})
        return {
            "issues": (),
            "routes": routes,
            "weather": weather,
            "weather_attempted": True,
            "suggestions": advice,
            "refresh_suggestions": False,
            "itinerary": None,
        }

    async def finalize_itinerary(self, state: PlanningState) -> Update:
        if state.issues:
            return {"itinerary": None}
        c, draft, advice = state.constraints, state.draft, state.suggestions
        assert c is not None and draft is not None and advice is not None
        weather = (
            {row.date: row for row in state.weather.forecast} if state.weather else {}
        )
        days = tuple(
            schedule_day(day, state.pool, state.routes, weather.get(day.date))
            for day in draft.days
        )
        budget = budget_for(c.request, advice)
        warnings = [
            issue(
                "WEATHER_UNKNOWN",
                "Forecast unavailable for this date",
                day=day.date,
                warning=True,
            )
            for day in days
            if day.weather is None
        ]
        if advice.accommodation is None:
            warnings.append(
                issue(
                    "ACCOMMODATION_UNKNOWN", "Insufficient area evidence", warning=True
                )
            )
        if not advice.food:
            warnings.append(
                issue("FOOD_UNKNOWN", "No suitable dish suggestion", warning=True)
            )
        if budget.unknown_categories:
            warnings.append(
                issue(
                    "COSTS_UNKNOWN",
                    "Some prices are unknown; subtotal is incomplete",
                    warning=True,
                )
            )
        return {
            "itinerary": Itinerary(
                requirements=c.request,
                days=days,
                budget=budget,
                accommodation=advice.accommodation,
                food=advice.food,
                notices=advice.notices,
            ),
            "warnings": tuple(warnings),
        }

    async def validate_itinerary(self, state: PlanningState) -> Update:
        issues = state.issues
        refresh_suggestions = False
        if state.itinerary is not None:
            c, advice = state.constraints, state.suggestions
            assert c is not None and advice is not None
            issues += itinerary_issues(state.itinerary, c, advice)
            if not any(i.severity == "blocking" for i in issues):
                verdict = await self.ask(
                    "validate",
                    {
                        "constraints": c.model_dump(mode="json"),
                        "itinerary": state.itinerary.model_dump(mode="json"),
                    },
                    SemanticReview,
                )
                refresh_suggestions = not verdict.advice_in_scope
                hard_failed = bool(
                    c.extracted.hard_needs or c.request.notes.strip()
                ) and (not verdict.hard_needs_satisfied)
                blocking = (
                    hard_failed
                    or not verdict.arrangement_reasonable
                    or not verdict.advice_in_scope
                )
                warning = not all(
                    (
                        verdict.preferences_matched,
                        verdict.pace_matched,
                        verdict.accommodation_reasonable,
                    )
                )
                if blocking or warning:
                    affected = tuple(
                        day for day in verdict.affected_dates if day in c.dates
                    )
                    for day in affected or (None,):
                        issues += (
                            issue(
                                "SEMANTIC",
                                verdict.explanation,
                                day=day,
                                warning=not blocking,
                            ),
                        )
        blocking_issues = tuple(i for i in issues if i.severity == "blocking")
        if blocking_issues:
            if state.repairs >= MAX_REPAIRS or any(
                i.code in NO_REPAIR for i in blocking_issues
            ):
                return {
                    "issues": issues,
                    "result": self.result(
                        state, blocking_issues[0].code, issues=issues + state.warnings
                    ),
                }
            return {"issues": issues, "refresh_suggestions": refresh_suggestions}
        assert state.itinerary is not None
        return {
            "issues": issues,
            "result": self.result(state, issues=issues + state.warnings),
        }

    async def repair_itinerary(self, state: PlanningState) -> Update:
        assert state.draft is not None
        repairs = state.repairs + 1
        if (
            any(i.code == "ROUTE_UNAVAILABLE" for i in state.issues)
            and len(state.pool) <= 1 + sum(len(day.visits) for day in state.draft.days)
            and self.tools.remaining_calls >= 3
            and self.tools.remaining_searches > 0
        ):
            remaining_keywords = tuple(
                dict.fromkeys((*state.keywords, "公园", "博物馆"))
            )
            if any(word not in state.searched_keywords for word in remaining_keywords):
                return {
                    "repairs": repairs,
                    "keywords": remaining_keywords,
                    "replenish": True,
                }
        return await self.apply_repair(state, repairs)

    async def apply_repair(self, state: PlanningState, repairs: int) -> Update:
        c, draft = state.constraints, state.draft
        assert c is not None and draft is not None
        blocking = [i for i in state.issues if i.severity == "blocking"]
        affected = {i.date for i in blocking}
        if None in affected or tuple(day.date for day in draft.days) != c.dates:
            affected = set(c.dates)
        requested = tuple(day for day in c.dates if day in affected)
        preserved = {day.date: day for day in draft.days if day.date not in affected}
        excluded = {visit.poi_id for day in preserved.values() for visit in day.visits}
        try:
            replacement = await self.draft_for(state, requested, excluded)
        except AdapterError as error:
            return {
                "repairs": repairs,
                "result": self.result(state, error.code.value, repairs=repairs),
            }
        proposed = {day.date: day for day in replacement.days}
        missing = set(requested) - proposed.keys()
        duplicates = len(proposed) != len(replacement.days)
        foreign = proposed.keys() - set(c.dates)
        modified_preserved = {
            day
            for day in proposed.keys() & preserved.keys()
            if proposed[day] != preserved[day]
        }
        if missing or duplicates or foreign or modified_preserved:
            diagnostics = {
                "requested_count": len(requested),
                "proposed_count": len(replacement.days),
                "missing_count": len(missing),
                "has_duplicates": duplicates,
                "foreign_count": len(foreign),
                "changed_preserved_count": len(modified_preserved),
            }
            record("planning_repair_date_mismatch", **diagnostics)
            log.warning("planning repair date mismatch %s", diagnostics)
            return {
                "repairs": repairs,
                "result": self.result(state, "INVALID_REPAIR_DATES", repairs=repairs),
            }
        # Only requested dates are merged. Exact echoes of preserved days are inert.
        merged = preserved | {day: proposed[day] for day in requested}
        return {
            "draft": ItineraryDraft(days=tuple(merged[day] for day in c.dates)),
            "repairs": repairs,
            "replenish": False,
            "issues": (),
            "warnings": (),
            "itinerary": None,
        }


async def plan_trip(
    requirements: TravelRequirements,
    *,
    task_id: str,
    model: ModelClient,
    model_task: ModelTask,
    tools: ToolExecutor,
    progress: Progress | None = None,
    today: date | None = None,
) -> PlanningResult:
    """Run one graph under the ModelTask deadline and budget."""
    if not task_id or not isfinite(model_task.deadline):
        raise ValueError("A task ID and finite deadline are required")
    if tools.limits.plan_calls > 80 or tools.limits.search_calls > 8:
        raise ValueError("Planning tools exceed the approved task limits")
    if model_task.deadline <= monotonic():
        return PlanningResult(status="failed", failure_code="TIMEOUT")
    async with tools.task(
        model_task.user_id, "plan", model_task.deadline
    ) as domain_tools:
        nodes = PlanningNodes(
            task_id,
            model,
            model_task,
            domain_tools,
            today or datetime.now(BEIJING).date(),
            progress,
        )
        graph = StateGraph(PlanningState)
        sequence = (
            nodes.normalize_requirements,
            nodes.retrieve_pois,
            nodes.draft_itinerary,
            nodes.enrich_itinerary,
            nodes.finalize_itinerary,
            nodes.validate_itinerary,
            nodes.repair_itinerary,
        )
        for node in sequence:
            graph.add_node(node.__name__, nodes.tracked(node))
        graph.add_edge(START, "normalize_requirements")

        def done(state: PlanningState) -> bool:
            return state.result is not None

        next_nodes = (
            "retrieve_pois",
            "draft_itinerary",
            "enrich_itinerary",
            "finalize_itinerary",
            "validate_itinerary",
            "repair_itinerary",
        )
        for node, successor in zip(sequence[:-1], next_nodes):
            graph.add_conditional_edges(
                node.__name__, done, {True: END, False: successor}
            )

        def after_repair(state: PlanningState) -> str:
            if state.result is not None:
                return END
            return "retrieve_pois" if state.replenish else "enrich_itinerary"

        graph.add_conditional_edges(
            "repair_itinerary", after_repair, [END, "retrieve_pois", "enrich_itinerary"]
        )
        try:
            async with asyncio.timeout(
                remaining(model_task.deadline, ErrorCode.TIMEOUT)
            ):
                final = await graph.compile().ainvoke(
                    PlanningState(requirements=requirements),
                    {"recursion_limit": 24},
                )
        except TimeoutError:
            return nodes.result(
                nodes.latest or PlanningState(requirements=requirements), "TIMEOUT"
            )
        except AdapterError as error:
            return nodes.result(
                nodes.latest or PlanningState(requirements=requirements), error.code
            )
        except GraphRecursionError:
            return nodes.result(
                nodes.latest or PlanningState(requirements=requirements),
                "GRAPH_LIMIT_EXCEEDED",
            )
        return cast(PlanningResult, final["result"])
