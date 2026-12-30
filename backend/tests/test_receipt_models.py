"""The receipt tables - phase 2 of the project."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

import database
import models
from conftest import expenditure_payload

CHAVE = "4" * 44

def store(**changes):
    values = {
        "cnpj": "12345678000190",
        "name": "Super Exemplo",
        "address": "Rua A, Centro, Porto Alegre, RS",
        "city": "Porto Alegre",
        "state": "RS",
    }
    return models.DimStore(**{**values, **changes})

def page(chave=CHAVE):
    return models.RawNfcePage(
        chave=chave, url="https://example.com/nfce", html="<html></html>", parser_version="1"
    )

def save(row):
    with database.SessionLocal() as db:
        db.add(row)
        db.commit()
        db.refresh(row)
    return row

def test_a_store_is_saved_once_per_cnpj(client):
    save(store())
    with pytest.raises(IntegrityError):
        save(store(name="Another name"))

def test_a_receipt_page_is_saved_once_per_chave(client):
    save(page())
    with pytest.raises(IntegrityError):
        save(page())

def test_the_fetch_time_is_filled_in(client):
    save(page())
    with database.SessionLocal() as db:
        assert db.get(models.RawNfcePage, CHAVE).fetched_at is not None

def alias(**changes):
    values = {"chain_cnpj": "12345678", "code": "123", "raw_description": "LEITE INTEGRAL 1L"}
    return models.MapProductAlias(**{**values, **changes})

def test_an_alias_is_saved_once_per_chain_code_and_description(client):
    save(alias())
    with pytest.raises(IntegrityError):
        save(alias())

def test_a_new_description_for_the_same_code_is_a_new_alias(client):
    save(alias())
    save(alias(raw_description="LEITE INTEG 1L"))

def test_an_alias_cannot_point_at_a_missing_product(client):
    with pytest.raises(IntegrityError):
        save(alias(product_id=999))

def test_an_alias_source_must_be_a_known_one(client):
    with pytest.raises(IntegrityError):
        save(alias(source="guess"))

def new_expense(client, household, price):
    """Logs an expense through the API and returns its id."""
    response = client.post(
        "/expenditures/", headers=household["a"], json=expenditure_payload(household, price=price)
    )
    assert response.status_code == 200, response.text
    expenses = client.get("/expenditures/", headers=household["a"]).json()
    return max(e["expenditure_id"] for e in expenses)

@pytest.fixture
def parents(client, household):
    """What a receipt points at: its page, its store and its expense."""
    save(page())
    return {
        "chave": CHAVE,
        "store_id": save(store()).store_id,
        "user_id": household["a_id"],
        "expenditure_id": new_expense(client, household, "90.00"),
    }

def receipt(parents, **changes):
    values = {
        "purchased_at": datetime(2026, 10, 8, 8, 15, 0, tzinfo=timezone.utc),
        "gross_total": Decimal("100.00"),
        "discount": Decimal("10.00"),
        "freight": Decimal("0.00"),
        "amount_paid": Decimal("90.00"),
    }
    return models.FactReceipt(**{**parents, **values, **changes})

def item(receipt_id, **changes):
    values = {
        "line_no": 1,
        "code": "123",
        "raw_description": "LEITE INTEGRAL 1L",
        "quantity": Decimal("2.000"),
        "unit": "UN",
        "unit_price": Decimal("5.000"),
        "line_total": Decimal("10.00"),
    }
    return models.FactReceiptItem(receipt_id=receipt_id, **{**values, **changes})

def test_a_chave_becomes_one_receipt(client, household, parents):
    save(receipt(parents))
    other = new_expense(client, household, "50.00")
    with pytest.raises(IntegrityError, match="uq_receipt_chave"):
        save(receipt(parents, expenditure_id=other))

def test_an_expense_has_at_most_one_receipt(parents):
    save(receipt(parents))
    save(page("5" * 44))
    with pytest.raises(IntegrityError, match="uq_receipt_expenditure"):
        save(receipt(parents, chave="5" * 44))

def test_a_receipt_needs_its_saved_page(parents):
    with pytest.raises(IntegrityError, match="fact_receipt_chave_fkey"):
        save(receipt(parents, chave="9" * 44))

def test_a_line_number_appears_once_on_a_receipt(parents):
    receipt_id = save(receipt(parents)).receipt_id
    save(item(receipt_id))
    with pytest.raises(IntegrityError):
        save(item(receipt_id))

def test_deleting_a_receipt_deletes_its_lines(parents):
    receipt_id = save(receipt(parents)).receipt_id
    save(item(receipt_id))
    with database.SessionLocal() as db:
        db.delete(db.get(models.FactReceipt, receipt_id))
        db.commit()
        assert db.get(models.FactReceiptItem, (receipt_id, 1)) is None
        
def test_a_product_keeps_its_protein(client):
    product = save(models.DimProduct(name="PEITO FRANGO", protein="Aves"))
    assert product.protein == "Aves"
