"""Local Bulgarian place centers and proximity ordering for the directory."""

import csv
from math import cos, inf, radians, sin
from pathlib import Path
from typing import NamedTuple
from unicodedata import normalize


class City(NamedTuple):
    name: str
    point: tuple[float, float]


def name_key(value):
    key = " ".join(normalize("NFC", value or "").casefold().split())
    return key.removeprefix("гр.").removeprefix("град ").strip()


def load_places():
    canonical, aliases, suggestions = {}, {}, []
    path = Path(__file__).with_name("data") / "bg-places.tsv"
    with path.open(encoding="utf-8", newline="") as source:
        rows = csv.reader((line for line in source if not line.startswith("#")), delimiter="\t")
        for name, latitude, longitude, alternate_names, suggest in rows:
            city = City(name, (float(latitude), float(longitude)))
            canonical[name_key(name)] = city
            if suggest == "1":
                suggestions.append(name)
            for alias in filter(None, (name_key(alias) for alias in alternate_names.split("|"))):
                if aliases.setdefault(alias, city) != city:
                    aliases[alias] = None
    return aliases | canonical, tuple(sorted(suggestions, key=str.casefold))


PLACES, CITY_SUGGESTIONS = load_places()


def find_city(name):
    return PLACES.get(name_key(name))


def by_proximity(offices, center):
    if center is None:
        return offices
    latitude, longitude = map(radians, center.point)

    def distance(office):
        city = find_city(office["city"])
        point = (office["latitude"], office["longitude"])
        if None in point:
            if city is None:
                return True, inf
            point = city.point
        office_latitude, office_longitude = map(radians, point)
        # The haversine value increases with great-circle distance.
        relative_distance = (
            sin((office_latitude - latitude) / 2) ** 2
            + cos(latitude) * cos(office_latitude) * sin((office_longitude - longitude) / 2) ** 2
        )
        return city != center, relative_distance

    return sorted(offices, key=distance)
