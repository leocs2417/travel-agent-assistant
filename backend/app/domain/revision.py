"""Typed requests and candidate results for the task-local revision workflow."""

from collections.abc import Sequence
from datetime import date
from datetime import date as LocalDate
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator
from pydantic_core import PydanticCustomError

from app.domain.planning import (
    Contract,
    EffectiveConstraints,
    Itinerary,
    Pace,
    ShortText,
    TravelRequirements,
    ValidationIssue,
)

IntentKind = Literal["QUERY", "CLARIFY", "UNSUPPORTED", "MODIFY"]
ContextText = Annotated[str, StringConstraints(min_length=1, max_length=2000)]


class ConversationTurn(Contract):
    user: ContextText
    assistant: ContextText


OperationKind = Literal[
    "QUERY",
    "ADJUST_DURATION",
    "ADD_POI",
    "REMOVE_POI",
    "REPLACE_POI",
    "REORDER_POI",
    "CLARIFY",
    "UNSUPPORTED",
]
QuestionTopic = Literal[
    "visits",
    "transport",
    "accommodation",
    "budget",
    "weather",
    "opening",
    "city",
    "departure",
    "days",
    "travelers",
]


class RevisionOperation(Contract):
    """Flat wire format; only fields declared for the selected operation may be set."""

    kind: OperationKind
    date: LocalDate | None = None
    topic: QuestionTopic | None = None
    poi_id: ShortText | None = None
    delta_minutes: (
        Annotated[
            int,
            Field(
                ge=-345,
                le=345,
                description=(
                    "Signed change in minutes, not the final duration: "
                    "positive to extend, negative to shorten."
                ),
            ),
        ]
        | None
    ) = None
    poi_ids: tuple[ShortText, ...] | None = Field(
        default=None, min_length=1, max_length=5
    )
    after_poi_id: ShortText | None = None
    target_name: ShortText | None = None
    category: ShortText | None = None
    minutes: Annotated[int, Field(ge=15, le=360)] | None = None
    question: ShortText | None = None
    reason: (
        Literal["fixed_conditions", "multiple_operations", "out_of_scope"] | None
    ) = None

    @model_validator(mode="after")
    def validate_branch(self) -> "RevisionOperation":
        required, optional = {
            "QUERY": ({"topic"}, {"date"}),
            "ADJUST_DURATION": ({"date", "poi_id", "delta_minutes"}, set()),
            "ADD_POI": (
                {"date", "minutes"},
                {"after_poi_id", "target_name", "category"},
            ),
            "REMOVE_POI": ({"date", "poi_id"}, set()),
            "REPLACE_POI": ({"date", "poi_id"}, {"target_name", "category"}),
            "REORDER_POI": ({"date", "poi_ids"}, set()),
            "CLARIFY": ({"question"}, set()),
            "UNSUPPORTED": ({"reason"}, set()),
        }[self.kind]
        present = self.model_dump(exclude_none=True, exclude={"kind"}).keys()
        missing = sorted(required - present)
        forbidden = sorted(present - required - optional)
        if missing or forbidden:
            raise PydanticCustomError(
                "revision_branch_fields",
                "Parameters must match the selected operation",
                {"missing_fields": missing, "forbidden_fields": forbidden},
            )
        if self.kind in {"ADD_POI", "REPLACE_POI"} and not (
            self.target_name or self.category
        ):
            raise PydanticCustomError(
                "revision_target_required",
                "An addition or replacement needs a name or category",
                {"constraint_fields": ["target_name", "category"]},
            )
        if self.kind == "ADJUST_DURATION" and not self.delta_minutes:
            raise PydanticCustomError(
                "revision_duration_nonzero",
                "Duration change must be nonzero",
                {"constraint_fields": ["delta_minutes"]},
            )
        return self


def insertion_index(visit_ids: Sequence[str], after_poi_id: str | None) -> int:
    """Resolve the actual insertion position; omission means append."""
    return len(visit_ids) if after_poi_id is None else visit_ids.index(after_poi_id) + 1


class RevisionConstraints(EffectiveConstraints):
    day_paces: tuple[tuple[date, Pace], ...] = ()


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
