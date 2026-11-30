"""Travel planning contracts and deterministic business rules."""

from datetime import date as LocalDate
from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
)
from pydantic_core import PydanticCustomError

from app.domain.cities import city_choices
from app.domain.opening import visit_within_opening
from app.tools.models import POI, Mode, RouteResult, WeatherDay, same_city

BEIJING = ZoneInfo("Asia/Shanghai")
ShortText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)
]
ReviewExplanation = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)
]
Money = Annotated[
    Decimal, Field(ge=0, max_digits=10, decimal_places=2, allow_inf_nan=False)
]
Pace = Literal["relaxed", "moderate", "packed"]
PACES: dict[Pace, tuple[int, int, int]] = {
    "relaxed": (2, 3, 18),
    "moderate": (3, 4, 20),
    "packed": (4, 5, 21),
}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TravelRequirements(Contract):
    city: str

    @field_validator("city")
    @classmethod
    def recognized_city(cls, value: str) -> str:
        choices = city_choices(value)
        if len(choices) > 1:
            raise PydanticCustomError(
                "city_ambiguous",
                "城市名称有歧义，请明确选择：{choices}",
                {"choices": "、".join(choices)},
            )
        if not choices:
            raise PydanticCustomError(
                "city_not_supported", "请输入一个有效的中国大陆城市"
            )
        return choices[0]

    departure: LocalDate
    days: Annotated[int, Field(strict=True, ge=1, le=7)]
    travelers: Annotated[int, Field(strict=True, ge=1)] = 1
    budget_cny: (
        Annotated[
            Decimal, Field(gt=0, max_digits=10, decimal_places=2, allow_inf_nan=False)
        ]
        | None
    ) = None
    transport: Literal["transit", "driving", "any"] = "transit"
    pace: Pace = "moderate"
    interests: tuple[
        Literal["自然风光", "历史文化", "特色美食", "城市漫步", "休闲放松", "购物"], ...
    ] = Field(default=(), max_length=6)
    notes: Annotated[str, Field(max_length=1000)] = ""


class ConstraintExtraction(Contract):
    required_places: tuple[ShortText, ...] = Field(max_length=7)
    avoided_places: tuple[ShortText, ...] = Field(max_length=12)
    hard_needs: tuple[ShortText, ...] = Field(max_length=8)
    extra_interests: tuple[ShortText, ...] = Field(max_length=6)
    keywords: tuple[ShortText, ...] = Field(max_length=4)
    hard_budget_cny: Money | None
    conflict: bool


class EffectiveConstraints(Contract):
    request: TravelRequirements
    extracted: ConstraintExtraction
    dates: tuple[LocalDate, ...]


class VisitDraft(Contract):
    poi_id: ShortText
    minutes: Annotated[int, Field(ge=15, le=360)]


class DayDraft(Contract):
    date: LocalDate
    theme: ShortText
    start_hour: Annotated[int, Field(ge=8, le=11)]
    meal_after: Annotated[int, Field(ge=0, le=5)]
    visits: tuple[VisitDraft, ...] = Field(min_length=1, max_length=5)


class ItineraryDraft(Contract):
    days: tuple[DayDraft, ...] = Field(min_length=1, max_length=7)


class AccommodationSuggestion(Contract):
    area: ShortText
    reason: ShortText
    nearby_poi_id: ShortText


class FoodSuggestion(Contract):
    dish: ShortText
    reason: ShortText


class Suggestions(Contract):
    accommodation: AccommodationSuggestion | None
    food: tuple[FoodSuggestion, ...] = Field(max_length=5)
    notices: tuple[ShortText, ...] = Field(max_length=5)
    daily_meals_per_person_cny: Money | None
    nightly_room_cny: Money | None
    daily_local_transport_per_person_cny: Money | None


class ItineraryItem(Contract):
    kind: Literal["visit", "meal", "rest"]
    start: datetime
    end: datetime
    poi: POI | None = None


class TransportSegment(Contract):
    route: RouteResult
    start: datetime
    end: datetime


class DailyItinerary(Contract):
    date: LocalDate
    theme: str
    items: tuple[ItineraryItem, ...]
    transport: tuple[TransportSegment, ...]
    weather: WeatherDay | None = None


