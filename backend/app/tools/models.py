"""Normalized map data. Missing upstream values stay unknown."""

import math
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.domain.cities import TARGETS, city_choices, matches_city
from app.tool_resources import AdapterError, ErrorCode

Mode = Literal["walking", "transit", "driving"]
Nonempty = Annotated[str, Field(min_length=1)]


class Coordinate(BaseModel):
    model_config = ConfigDict(frozen=True)
    longitude: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
    latitude: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]

    def as_argument(self) -> str:
        return f"{self.longitude},{self.latitude}"


class POICandidate(BaseModel):
    id: Nonempty
    name: Nonempty
    address: str | None = None
    category: str | None = None
    city: str | None = None
    coordinate: Coordinate | None = None


class POI(POICandidate):
    address: Nonempty
    city: Nonempty
    coordinate: Coordinate
    # Structured city-membership evidence, kept only when the upstream detail
    # response actually carries it; never inferred from address or name.
    adcode: Annotated[str, Field(pattern=r"^\d{6}$")] | None = None
    opening_hours: str | None = None
    opening_hours_source: Literal["amap_opentime_week"] | None = None
    # Phase 0 did not establish a usable ticket-price field.
    ticket_price: None = None
    source: Literal["amap_mcp"] = "amap_mcp"


class RouteResult(BaseModel):
    origin_id: Nonempty
    destination_id: Nonempty
    mode: Mode
    duration_seconds: Annotated[int, Field(gt=0)]
    distance_meters: Annotated[int, Field(ge=0)] | None = None
    queried_at: datetime
    source: Literal["amap_mcp"] = "amap_mcp"
    estimated: Literal[True] = True


class WeatherDay(BaseModel):
    date: date
    day_weather: str | None = None
    night_weather: str | None = None
    day_temperature_c: float | None = None
    night_temperature_c: float | None = None


class WeatherForecast(BaseModel):
    city: Nonempty
    forecast: tuple[WeatherDay, ...]
    source: Literal["amap_mcp"] = "amap_mcp"
    queried_at: datetime


def invalid() -> AdapterError:
    return AdapterError(ErrorCode.INVALID_RESPONSE)


def optional_text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def text(value: object) -> str:
    normalized = optional_text(value)
    if normalized is None:
        raise invalid()
    return normalized


def city_argument(value: str) -> str:
    city = value.strip()
    if not city or city == "市" or len(city) > 64:
        raise AdapterError(ErrorCode.INVALID_PARAMS)
    choices = city_choices(city)
    if len(choices) == 1 and TARGETS[choices[0]]["county"]:
        return TARGETS[choices[0]]["name"]
    return city.removesuffix("市")


def same_city(left: str, right: str) -> bool:
    if city_choices(left) or city_choices(right):
        return matches_city(left, right)
    return left.removesuffix("市") == right.removesuffix("市")


def _adcode(value: object) -> str | None:
    """Well-formed six-digit adcode; anything else stays unknown, never guessed."""
    normalized = optional_text(value)
    if normalized is None or len(normalized) != 6 or not normalized.isdigit():
        return None
    return normalized


def adcode_in_city(adcode: str, target_city: str) -> bool:
    """Structured six-digit adcode membership against the frozen city snapshot.

    Prefecture-level targets own every county-level code sharing their
    four-digit prefix; province-administered counties (e.g. 4690xx) match
    only their exact code. Verified exhaustively against cities.json.
    """
    choices = city_choices(target_city)
    if len(choices) != 1:
        return False
    target = TARGETS[choices[0]]
    if adcode == target["code"]:
        return True
    return not target["county"] and adcode[:4] == target["code"][:4]


