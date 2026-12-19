from decimal import Decimal
from pathlib import Path

import pytest

from receipts.nfce import parse_chave, parse_nfce

# First Zaffari Receipt, as the page shows it (11 groups of 4).
CHAVE = "4326 1193 0150 0600 0890 6510 3000 9072 7119 7905 3620"
FIXTURES = Path(__file__).parent / "fixtures" / "nfce"

def read_fixture(chave):
    return (FIXTURES / f"{chave.replace(' ', '')}.html").read_text(encoding="utf-8")

def test_parse_chave_splits_fields():
    assert parse_chave(CHAVE) == {
        "uf": "43",
        "year": 2026,
        "month": 11,
        "cnpj": "93015006000890",
        "model": "65",
        "series": "103",
        "number": "000907271",
        "emission_type": "1",
        "code": "97905362",
        "check_digit": "0",
    }

def test_parse_chave_ignores_spaces():
    # The page groups the chave in fours; the QR code URL has it as 44 plain digits.
    assert parse_chave(CHAVE.replace(" ", "")) == parse_chave(CHAVE)

def test_parse_chave_rejects_wrong_check_digit():
    with pytest.raises(ValueError):
        parse_chave(CHAVE[:-1] + "1")

def test_parse_chave_rejects_wrong_length():
    with pytest.raises(ValueError):
        parse_chave(CHAVE[:-1])

def test_parse_chave_rejects_letters():
    with pytest.raises(ValueError):
        parse_chave(CHAVE[:-1] + "a")

def test_parse_nfce_reads_amount_paid():
    nfce = parse_nfce(read_fixture(CHAVE))
    assert nfce["amount_paid"] == Decimal("375.43")