class BudgetBreakdown(Contract):
    currency: Literal["CNY"] = "CNY"
    estimated: Literal[True] = True
    ticket_total_cny: Money | None = None
    meals_total_cny: Money | None
    lodging_total_cny: Money | None
    city_transport_total_cny: Money | None
    lodging_nights: int
    rooms: int
    known_subtotal_cny: Decimal
    known_subtotal_per_person_cny: Decimal
    total_cny: Decimal | None
    unknown_categories: tuple[str, ...]


class Itinerary(Contract):
    requirements: TravelRequirements
    days: tuple[DailyItinerary, ...]
    budget: BudgetBreakdown
    accommodation: AccommodationSuggestion | None
    food: tuple[FoodSuggestion, ...]
    notices: tuple[str, ...]


IssueCode = Literal[
    "FIXED_CONDITIONS",
    "DATES",
    "UNKNOWN_POI",
    "CITY",
    "DUPLICATE",
    "REQUIRED_POI",
    "AVOIDED_POI",
    "ROUTE_UNAVAILABLE",
    "TIME_CONFLICT",
    "BUDGET_SUM",
    "BUDGET_UNVERIFIABLE",
    "BUDGET_EXCEEDED",
    "PACE",
    "SEMANTIC",
    "WEATHER_UNKNOWN",
    "ACCOMMODATION_UNKNOWN",
    "COSTS_UNKNOWN",
    "OPENING_UNVERIFIED",
    "OPENING_CONFLICT",
    "FOOD_UNKNOWN",
]


class ValidationIssue(Contract):
    code: IssueCode
    severity: Literal["blocking", "warning"]
    date: LocalDate | None = None
    poi_id: str | None = None
    route_ids: tuple[str, str] | None = None
    suggestion: ReviewExplanation

    @field_validator("suggestion")
    @classmethod
    def limit_non_semantic_suggestion(cls, value: str, info: ValidationInfo) -> str:
        if info.data.get("code") != "SEMANTIC" and len(value) > 160:
            raise ValueError("Non-semantic suggestions must not exceed 160 characters")
        return value


class SemanticReview(Contract):
    hard_needs_satisfied: bool
    preferences_matched: bool
    pace_matched: bool
    accommodation_reasonable: bool
    arrangement_reasonable: bool
    advice_in_scope: bool
    affected_dates: tuple[LocalDate, ...] = Field(max_length=7)
    explanation: ReviewExplanation


class PlanningResult(Contract):
    status: Literal["success", "failed"]
    itinerary: Itinerary | None = None
    constraints: EffectiveConstraints | None = None
    issues: tuple[ValidationIssue, ...] = ()
    failure_code: str | None = None
    repairs: int = 0
    model_calls: int = 0
    format_repairs: int = 0
    tool_calls: int = 0


def name_key(name: str) -> str:
    return "".join(name.casefold().split())


def matches_place(name: str, reference: str) -> bool:
    return name_key(name) == name_key(reference)


def is_avoided(name: str, references: tuple[str, ...]) -> bool:
    return any(name_key(reference) in name_key(name) for reference in references)


def budget_for(req: TravelRequirements, advice: Suggestions) -> BudgetBreakdown:
    nights = req.days - 1
    rooms = (req.travelers + 1) // 2 if nights else 0
    meals = advice.daily_meals_per_person_cny
    transport = advice.daily_local_transport_per_person_cny
    lodging = advice.nightly_room_cny
    costs = {
        "tickets": None,
        "meals": meals * req.days * req.travelers if meals is not None else None,
        "lodging": Decimal(0)
        if not nights
        else (lodging * nights * rooms if lodging is not None else None),
        "city_transport": transport * req.days * req.travelers
        if transport is not None
        else None,
    }
    subtotal = sum(
        (amount for amount in costs.values() if amount is not None), Decimal(0)
    )
    unknown = tuple(kind for kind, amount in costs.items() if amount is None)
    return BudgetBreakdown(
        meals_total_cny=costs["meals"],
        lodging_total_cny=costs["lodging"],
        city_transport_total_cny=costs["city_transport"],
        lodging_nights=nights,
        rooms=rooms,
        known_subtotal_cny=subtotal,
        known_subtotal_per_person_cny=(subtotal / req.travelers).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        ),
        total_cny=None if unknown else subtotal,
        unknown_categories=unknown,
    )


