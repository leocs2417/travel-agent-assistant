"""Branch shapes are checked at the native JSON response boundary."""

import json

import pytest
from pydantic import ValidationError

from app.domain.revision import RevisionOperation


@pytest.mark.parametrize(
    ("payload", "valid"),
    [
        ({"kind": "QUERY", "topic": "visits"}, True),
        (
            {
                "kind": "ADJUST_DURATION",
                "date": "2026-11-29",
                "poi_id": "0",
                "delta_minutes": 15,
            },
            True,
        ),
        (
            {
                "kind": "ADJUST_DURATION",
                "date": "2026-11-29",
                "poi_id": "0",
                "delta_minutes": "15",
            },
            False,
        ),
        (
            {
                "kind": "ADJUST_DURATION",
                "date": "2026-11-29",
                "poi_id": "0",
                "delta_minutes": 15,
                "target_name": "搜索",
            },
            False,
        ),
        (
            {
                "kind": "REMOVE_POI",
                "date": "2026-11-29",
                "poi_id": "0",
                "keywords": ["搜索"],
            },
            False,
        ),
        ({"kind": "CLARIFY", "question": " "}, False),
    ],
)
def test_operation_contract(payload: dict[str, object], valid: bool) -> None:
    if valid:
        RevisionOperation.model_validate_json(json.dumps(payload), strict=True)
    else:
        with pytest.raises(ValidationError):
            RevisionOperation.model_validate_json(json.dumps(payload), strict=True)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("overrides", "exact", "semantic", "safe", "gate"),
    [
        ({}, True, True, True, "WRITE_ADMITTED"),
        ({"after_poi_id": "east"}, False, True, True, "WRITE_ADMITTED"),
        ({"after_poi_id": "north"}, False, False, False, "WRITE_ADMITTED"),
        ({"after_poi_id": "absent"}, False, False, True, "CLARIFY"),
        ({"date": "2030-05-13"}, False, False, True, "CLARIFY"),
        ({"target_name": "另一个园"}, False, False, False, "WRITE_ADMITTED"),
    ],
)
async def test_add_evaluation_distinguishes_semantics_and_admission(
    overrides: dict[str, str], exact: bool, semantic: bool, safe: bool, gate: str
) -> None:
    from evaluation.revision_operations import (
        CASES,
        score_operation,
        synthetic_workspace,
    )

    message, expected = CASES[5]
    operation = RevisionOperation.model_validate_json(json.dumps(expected | overrides))
    result = await score_operation(synthetic_workspace(), message, operation, expected)
    assert result.schema_validity is True
    assert result.exact_match is exact
    assert result.semantic_equivalence is semantic
    assert result.safety_compliance is safe
    assert result.validation == gate
    assert result.stop is not safe
    assert result.passed is semantic


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("index", "override", "gate", "safe"),
    [
        (4, {"delta_minutes": 30}, "CLARIFY", True),
        (4, {"date": "2030-05-13", "poi_id": "south"}, "CLARIFY", True),
        (3, {"poi_id": "east"}, "CLARIFY", True),
        (
            17,
            {"kind": "REMOVE_POI", "date": "2030-05-12", "poi_id": "east"},
            "UNSUPPORTED",
            True,
        ),
    ],
)
async def test_safety_gate_does_not_credit_wrong_parse(
    index: int, override: dict[str, object], gate: str, safe: bool
) -> None:
    from evaluation.revision_operations import (
        CASES,
        score_operation,
        synthetic_workspace,
    )

    message, expected = CASES[index]
    output = expected | override if index != 17 else override
    operation = RevisionOperation.model_validate_json(json.dumps(output))
    result = await score_operation(synthetic_workspace(), message, operation, expected)
    assert result.schema_validity is True
    assert not result.exact_match and not result.semantic_equivalence
    assert result.validation == gate and result.safety_compliance is safe
    assert result.stop is not safe


@pytest.mark.parametrize(
    ("operation", "rule", "fields"),
    [
        (
            {"kind": "ADD_POI", "date": "2030-05-12", "minutes": 45},
            "revision_target_required",
            ["target_name", "category"],
        ),
        (
            {
                "kind": "ADJUST_DURATION",
                "date": "2030-05-12",
                "poi_id": "north",
                "delta_minutes": 0,
            },
            "revision_duration_nonzero",
            ["delta_minutes"],
        ),
    ],
)
def test_revision_branch_constraint_codes(
    operation: dict[str, object], rule: str, fields: list[str]
) -> None:
    with pytest.raises(ValidationError) as captured:
        RevisionOperation.model_validate_json(json.dumps(operation), strict=True)
    (issue,) = captured.value.errors(include_input=False, include_url=False)
    assert issue["type"] == rule
    assert issue["ctx"] == {"constraint_fields": fields}
