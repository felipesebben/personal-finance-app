import os
import re
from decimal import Decimal
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
import httpx

from receipts.nfce import fetch_nfce, mask_consumer, parse_chave, parse_nfce

# First Zaffari Receipt, as the page shows it (11 groups of 4).
CHAVE = "4326 1193 0150 0600 0890 6510 3000 9072 7119 7905 3620"
CHAVE_NO_DISCOUNT = "43261193015006000890651030009092761341876373"
FIXTURES = Path(__file__).parent / "fixtures" / "nfce"

def read_fixture(chave):
    return (FIXTURES / f"{chave.replace(' ', '')}.html").read_text(encoding="utf-8")

URL = f"https://dfe-portal.svrs.rs.gov.br/Dfe/QrCodeNFce?p={CHAVE.replace(' ', '')}|2|1|1|ABCDEF"

def fake_sefaz(status=200, body=b"", seen=None):
    """A stand-in for the SEFAZ server: answers every request, remembers them in `seen`."""
    def handler(request):
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, content=body)
    return httpx.MockTransport(handler)

def test_fetch_nfce_returns_the_page():
    seen = []
    body = read_fixture(CHAVE).encode("utf-8")
    html = fetch_nfce(URL, transport=fake_sefaz(body=body, seen=seen))
    assert parse_nfce(html)["chave"] == CHAVE.replace(" ", "")
    assert "HomeFinances" in seen[0].headers["User-Agent"]

def test_fetch_nfce_refuses_other_sites():
    seen = []
    with pytest.raises(ValueError, match="SEFAZ-RS"):
        fetch_nfce("https://example.com/nfce?p=123", transport=fake_sefaz(seen=seen))
    assert seen == []

def test_fetch_nfce_raises_on_server_error():
    with pytest.raises(httpx.HTTPStatusError):
        fetch_nfce(URL, transport=fake_sefaz(status=503))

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

def test_parse_nfce_reads_totals():
    nfce = parse_nfce(read_fixture(CHAVE))
    assert nfce["item_count"] == 22
    assert nfce["gross_total"] == Decimal("395.43")
    assert nfce["discount"] == Decimal("20.00")
    assert nfce["freight"] == Decimal("0")

def test_parse_nfce_without_discount():
    nfce = parse_nfce(read_fixture(CHAVE_NO_DISCOUNT))
    assert nfce["item_count"] == 46
    assert nfce["discount"] == Decimal("0")
    assert nfce["gross_total"] == nfce["amount_paid"] == Decimal("809.90")

def test_parse_nfce_rejects_totals_that_dont_add_up():
    html = read_fixture(CHAVE).replace("375,43", "375,44")
    with pytest.raises(ValueError):
        parse_nfce(html)

def test_parse_nfce_reads_header():
    nfce = parse_nfce(read_fixture(CHAVE))
    assert nfce["chave"] == CHAVE.replace(" ", "")
    assert nfce["store_name"] == "COMPANHIA ZAFFARI COMERCIO E INDUSTRIA"
    assert nfce["cnpj"] == "93015006000890"
    assert nfce["address"] == "RUA PARAGUAI, 100, RIO BRANCO, PORTO ALEGRE, RS"
    assert nfce["city"] == "PORTO ALEGRE" 
    assert nfce["state"] == "RS"
    assert nfce["number"]  == "907271"
    assert nfce["series"] == "103"
    assert nfce["issued_at"] == datetime(2026, 11, 20 , 12, 6, 52, tzinfo=ZoneInfo("America/Sao_Paulo"))

def test_parse_nfce_rejects_header_that_doesnt_match_chave():
    # Another Zaffari branch's CNPJ on this page: the chave says /0008-90
    html = read_fixture(CHAVE).replace("93.015.006/0008-90", "93.015.006/0009-70")
    with pytest.raises(ValueError, match="CNPJ"):
        parse_nfce(html)

