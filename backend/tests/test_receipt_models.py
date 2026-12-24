"""The receipt tables - phase 2 of the project."""
import pytest
from sqlalchemy.exc import IntegrityError

import database
import models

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

def page():
    return models.RawNfcePage(
        chave=CHAVE, url="https://example.com/nfce", html="<html></html>", parser_version="1"
    )

def save(row):
    with database.SessionLocal() as db:
        db.add(row)
        db.commit()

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