import re
from decimal import Decimal
from pathlib import Path

import pytest

from receipts.nfce import parse_nfce
from receipts.normalize import measure_item, normalize_text, parse_size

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


@pytest.mark.parametrize("printed, size, unit", [
    # One measure, always in KG, L or M
    ("ARROZ CAPELLINI BCO T1 1KG", "1", "KG"),
    ("ACTIVIA CAFE LINH/MGO&BAN 170G", "0.170", "KG"),
    ("AG MINERAL NATURALE S/GAS 1,5L", "1.5", "L"),
    ("COCA-COLA ORIGINAL 600ML", "0.600", "L"),
    ("FITA CREPE 3M 50M", "50", "M"),  # the last one: 3M is the brand
    ("ALGA MAR SAKURA 10F/27G", "0.027", "KG"),
    ("CAM S.LUZIA COZ G 61/70 500G", "0.500", "KG"),
    # Several of the same thing: the total
    ("P H DOBLE CHA BCO TRIPL 12X20M", "240", "M"),
    # "C/n" says how many come in the pack, even beside another measure
    ("GUARD MILI 21X22 C/50", "50", "UN"),
    ("SACO LIXO UTILO 50L C/30", "30", "UN"),  # 50 L is what one bag holds
    ("OVO CAIP GRANDE NUTRIOVOS C/12", "12", "UN"),
    # "L4P3" is "take 4, pay 3"
    ("ESP SCOTCH-BRITE MULTIUSO L4P3", "4", "UN"),
    ("ANTS B ORAL-B MENTA L500P300ML", "0.500", "L"),  # take 500 ml, pay 300
    ("CJ POTE SANREMO 170/7 1,8L L4P3", "1.8", "L"),  # a measure beats the promo
    # The promo's "L" is not litres: here "7 L4P3" is a model number, then the promo
    ("BALDE PLASTICO 663/7 L4P3", "4", "UN"),
    # A roll's length times the rolls the promo says you take
    ("PH FOLHA DUPLA 30M L12P11", "360", "M"),
    # Paper towels are compared by the sheet ("F", folhas), counted as units
    ("P TOALHA MILI 3X200F", "600", "UN"),
])
def test_parse_size(printed, size, unit):
    assert parse_size(normalize_text(printed)) == (Decimal(size), unit)


@pytest.mark.parametrize("printed", [
    "BANANA CATURRA GRANEL",  # sold by weight: the receipt's quantity is the size
    "PAO CACETINHO",
    "AG SANITARIA QBOA",
    "MANJERICAO ECO FLORES V11",
    "LIMP COZ C/GAS",
])
def test_parse_size_finds_nothing(printed):
    assert parse_size(normalize_text(printed)) is None


@pytest.mark.parametrize("printed, unit, unit_price, size, size_unit, price_per_unit", [
    # Weighed at the till: the printed price is already per kg
    ("BANANA PRATA GRANEL", "KG", "7.99", "1", "KG", "7.99"),
    # A pack with a size: the price of one kg, L or metre
    ("ACTIVIA CAFE LINH/MGO&BAN 170G", "UN", "5.10", "0.170", "KG", "30"),
    ("COCA-COLA ORIGINAL 600ML", "UN", "4.99", "0.600", "L", "8.3167"),
    ("OVO CAIP GRANDE NUTRIOVOS C/12", "UN", "15.00", "12", "UN", "1.25"),
    # No size printed: the price of the one you took
    ("ALFACE ROXA HIDROPONICA", "UN", "3.49", "1", "UN", "3.49"),
    # A size of zero would be a misprint: don't divide by it
    ("GUARD C/0", "UN", "2.00", "1", "UN", "2.00"),
])
def test_measure_item(printed, unit, unit_price, size, size_unit, price_per_unit):
    assert measure_item(printed, unit, Decimal(unit_price)) == {
        "normalized_description": normalize_text(printed),
        "size": Decimal(size),
        "size_unit": size_unit,
        "price_per_unit": Decimal(price_per_unit),
    }


@pytest.mark.parametrize("printed", ["PORTO ALEGRE", "Porto Alegre", "  porto   alegre "])
def test_a_city_is_written_one_way(printed):
    from receipts.normalize import tidy_city

    assert tidy_city(printed) == "Porto Alegre"


def test_a_box_is_one_item_unless_it_says_how_many():
    assert measure_item("BARRA DE CEREAL", "CX", Decimal("39.98"))["size_unit"] == "UN"
    assert measure_item("BARRA DE CEREAL C/12", "CX", Decimal("39.98"))["size"] == 12