def test_parse_nfce_reads_items():
    items = parse_nfce(read_fixture(CHAVE))["items"]
    assert len(items) == 22
    assert items[0] == {
        "line_no": 1,
        "description": "ESP GARIBALDI P.NOIR B.RSE 750ML",
        "code": "000000000001043929",
        "quantity": Decimal("2"),
        "unit": "UN",
        "unit_price": Decimal("47.5"),
        "line_total": Decimal("95.00"),        
    }

def test_parse_nfce_reads_weighed_item():
    # 0.568 x 96.80 = 54.9824, which the page rounds to 54.98
    beef = parse_nfce(read_fixture(CHAVE))["items"][8]
    assert beef["description"] == "BIFE COXAO MOLE ZAFFARI NOV ATM"
    assert beef["quantity"] == Decimal("0.568")
    assert beef["unit"] == "KG"
    assert beef["line_total"] == Decimal("54.98")

def test_parse_nfce_rejects_line_that_doesnt_add_up():
    # Line 1 is 2 x 47.5 = 95.00; make the page say 96.00
    html = read_fixture(CHAVE).replace('<span class="valor">95,00', '<span class="valor">96,00', 1)
    with pytest.raises(ValueError, match="Line 1"):
        parse_nfce(html)

def test_parse_nfce_rejects_missing_item():
    # Drop the first item: the rest no longer add up to the receipt's total.
    html = re.sub(r'<tr id="Item \+ 1">.*?</tr>', "", read_fixture(CHAVE), count=1, flags=re.S)
    with pytest.raises(ValueError, match="items add up"):
        parse_nfce(html)

def test_parse_nfce_reads_layout_version():
    assert parse_nfce(read_fixture(CHAVE))["layout_version"] == "2.07"

def test_parse_nfce_rejects_unknown_layout():
    html = read_fixture(CHAVE).replace("Versão XSLT: 2.07", "Versão XSLT: 2.08")
    with pytest.raises(ValueError, match="2.08"):
        parse_nfce(html)

def test_parse_nfce_reads_payments():
    nfce = parse_nfce(read_fixture(CHAVE))
    assert nfce["payments"] == [{"method": "Cartão de Débito", "amount": Decimal("375.43")}]
    assert nfce["change"] == Decimal("0")

def test_parse_nfce_rejects_payments_that_dont_add_up():
    # Only the payment line's span has the plain "totalNumb" class with this amount.
    html = read_fixture(CHAVE).replace('<span class="totalNumb">375,43', '<span class="totalNumb">375,00', 1)
    with pytest.raises(ValueError, match="payments"):
        parse_nfce(html)

def test_mask_consumer_removes_who_bought():
    fake = "<li><strong>CPF: </strong>000.000.000-00</li><li><strong>Nome: </strong>FULANA DE TAL</li>"
    html = read_fixture(CHAVE).replace("<li><strong>Consumidor não identificado</strong></li>", fake)
    html += "<li>#SOCIO: 123 FULANA#</li>"
    assert "FULANA DE TAL" in html

    masked = mask_consumer(html)

    assert "000.000.000-00" not in masked
    assert "FULANA" not in masked
    assert parse_nfce(masked) == parse_nfce(read_fixture(CHAVE))

def test_mask_consumer_refuses_a_cpf_it_did_not_remove():
    html = read_fixture(CHAVE) + "<li>CPF 000.000.000-00</li>"
    with pytest.raises(ValueError, match="CPF"):
        mask_consumer(html)

# The fixtures by default; point NFCE_PAGES at another folder to check every saved page.
PAGES = Path(os.getenv("NFCE_PAGES") or FIXTURES)

@pytest.mark.parametrize("page", sorted(PAGES.glob("*.html")), ids=lambda page: page.stem[-10:])
def test_every_page_parses(page):
    html = page.read_text(encoding="utf-8")
    nfce = parse_nfce(html)
    assert nfce["chave"] == page.stem
    assert parse_nfce(mask_consumer(html)) == nfce

def test_fixtures_say_nothing_about_who_bought():
    for page in FIXTURES.glob("*.html"):
        html = page.read_text(encoding="utf-8")
        assert mask_consumer(html) == html, page.name
