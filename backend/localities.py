"""Burgas service area and its legacy city labels."""

from unicodedata import normalize

BURGAS = "Бургас"
# Burgas city center from the GeoNames Bulgaria export (28 November 2026), CC BY 4.0.
# https://download.geonames.org/export/dump/ · https://creativecommons.org/licenses/by/4.0/
BURGAS_CENTER = (42.50651, 27.46886)
BURGAS_ALIASES = ("бургас", "burgas", "bourgas")
# Missing locations are legacy profiles and use the current service area.
BURGAS_PROFILE = r"""
    regexp_replace(lower(btrim(coalesce(p.city, ''))), '^(гр[.]|град)[[:space:]]*', '')
        IN ('', 'бургас', 'burgas', 'bourgas')
"""


def name_key(value):
    key = " ".join(normalize("NFC", value or "").casefold().split())
    return key.removeprefix("гр.").removeprefix("град ").strip()
