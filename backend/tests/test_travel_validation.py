from datetime import date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.domain.opening import visit_within_opening
from app.domain.planning import TravelRequirements
from app.tools.models import adcode_in_city, poi


def test_cities_normalize_and_reject_ambiguous_or_outside_scope() -> None:
    def requirements(city: str) -> TravelRequirements:
        return TravelRequirements(
            city=city, days=2, departure=date.today() + timedelta(days=2)
        )

    for raw, canonical in [
        (" 北京市 ", "北京"),
        ("广东省广州市", "广州"),
        ("石河子", "石河子市"),
        ("阿坝州", "阿坝藏族羌族自治州"),
        ("大理市", "大理市"),
    ]:
        assert requirements(raw).city == canonical
    for raw in ("北京上海", "北京、上海", "东京", "香港", "不存在市"):
        with pytest.raises(ValidationError, match="有效的中国大陆城市"):
            requirements(raw)
    with pytest.raises(ValidationError, match="歧义"):
        requirements("大理")


def test_adcode_membership_against_frozen_city_snapshot() -> None:
    """Six-digit adcodes decide city membership via the frozen snapshot."""
    # Exact prefecture and county-level matches.
    assert adcode_in_city("210200", "大连")
    assert adcode_in_city("210281", "大连")  # 瓦房店市 under Dalian
    assert adcode_in_city("210283", "大连")  # 庄河市 under Dalian
    assert adcode_in_city("620982", "敦煌市")  # county-level target itself
    # Cross-city and cross-province codes never match.
    assert not adcode_in_city("460100", "三亚")  # 海口
    assert not adcode_in_city("469006", "三亚")  # 万宁市 is its own target
    assert not adcode_in_city("210300", "大连")  # 鞍山
    # Province-administered county groups match only their exact code.
    assert adcode_in_city("469006", "万宁市")
    assert not adcode_in_city("469007", "万宁市")  # 东方市
    assert adcode_in_city("659001", "石河子市")
    assert not adcode_in_city("659002", "石河子市")  # 阿拉尔市
    # Ambiguous or unknown city names cannot confirm membership.
    assert not adcode_in_city("210200", "不存在市")
    assert not adcode_in_city("210200", "大理")  # ambiguous snapshot target


@pytest.mark.parametrize(
    ("schedule", "start", "end", "expected"),
    [
        ("每天:09:00-12:00、13:00-18:00", 9, 12, True),
        ("周一至周日 09:00-18:00", 9, 12, True),
        ("每天:09:00-12:00、13:00-18:00", 11, 14, False),
        ("周一:闭馆;周二至周日:09:00-18:00", 9, 11, False),
        ("每天:09:00-18:00;2026-11-30:闭馆", 9, 11, False),
        ("2026-11-30至2026-12-02:10:00-12:00", 10, 11, True),
        ("每天:09:00-18:00;节假日除外", 10, 11, None),
        ("每天:21:00-02:00", 22, 23, None),
        ("周二:09:00-18:00", 10, 11, None),
        (None, 10, 11, None),
    ],
)
def test_opening_applies_to_the_entire_visit(
    schedule: str | None, start: int, end: int, expected: bool | None
) -> None:
    beijing = timezone(timedelta(hours=8))
    day = datetime(2026, 11, 30, tzinfo=beijing)
    assert (
        visit_within_opening(schedule, day.replace(hour=start), day.replace(hour=end))
        is expected
    )


def test_hours_use_only_attributed_provider_field() -> None:
    record: dict[str, object] = {
        "id": "point",
        "name": "合成景点",
        "city": "大连市",
        "address": "合成地址",
        "location": "120,30",
    }
    assert (
        poi(
            record | {"opening_hours": "每天:08:00-09:00"}, "point", "大连"
        ).opening_hours_source
        is None
    )
    item = poi(
        record | {"business": {"opentime_week": "每天:08:00-09:00"}}, "point", "大连"
    )
    assert item.opening_hours_source == "amap_opentime_week"
