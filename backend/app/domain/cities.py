"""Shared, frozen 2025 mainland statutory-city and prefecture lookup."""

import json
from pathlib import Path
from typing import TypedDict, cast


class CityTarget(TypedDict):
    code: str
    name: str
    county: bool


data = json.loads(Path(__file__).with_name("data").joinpath("cities.json").read_text())
ALIASES = cast(dict[str, list[str]], data["aliases"])
TARGETS = cast(dict[str, CityTarget], data["targets"])


def city_choices(value: str) -> list[str]:
    return ALIASES.get(value.strip(), [])


def matches_city(left: str, right: str) -> bool:
    a, b = city_choices(left), city_choices(right)
    return a == b and len(a) == 1
