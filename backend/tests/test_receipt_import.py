"""POST /receipts/nfce: a receipt link becomes a receipt and an expense."""
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import database
import models
from conftest import signup_and_login, splits_for
from receipts.nfce import get_nfce_fetcher

# Two receipts from the same Zaffari branch: one with a discount, one without.
CHAVE = "43261193015006000890651030009072711979053620"
OTHER_CHAVE = "43261193015006000890651030009092761341876373"
FIXTURES = Path(__file__).parent / "fixtures" / "nfce"

def link(chave):
    return f"https://dfe-portal.svrs.rs.gov.br/Dfe/QrCodeNFce?p={chave}|2|1|1|ABCDEF"

def read_fixture(chave):
    return (FIXTURES / f"{chave}.html").read_text(encoding="utf-8")

@pytest.fixture
def sefaz():
    """Stands in for SEFAZ. Put a page in the dict to serve it instead of the fixture."""
    from main import app
    pages = {}

    def fetch(url):
        chave = url.split("p=")[1].split("|")[0]
        return pages[chave] if chave in pages else read_fixture(chave)

    app.dependency_overrides[get_nfce_fetcher] = lambda: fetch
    yield pages
    app.dependency_overrides.pop(get_nfce_fetcher, None)


def import_receipt(client, household, headers=None, chave=CHAVE, **changes):
    body = {
        "url": link(chave),
        "category_id": household["category_id"],
        "payment_method_id": household["payment_method_id"],
        **changes,
    }
    return client.post("/receipts/nfce", headers=headers or household["a"], json=body)

def count(model):
    with database.SessionLocal() as db:
        return db.query(model).count()

def assert_nothing_saved():
    for model in (models.RawNfcePage, models.DimStore, models.FactReceipt, models.FactExpenditure):
        assert count(model) == 0, model.__tablename__


def test_a_receipt_becomes_a_shared_expense(client, household, sefaz):
    response = import_receipt(client, household)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["amount_paid"] == "375.43"
    assert body["item_count"] == 22

    [expense] = client.get("/expenditures/", headers=household["a"]).json()
    assert expense["expenditure_id"] == body["expenditure_id"]
    assert Decimal(expense["price"]) == Decimal("375.43") # What was paid, after the discount
    assert expense["is_shared"] is True
    splits = splits_for(body["expenditure_id"])
    assert len(splits) == 2
    assert sum(s["share_amount"] for s in splits) == Decimal("375.43")


def test_the_receipt_and_its_lines_are_saved(client, household, sefaz):
    receipt_id = import_receipt(client, household).json()["receipt_id"]
    issued = datetime(2026 , 11, 20, 12, 6, 52, tzinfo=ZoneInfo("America/Sao_Paulo"))
    with database.SessionLocal() as db:
        receipt = db.get(models.FactReceipt, receipt_id)
        assert receipt.chave == CHAVE
        assert receipt.user_id == household["a_id"]
        assert receipt.purchased_at == issued
        assert (receipt.gross_total, receipt.discount, receipt.freight) == (
            Decimal("395.43"), Decimal("20.00"), Decimal("0.00")        )
        expense = db.get(models.FactExpenditure, receipt.expenditure_id)
        assert expense.transaction_timestamp == issued

        assert db.query(models.FactReceiptItem).count() == 22
        first = db.get(models.FactReceiptItem, (receipt_id, 1))
        assert first.raw_description == "ESP GARIBALDI P.NOIR B.RSE 750ML"
        assert (first.quantity, first.unit, first.line_total) == (
            Decimal("2"), "UN", Decimal("95.00")
        )

def test_two_receipts_from_one_branch_share_the_store(client, household, sefaz):
    assert import_receipt(client, household).status_code == 200
    assert import_receipt(client, household, chave=OTHER_CHAVE).status_code == 200
    assert count(models.DimStore) == 1
    assert count(models.FactReceipt) == 2

def test_the_saved_page_says_nothing_about_who_bought(client, household, sefaz):
    consumer = "<li><strong>CPF:</strong> 000.000.000-00</li>"
    page = read_fixture(CHAVE).replace(
        "<li><strong>Consumidor não identificado</strong></li>", consumer
    )
    assert consumer in page
    sefaz[CHAVE] = page
    assert import_receipt(client, household).status_code == 200
    with database.SessionLocal() as db:
        assert "000.000.000-00" not in db.get(models.RawNfcePage, CHAVE).html


def test_a_receipt_can_be_personal(client, household, sefaz):
    body = import_receipt(client, household, is_shared=False).json()
    [split] = splits_for(body["expenditure_id"])
    assert split["user_id"] == household["a_id"]


def test_a_page_that_cannot_be_read_saves_nothing(client, household, sefaz):
    sefaz[CHAVE] = "<html></html>"
    assert import_receipt(client, household).status_code == 422
    assert_nothing_saved()


def test_a_failed_split_saves_nothing(client, household, sefaz):
    _, carol = signup_and_login(client, "carol") # Not in the household
    assert import_receipt(client, household, headers=carol).status_code == 400
    assert_nothing_saved()


def assert_saved_once():
    for model in (models.RawNfcePage, models.DimStore, models.FactReceipt, models.FactExpenditure):
        assert count(model) == 1, model.__tablename__
    assert count(models.FactReceiptItem) == 22


def test_importing_twice_changes_nothing(client, household, sefaz):
    first = import_receipt(client, household).json()
    second = import_receipt(client, household)
    assert second.status_code == 200, second.text
    assert first["already_imported"] is False
    assert second.json() == {**first, "already_imported": True}
    assert_saved_once()


def test_the_partner_importing_it_changes_nothing(client, household, sefaz):
    first = import_receipt(client, household).json()
    second = import_receipt(client, household, headers=household["b"])
    assert second.status_code == 200, second.text
    assert second.json()["expenditure_id"] == first["expenditure_id"]
    assert_saved_once()


def test_a_removed_expense_stays_removed(client, household, sefaz):
    first = import_receipt(client, household).json()
    client.delete(f"/expenditures/{first["expenditure_id"]}", headers=household["a"])
    second = import_receipt(client, household).json()
    assert second["expense_removed"] is True
    assert client.get("/expenditures", headers=household["a"]).json() == []
    assert_saved_once()