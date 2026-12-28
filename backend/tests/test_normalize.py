import re
from pathlib import Path

import pytest

from receipts.nfce import parse_nfce
from receipts.normalize import normalize_text

FIXTURES = Path(__file__).parent / "fixtures" / "nfce"


def fixture_descriptions():
    """Every distinct item description on the committed receipts (none has a CPF)."""
    return sorted({
        item["description"]
        for page in FIXTURES.glob("*.html")
        for item in parse_nfce(page.read_text(encoding="utf-8"))["items"]
    })


@pytest.mark.parametrize("printed, expected", [
    # A size stuck to its unit
    ("AG MINERAL TUTTIBLU C/GAS 2L", "AG MINERAL TUTTIBLU C/GAS 2 L"),
    ("COCA-COLA ORIGINAL 600ML", "COCA-COLA ORIGINAL 600 ML"),
    # A decimal comma stays inside its number
    ("AG MINERAL NATURALE S/GAS 1,5L", "AG MINERAL NATURALE S/GAS 1,5 L"),
    # Letters stuck in front of a number, and numbers on both sides of a letter
    ("LIMP T.LIMO BAN VEJA X14 SH400ML", "LIMP T.LIMO BAN VEJA X 14 SH 400 ML"),
    ("P H DOBLE CHA BCO TRIPL 12X20M", "P H DOBLE CHA BCO TRIPL 12 X 20 M"),
    ("GUARD G.HOTEL 31,8X32,8 C/50", "GUARD G.HOTEL 31,8 X 32,8 C/50"),
    ("ANTS B ORAL-B MENTA L500P300ML", "ANTS B ORAL-B MENTA L 500 P 300 ML"),
    # Nothing to change: punctuation is left alone
    ("BANANA CATURRA GRANEL", "BANANA CATURRA GRANEL"),
    ("SAB NIVEA ERVA-DOCE&OLEOS 85G", "SAB NIVEA ERVA-DOCE&OLEOS 85 G"),
])
def test_printed_lines(printed, expected):
    assert normalize_text(printed) == expected


# Made up: the saved pages have no lowercase, accents or double spaces.
@pytest.mark.parametrize("printed, expected", [
    ("Vinho branco 750ml", "VINHO BRANCO 750 ML"),
    ("Pão Francês Açúcar", "PAO FRANCES ACUCAR"),
    ("  LEITE   INTEGRAL\t1L ", "LEITE INTEGRAL 1 L"),
    ("", ""),
])
def test_case_accents_and_spaces(printed, expected):
    assert normalize_text(printed) == expected


def test_every_saved_line():
    descriptions = fixture_descriptions()
    assert len(descriptions) > 100
    for printed in descriptions:
        text = normalize_text(printed)
        assert normalize_text(text) == text, printed  # running it twice changes nothing
        assert not re.search(r"[A-Z]\d|\d[A-Z]", text), printed
