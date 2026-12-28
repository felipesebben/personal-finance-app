"""Turns a receipt's printed description into text we can compare and parse."""
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal


# The empty spot between a letter and a digit, as in "1L" or "X14" 
LETTER_DIGIT_BOUNDARY = re.compile(r"(?<=[A-Z])(?=\d)|(?<=\d)(?=[A-Z])")
NUMBER = r"\d+(?:,\d+)?"
# "C/12": how many come in the pack.
PACK_COUNT = re.compile(r"\bC/ ?(\d+)")
# "L 4 P 3: take 4, pay 3. A unit may follow."
PROMO = re.compile(rf"\bL (\d+) P \d+(?: (KG|G|ML|L|M)\b)?")
# 1,5 L, or "12 x 20 M" with how many in front
MEASURE = re.compile(rf"(?<![\d,])(?:(\d+) X )?({NUMBER}) (KG|G|ML|L|M|UN|F)\b")
# What each printed unit is in ours, and how much of it.
UNITS = {
    "KG": ("KG", Decimal("1")), "G": ("KG", Decimal("0.001")),
    "L": ("L", Decimal("1")), "ML": ("L", Decimal("0.001")),
    "M": ("M", Decimal("1")), "UN": ("UN", Decimal("1")),
    "F": ("UN", Decimal("1")),
}


def normalize_text(description: str) -> str:
    decomposed = unicodedata.normalize("NFKD", description)
    text = "".join(char for char in decomposed if not unicodedata.combining(char)).upper()
    text = LETTER_DIGIT_BOUNDARY.sub(" ", text)
    return " ".join(text.split())

def to_size(number: str, unit: str, times: str | None = None) -> tuple[Decimal, str]:
    our_unit, factor = UNITS[unit]
    amount = Decimal(number.replace(",", ".")) * factor * int(times or 1)
    return amount, our_unit


def parse_size(text: str) -> tuple[Decimal, str] | None:
    """The size in a normalized description, as (amount, "KG", "L", "M" or "UN")."""
    if pack := PACK_COUNT.search(text):
        return to_size(pack[1], "UN")
    promo = PROMO.search(text)
    if promo and promo[2]:
        return to_size(promo[1], promo[2])
    # Take the promo out first, or "663/7 L 4 P 3" reads as 7 L.
    rest = PROMO.sub(" ", text)
    if measures := list(MEASURE.finditer(rest)):
        times, number, unit = measures[-1].groups()
        if unit == "M" and promo and not times: # a roll's length x how many rolls
            times = promo[1]
        return to_size(number, unit, times)
    if promo:
        return to_size(promo[1], "UN")
    return None


def tidy_city(city: str) -> str:
    """One spelling per city: chains print it in different cases."""
    return normalize_text(city).title()


def measure_item(description: str, unit: str, unit_price: Decimal) -> dict:
    """The four phase 3 columns of one receipt line."""
    text = normalize_text(description)
    found = (Decimal(1), "KG") if unit == "KG" else parse_size(text)
    if found is None or found[0] == 0:
        found = (Decimal(1), "UN")
    size, size_unit = found
    return {
        "normalized_description": text,
        "size": size,
        "size_unit": size_unit,
        "price_per_unit": (unit_price / size).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
    }