def permitted_modes(
    req: TravelRequirements, walking_first: bool = False
) -> tuple[Mode, ...]:
    if req.transport == "transit":
        return ("walking", "transit") if walking_first else ("transit", "walking")
    if req.transport == "driving":
        return ("walking", "driving") if walking_first else ("driving", "walking")
    return (
        ("walking", "transit", "driving")
        if walking_first
        else ("transit", "driving", "walking")
    )


def schedule_day(
    draft: DayDraft,
    pool: dict[str, POI],
    routes: dict[tuple[str, str], RouteResult],
    weather: WeatherDay | None,
    *,
    arrivals: dict[str, time] | None = None,
) -> DailyItinerary:
    now = datetime.combine(draft.date, time(draft.start_hour), BEIJING)
    items: list[ItineraryItem] = []
    transport: list[TransportSegment] = []

    def add(
        kind: Literal["visit", "meal", "rest"], minutes: int, poi: POI | None = None
    ) -> None:
        nonlocal now
        end = now + timedelta(minutes=minutes)
        items.append(ItineraryItem(kind=kind, start=now, end=end, poi=poi))
        now = end

    for index, visit in enumerate(draft.visits):
        if index == draft.meal_after:
            now = max(now, datetime.combine(draft.date, time(11, 30), BEIJING))
            add("meal", 45)
        if index:
            route = routes[draft.visits[index - 1].poi_id, visit.poi_id]
            end = now + timedelta(seconds=route.duration_seconds)
            transport.append(TransportSegment(route=route, start=now, end=end))
            now = end
        if arrivals and visit.poi_id in arrivals:
            now = max(
                now, datetime.combine(draft.date, arrivals[visit.poi_id], BEIJING)
            )
        add("visit", visit.minutes, pool[visit.poi_id])
        if visit.minutes >= 120 and index + 1 < len(draft.visits):
            add("rest", 15)
    if draft.meal_after == len(draft.visits):
        now = max(now, datetime.combine(draft.date, time(11, 30), BEIJING))
        add("meal", 45)
    return DailyItinerary(
        date=draft.date,
        theme=draft.theme,
        items=tuple(items),
        transport=tuple(transport),
        weather=weather,
    )


def valid_poi(poi: POI, requested_id: str, city: str) -> bool:
    return bool(
        poi.id == requested_id
        and poi.id.strip()
        and poi.name.strip()
        and poi.address.strip()
        and same_city(poi.city, city)
        and -180 <= poi.coordinate.longitude <= 180
        and -90 <= poi.coordinate.latitude <= 90
    )


def issue(
    code: IssueCode,
    suggestion: str,
    *,
    day: LocalDate | None = None,
    poi_id: str | None = None,
    route_ids: tuple[str, str] | None = None,
    warning: bool = False,
) -> ValidationIssue:
    return ValidationIssue(
        code=code,
        severity="warning" if warning else "blocking",
        date=day,
        poi_id=poi_id,
        route_ids=route_ids,
        suggestion=suggestion,
    )


def draft_issues(
    draft: ItineraryDraft,
    constraints: EffectiveConstraints,
    pool: dict[str, POI],
    *,
    day_paces: dict[LocalDate, Pace] | None = None,
) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    if tuple(day.date for day in draft.days) != constraints.dates:
        issues.append(issue("DATES", "Use exactly the requested dates in order"))
    seen: set[str] = set()
    admitted: list[POI] = []
    for day in draft.days:
        if (
            day.meal_after > len(day.visits)
            or len(day.visits)
            > PACES[(day_paces or {}).get(day.date, constraints.request.pace)][1]
        ):
            issues.append(
                issue(
                    "TIME_CONFLICT",
                    "Adjust meal placement or visit count",
                    day=day.date,
                )
            )
        for visit in day.visits:
            identity = visit.poi_id
            point = pool.get(identity)
            if identity in seen:
                issues.append(
                    issue(
                        "DUPLICATE",
                        "Replace the repeated POI",
                        day=day.date,
                        poi_id=identity,
                    )
                )
            seen.add(identity)
            if point is None:
                issues.append(
                    issue(
                        "UNKNOWN_POI",
                        "Use a verified POI ID",
                        day=day.date,
                        poi_id=identity,
                    )
                )
            elif not valid_poi(point, identity, constraints.request.city):
                issues.append(
                    issue(
                        "CITY",
                        "Use a complete POI in the destination city",
                        day=day.date,
                        poi_id=identity,
                    )
                )
            elif is_avoided(point.name, constraints.extracted.avoided_places):
                issues.append(
                    issue(
                        "AVOIDED_POI",
                        "Remove the prohibited POI",
                        day=day.date,
                        poi_id=identity,
                    )
                )
            else:
                admitted.append(point)
    for name in constraints.extracted.required_places:
        if not any(matches_place(p.name, name) for p in admitted):
            issues.append(issue("REQUIRED_POI", f"Include required place: {name}"))
    return tuple(issues)


