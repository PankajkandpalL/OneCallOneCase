from functools import lru_cache
import json
from math import isclose
import os
from pathlib import Path
import re

import httpx
from pydantic import BaseModel, Field


WARD_FILE = Path(__file__).with_name("wards.geojson")
REVERSE_URL = "https://api.geoapify.com/v1/geocode/reverse"


class LocationLookup(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    look_up_address: bool = False


def geocoding_key() -> str:
    return os.getenv("GEOAPIFY_API_KEY", "").strip()


def point_in_ring(point, ring):
    if not isinstance(ring, list) or len(ring) < 4:
        return False
    x, y = point
    inside = False
    for start, end in zip(ring, ring[1:] + ring[:1]):
        x1, y1 = start[:2]
        x2, y2 = end[:2]
        if (min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2)
            and isclose((x - x1) * (y2 - y1), (y - y1) * (x2 - x1), abs_tol=1e-12)):
            return True
        if (y1 > y) != (y2 > y) and x < x1 + (x2 - x1) * (y - y1) / (y2 - y1):
            inside = not inside
    return inside


@lru_cache(maxsize=1)
def ward_boundaries(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    if (not isinstance(data, dict) or data.get("type") != "FeatureCollection"
        or not isinstance(data.get("features"), list)):
        return ()
    boundaries = []
    for feature in data["features"]:
        if not isinstance(feature, dict):
            continue
        properties = feature.get("properties")
        geometry = feature.get("geometry")
        if not isinstance(properties, dict) or not isinstance(geometry, dict):
            continue
        ward = properties.get("ward")
        coords = geometry.get("coordinates")
        if not isinstance(ward, (str, int)) or isinstance(ward, bool) or not isinstance(coords, list):
            continue
        label = str(ward).strip()
        if not label or len(label) > 40:
            continue
        if geometry.get("type") == "Polygon":
            boundaries.append((label, [coords]))
        elif geometry.get("type") == "MultiPolygon":
            boundaries.append((label, coords))
    return tuple(boundaries)


def find_ward(latitude: float, longitude: float) -> str | None:
    point = (longitude, latitude)
    matches = set()
    for ward, polygons in ward_boundaries(WARD_FILE):
        try:
            if any(polygon and point_in_ring(point, polygon[0])
                   and not any(point_in_ring(point, hole) for hole in polygon[1:])
                   for polygon in polygons):
                matches.add(ward)
        except (TypeError, ValueError, IndexError):
            continue
    return matches.pop() if len(matches) == 1 else None


def address_fields(result):
    def field(*keys, limit=120):
        for key in keys:
            value = result.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:limit]
        return ""

    postal = field("postcode")
    return {key: value for key, value in {
        "city": field("city", "town", "village", "municipality"),
        "locality": field("suburb", "neighbourhood", "district"),
        "street": field("street", limit=180),
        "pin": postal if re.fullmatch(r"[0-9]{6}", postal) else "",
    }.items() if value}


async def lookup_location(request: LocationLookup):
    fields = {}
    attribution = ""
    unavailable = False
    key = geocoding_key()
    if request.look_up_address and key:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                response = await client.get(REVERSE_URL, params={
                    "lat": request.latitude, "lon": request.longitude, "format": "json",
                    "limit": 1, "lang": "en", "apiKey": key,
                })
                response.raise_for_status()
                payload = response.json()
            results = payload.get("results") if isinstance(payload, dict) else None
            if isinstance(results, list) and results and isinstance(results[0], dict):
                fields.update(address_fields(results[0]))
                source = results[0].get("datasource")
                if fields and isinstance(source, dict) and isinstance(source.get("attribution"), str):
                    attribution = source["attribution"][:200]
            unavailable = not fields
        except (httpx.HTTPError, ValueError):
            unavailable = True
    elif request.look_up_address:
        unavailable = True

    if ward := find_ward(request.latitude, request.longitude):
        fields["ward"] = ward
    return {"fields": fields, "attribution": attribution, "address_unavailable": unavailable}
