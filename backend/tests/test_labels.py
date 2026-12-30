"""receipts/labels.py: the descriptions to label, exported to a CSV."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest

import database
import models
from conftest import expenditure_payload
from receipts import labels


@pytest.fixture
def db(client):  # client: empties the tables afterwards
    with database.SessionLocal() as session:
        yield session


@pytest.fixture
def buy(client, household, db):
    """Saves one made-up receipt: its expense, page and lines of (description, total)."""
    stores = {}
    bought = []

    def one(store_name, *lines, friendly_name=None):
        number = len(bought) + 1
        response = client.post("/expenditures/", headers=household["a"],
                               json=expenditure_payload(household, price=f"{number}.00"))
        assert response.status_code == 200, response.text
        expenditure_id = max(e["expenditure_id"] for e in
                             client.get("/expenditures/", headers=household["a"]).json())

        if store_name not in stores:
            store = models.DimStore(
                cnpj=str(len(stores) + 1).zfill(14), name=store_name,
                friendly_name=friendly_name, address="Rua A", city="Porto Alegre", state="RS")
            db.add(store)
            db.flush()
            stores[store_name] = store.store_id

        chave = str(number).zfill(44)
        db.add(models.RawNfcePage(
            chave=chave, url="https://example.com/nfce", html="<html></html>", parser_version="1"))
        db.flush()
        receipt = models.FactReceipt(
            chave=chave, store_id=stores[store_name], user_id=household["a_id"],
            expenditure_id=expenditure_id,
            purchased_at=datetime(2026, 10, number, tzinfo=timezone.utc),
            gross_total=Decimal("1.00"), discount=Decimal("0.00"),
            freight=Decimal("0.00"), amount_paid=Decimal("1.00"))
        db.add(receipt)
        db.flush()
        for line_no, (description, total) in enumerate(lines, start=1):
            db.add(models.FactReceiptItem(
                receipt_id=receipt.receipt_id, line_no=line_no, code=str(line_no),
                raw_description=description, quantity=Decimal("1"), unit="UN",
                unit_price=Decimal(total), line_total=Decimal(total)))
        db.commit()
        bought.append(expenditure_id)
        return expenditure_id

    return one


def test_one_row_per_description_however_it_was_printed(db, buy):
    buy("Mercado Um", ("MANT ACME 200G", "10.00"), ("MANT  ACME 200 G", "10.50"))
    buy("Mercado Dois", ("Mant Acme 200g", "12.00"))

    assert labels.description_rows(db) == [{
        "description": "MANT ACME 200 G",
        "stores": "Mercado Dois, Mercado Um",
        "count": 3,
        "spend": Decimal("32.50"),
    }]


def test_the_most_expensive_comes_first(db, buy):
    buy("Mercado Um", ("BANANA", "4.00"), ("CAFE", "30.00"), ("ALFACE", "4.00"))

    assert [row["description"] for row in labels.description_rows(db)] == [
        "CAFE", "ALFACE", "BANANA"]  # same spend: alphabetical


def test_a_store_is_called_by_its_friendly_name(db, buy):
    buy("COMERCIO EXEMPLO LTDA", ("CAFE", "30.00"), friendly_name="Exemplo Centro")

    assert labels.description_rows(db)[0]["stores"] == "Exemplo Centro"


def test_a_removed_expense_is_left_out(client, household, db, buy):
    buy("Mercado Um", ("CAFE", "30.00"))
    removed = buy("Mercado Um", ("CAFE", "30.00"), ("VINHO", "50.00"))
    assert client.delete(f"/expenditures/{removed}", headers=household["a"]).status_code == 200

    rows = labels.description_rows(db)
    assert [(row["description"], row["count"]) for row in rows] == [("CAFE", 1)]


def described(description, spend="10.00"):
    return {"description": description, "stores": "Mercado Um", "count": 1,
            "spend": Decimal(spend)}


def typed(description, category="", subcategory=""):
    """A row as read back from the CSV: every value is text."""
    return {"description": description, "stores": "Mercado Um", "count": "1",
            "spend": "10.00", "category": category, "subcategory": subcategory}


def test_a_new_description_has_blank_labels():
    assert labels.keep_labels([described("CAFE")], []) == [
        {**described("CAFE"), "category": "", "subcategory": ""}]


def test_typed_labels_stay_with_their_description():
    rows = labels.keep_labels(
        [described("VINHO", "50.00"), described("CAFE", "30.00")],
        [typed("CAFE", "Mercearia", "Café")])

    assert [(row["description"], row["category"], row["subcategory"]) for row in rows] == [
        ("VINHO", "", ""), ("CAFE", "Mercearia", "Café")]
    assert rows[1]["spend"] == Decimal("30.00")  # the numbers are today's, not the file's


def test_a_label_whose_description_is_gone_is_kept_at_the_end():
    rows = labels.keep_labels(
        [described("CAFE")],
        [typed("VINHO", "Bebidas alcoólicas"), typed("ALFACE", "Hortifruti"), typed("SAL")])

    assert [(row["description"], row["count"], row["category"]) for row in rows] == [
        ("CAFE", 1, ""),
        ("ALFACE", 0, "Hortifruti"),
        ("VINHO", 0, "Bebidas alcoólicas"),
    ]  # SAL had no label, so there is nothing to keep


@pytest.fixture
def path(tmp_path, monkeypatch):
    """Where the CSV goes during a test, in a folder that doesn't exist yet."""
    target = tmp_path / "artifacts" / "labels.csv"
    monkeypatch.setattr(labels, "PATH", str(target))
    return target


def test_export_writes_a_file_to_type_into(buy, path):
    buy("Mercado Um", ("CAFE", "30.00"), ("PAO FRANCES", "4.50"))

    labels.main("export")

    assert path.read_bytes().startswith(b"\xef\xbb\xbf")  # so editors show accents
    assert path.read_text(encoding="utf-8-sig").splitlines() == [
        "description;category;subcategory;stores;count;spend",
        "CAFE;;;Mercado Um;1;30.00",
        "PAO FRANCES;;;Mercado Um;1;4.50",
    ]


def test_exporting_again_keeps_what_was_typed(buy, path):
    buy("Mercado Um", ("CAFE", "30.00"))
    labels.main("export")
    text = path.read_text(encoding="utf-8-sig")
    path.write_text(text.replace("CAFE;;;", "CAFE;Mercearia;Café;"), encoding="utf-8")

    buy("Mercado Dois", ("CAFE", "20.00"))
    labels.main("export")

    assert path.read_text(encoding="utf-8-sig").splitlines()[1] == (
        "CAFE;Mercearia;Café;Mercado Dois, Mercado Um;2;50.00")


def test_a_file_saved_with_commas_is_left_alone(buy, path):
    buy("Mercado Um", ("CAFE", "30.00"))
    path.parent.mkdir()
    saved = "description,category,subcategory\nCAFE,Mercearia,\n"
    path.write_text(saved, encoding="utf-8")

    with pytest.raises(KeyError):
        labels.main("export")

    assert path.read_text(encoding="utf-8") == saved


def test_an_unknown_command_says_how_to_use_it(client):
    with pytest.raises(SystemExit, match="export"):
        labels.main("")