def itinerary_issues(
    itinerary: Itinerary,
    constraints: EffectiveConstraints,
    advice: Suggestions,
    *,
    day_paces: dict[LocalDate, Pace] | None = None,
) -> tuple[ValidationIssue, ...]:
    issues = []
    if itinerary.requirements != constraints.request:
        issues.append(issue("FIXED_CONDITIONS", "Keep the submitted form conditions"))
    if tuple(day.date for day in itinerary.days) != constraints.dates:
        issues.append(issue("DATES", "Use exactly the requested dates"))
    if itinerary.budget != budget_for(constraints.request, advice):
        issues.append(issue("BUDGET_SUM", "Recalculate the budget totals"))
    cost = itinerary.budget
    hard_cap = constraints.extracted.hard_budget_cny
    if hard_cap is not None:
        if cost.known_subtotal_cny > hard_cap:
            issues.append(
                issue("BUDGET_EXCEEDED", "Known estimated subtotal exceeds hard cap")
            )
        elif cost.total_cny is None:
            issues.append(
                issue("BUDGET_UNVERIFIABLE", "Unknown costs prevent verifying hard cap")
            )
    target = constraints.request.budget_cny
    if target is not None and cost.known_subtotal_cny > target:
        issues.append(
            issue(
                "BUDGET_EXCEEDED",
                "Known estimated subtotal exceeds budget target",
                warning=True,
            )
        )
    for day in itinerary.days:
        timeline = sorted(
            [(x.start, x.end) for x in day.items]
            + [(leg.start, leg.end) for leg in day.transport],
            key=lambda t: t[0],
        )
        cutoff = datetime.combine(
            day.date,
            time(PACES[(day_paces or {}).get(day.date, constraints.request.pace)][2]),
            BEIJING,
        )
        visits = [x for x in day.items if x.poi is not None]
        meals = [x for x in day.items if x.kind == "meal"]
        invalid_time = (
            not timeline
            or timeline[-1][1] > cutoff
            or any(start.date() != day.date or end <= start for start, end in timeline)
            or any(
                prior[1] > current[0] for prior, current in zip(timeline, timeline[1:])
            )
            or len(meals) != 1
            or not time(11, 30) <= meals[0].start.time() <= time(14)
            or any(
                not 15 <= (item.end - item.start).total_seconds() / 60 <= 360
                for item in visits
            )
        )
        if invalid_time:
            issues.append(
                issue(
                    "TIME_CONFLICT",
                    "Leave time for visits, meals and transport",
                    day=day.date,
                )
            )
        if len(day.transport) != len(visits) - 1:
            issues.append(
                issue("TIME_CONFLICT", "Supply each adjacent route", day=day.date)
            )
        for visit in visits:
            poi = visit.poi
            assert poi is not None
            within = visit_within_opening(
                poi.opening_hours
                if poi.opening_hours_source == "amap_opentime_week"
                else None,
                visit.start,
                visit.end,
            )
            if within is not True:
                issues.append(
                    issue(
                        "OPENING_CONFLICT" if within is False else "OPENING_UNVERIFIED",
                        "Reschedule the visit within opening hours or replace the POI"
                        if within is False
                        else "Verify opening times before travel",
                        day=day.date,
                        poi_id=poi.id,
                        warning=within is None,
                    )
                )
        for previous, next_visit, leg in zip(visits, visits[1:], day.transport):
            assert previous.poi is not None and next_visit.poi is not None
            plan = leg.route
            if (
                (plan.origin_id, plan.destination_id)
                != (previous.poi.id, next_visit.poi.id)
                or plan.mode not in permitted_modes(constraints.request)
                or leg.start < previous.end
                or leg.end > next_visit.start
                or (leg.end - leg.start).total_seconds() != plan.duration_seconds
            ):
                issues.append(
                    issue(
                        "TIME_CONFLICT",
                        "Use the measured adjacent transport estimate",
                        day=day.date,
                        route_ids=(previous.poi.id, next_visit.poi.id),
                    )
                )
    return tuple(issues)