def number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        parsed = float(value)
    except (ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


def coordinate(value: object) -> Coordinate:
    if not isinstance(value, str) or len(value.split(",")) != 2:
        raise invalid()
    lng, lat = (number(part) for part in value.split(","))
    if lng is None or lat is None:
        raise invalid()
    try:
        return Coordinate(longitude=lng, latitude=lat)
    except ValidationError:
        raise invalid() from None


def record(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise invalid()
    return value


def entries(value: object) -> list[object]:
    if not isinstance(value, list):
        raise invalid()
    if not value:
        raise AdapterError(ErrorCode.EMPTY_RESULT)
    return value


def candidates(payload: dict[str, object]) -> list[POICandidate]:
    found = []
    seen: set[str] = set()
    for item in entries(payload.get("pois")):
        row = record(item)
        identity = optional_text(row.get("id"))
        name = optional_text(row.get("name"))
        if not identity or not name or identity in seen:
            continue
        seen.add(identity)
        found.append(
            POICandidate(
                id=identity,
                name=name,
                address=optional_text(row.get("address")),
                category=optional_text(row.get("typecode")),
            )
        )
    if not found:
        raise AdapterError(ErrorCode.EMPTY_RESULT)
    return found


def poi(payload: dict[str, object], expected_id: str, target_city: str) -> POI:
    if not payload or all(
        payload.get(key) in (None, "", [])
        for key in ("id", "name", "location", "address")
    ):
        raise AdapterError(ErrorCode.EMPTY_RESULT)
    identity = text(payload.get("id"))
    city = text(payload.get("city"))
    choices = city_choices(target_city)
    target = TARGETS[choices[0]] if len(choices) == 1 else None
    # Structured adcode evidence wins over the textual city field: county-level
    # POIs often report their prefecture in city, while a present adcode either
    # confirms membership or contradicts it. A contradictory adcode is never
    # admitted on a matching city name alone, at any snapshot level.
    adcode = _adcode(payload.get("adcode"))
    if target and target["county"] and adcode == target["code"]:
        city = choices[0]
    elif target and adcode is not None and not adcode_in_city(adcode, target_city):
        raise invalid()
    if identity != expected_id or not same_city(city, target_city):
        raise invalid()
    direct = optional_text(payload.get("opentime_week"))
    business = payload.get("business")
    nested = (
        optional_text(business.get("opentime_week"))
        if isinstance(business, dict)
        else None
    )
    weekly = None if direct and nested and direct != nested else direct or nested
    return POI(
        id=identity,
        name=text(payload.get("name")),
        address=text(payload.get("address")),
        category=optional_text(payload.get("type")),
        city=city,
        coordinate=coordinate(payload.get("location")),
        adcode=adcode,
        opening_hours=(
            weekly
            or optional_text(payload.get("open_time"))
            or optional_text(payload.get("opentime2"))
        ),
        opening_hours_source="amap_opentime_week" if weekly else None,
    )


def measure(value: object, minimum: int) -> int:
    normalized = number(value)
    if normalized is None or not normalized.is_integer() or normalized < minimum:
        raise invalid()
    return int(normalized)


def route_result(
    payload: dict[str, object],
    origin: POI,
    destination: POI,
    mode: Mode,
) -> RouteResult:
    route = record(payload.get("route")) if mode == "walking" else payload
    for key, point in (("origin", origin), ("destination", destination)):
        returned = coordinate(route.get(key))
        expected = point.coordinate
        if (
            abs(returned.longitude - expected.longitude) > 1e-6
            or abs(returned.latitude - expected.latitude) > 1e-6
        ):
            raise invalid()
    first = record(entries(route.get("transits" if mode == "transit" else "paths"))[0])
    distance = route.get("distance") if mode == "transit" else first.get("distance")
    return RouteResult(
        origin_id=origin.id,
        destination_id=destination.id,
        mode=mode,
        duration_seconds=measure(first.get("duration"), 1),
        distance_meters=measure(distance, 0)
        if distance not in (None, "", [])
        else None,
        queried_at=datetime.now(UTC),
    )


def forecast(payload: dict[str, object], target_city: str) -> WeatherForecast:
    city = text(payload.get("city"))
    if not same_city(city, target_city):
        raise invalid()
    days = {}
    for item in entries(payload.get("forecasts")):
        row = record(item)
        try:
            raw_date = text(row.get("date"))
            local_date = date.fromisoformat(raw_date)
            if local_date.isoformat() != raw_date or local_date in days:
                raise ValueError
        except ValueError:
            raise invalid() from None
        days[local_date] = WeatherDay(
            date=local_date,
            day_weather=optional_text(row.get("dayweather")),
            night_weather=optional_text(row.get("nightweather")),
            day_temperature_c=number(row.get("daytemp")),
            night_temperature_c=number(row.get("nighttemp")),
        )
    return WeatherForecast(
        city=city,
        forecast=tuple(days[key] for key in sorted(days)),
        queried_at=datetime.now(UTC),
    )
