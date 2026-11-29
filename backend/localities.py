"""Burgas service area and its legacy city labels."""

from unicodedata import normalize


BURGAS = "Бургас"
# The city center is from the bundled GeoNames reference data.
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
