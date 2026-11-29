"""Typed requests and candidate results for the task-local revision workflow."""

from datetime import date, time
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.domain.planning import (
    Contract,
    DayDraft,
    EffectiveConstraints,
    Itinerary,
    Money,
    Pace,
    ShortText,
    TravelRequirements,
    ValidationIssue,
)

IntentKind = Literal["QUERY", "CLARIFY", "UNSUPPORTED", "MODIFY"]
QueryTopic = Literal[
    "visits", "transport", "accommodation", "budget", "weather", "opening"
]
FixedField = Literal["city", "departure", "days", "travelers"]
ContextText = Annotated[str, StringConstraints(min_length=1, max_length=2000)]


class ConversationTurn(Contract):
    user: ContextText
    assistant: ContextText


class RequirementsPatch(Contract):
    budget_cny: Money | None = None
    transport: Literal["transit", "driving", "any"] | None = None
    pace: Pace | None = None
    interests: (
        tuple[
            Literal["自然风光", "历史文化", "特色美食", "城市漫步", "休闲放松", "购物"],
            ...,
        ]
        | None
    ) = Field(default=None, max_length=6)


class RevisionIntent(Contract):
    kind: IntentKind
    dates: tuple[date, ...] = Field(max_length=7)
    fixed_fields: tuple[FixedField, ...] = Field(max_length=4)
    keywords: tuple[ShortText, ...] = Field(max_length=4)
    query_topics: tuple[QueryTopic, ...] = Field(max_length=6)
    question: ShortText
    reason: ShortText
    requirements: RequirementsPatch
    required_places: tuple[ShortText, ...] = Field(max_length=7)
    avoided_places: tuple[ShortText, ...] = Field(max_length=12)
    hard_needs: tuple[ShortText, ...] = Field(max_length=8)
    hard_budget_cny: Money | None


class RevisionConstraints(EffectiveConstraints):
    day_paces: tuple[tuple[date, Pace], ...] = ()


class Arrival(Contract):
    poi_id: ShortText
    at: time


class RevisedDay(DayDraft):
    pace: Pace | None = None
    arrivals: tuple[Arrival, ...] = Field(default=(), max_length=5)


class RevisionPatch(Contract):
    days: tuple[RevisedDay, ...] = Field(max_length=7)


class RevisionReview(Contract):
    satisfied: bool
    explanation: ShortText


class AffectedScope(Contract):
    dates: tuple[date, ...]
    reason: ShortText
    recalculate_budget: bool
    poi_ids: tuple[str, ...] = ()
    route_ids: tuple[tuple[str, str], ...] = ()
    activity_kinds: tuple[Literal["visit", "meal", "rest"], ...] = ()


class RevisionResult(Contract):
    kind: IntentKind | Literal["FAILED"]
    reply: str
    itinerary: Itinerary | None = None
    requirements: TravelRequirements | None = None
    constraints: RevisionConstraints | None = None
    scope: AffectedScope | None = None
    issues: tuple[ValidationIssue, ...] = ()
    warnings: tuple[ValidationIssue, ...] = ()
    failure_code: str | None = None
    repairs: int = 0
    model_calls: int = 0
    tool_calls: int = 0
    format_repairs: int = 0
    model_tokens_charged: int = 0
    routes_reused: int = 0
