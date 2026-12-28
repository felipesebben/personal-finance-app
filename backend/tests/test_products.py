"""receipts/products.py: aliases become products through a CSV edited by hand."""
import pytest

import database
import models
from receipts import products
from receipts.importer import ensure_alias

# Made up: the same butter as two chains might print it, and one bread under two codes.
BUTTER_A = ("11111111", "1", "MANT ACME S/SAL 200G")
BUTTER_B = ("22222222", "7", "MANTEIGA ACME 200g SSAL")
BREAD_A = ("11111111", "2", "PAO CACETINHO")
BREAD_B = ("11111111", "3", "PAO CACETINHO")


@pytest.fixture
def db(client):  # client: empties the tables afterwards
    with database.SessionLocal() as session:
        for key in (BUTTER_A, BUTTER_B, BREAD_A, BREAD_B):
            ensure_alias(session, *key)
        session.commit()
        yield session


def product_of(db, key):
    alias = db.get(models.MapProductAlias, key)
    return db.get(models.DimProduct, alias.product_id) if alias.product_id else None


def rename(rows, key, name):
    for row in rows:
        if (row["chain"], row["code"], row["description"]) == key:
            row["product"] = name


def names(db):
    return sorted(product.name for product in db.query(models.DimProduct))


def test_each_alias_is_offered_under_its_own_text(db):
    rows = products.alias_rows(db)
    assert [row["product"] for row in rows] == [
        "MANT ACME S/SAL 200 G", "MANTEIGA ACME 200 G SSAL", "PAO CACETINHO", "PAO CACETINHO"]


def test_rows_with_the_same_name_become_one_product(db):
    rows = products.alias_rows(db)
    rename(rows, BUTTER_B, "mant acme s/sal 200g")  # typed any old way

    assert products.apply_rows(db, rows) == 4
    db.commit()

    assert names(db) == ["MANT ACME S/SAL 200 G", "PAO CACETINHO"]
    assert product_of(db, BUTTER_A) is product_of(db, BUTTER_B)
    assert product_of(db, BREAD_A) is product_of(db, BREAD_B)
    assert db.get(models.MapProductAlias, BUTTER_B).source == "manual"


def test_applying_again_changes_nothing(db):
    products.apply_rows(db, products.alias_rows(db))
    db.commit()
    assert products.apply_rows(db, products.alias_rows(db)) == 0


def test_a_renamed_row_moves_and_leaves_no_empty_product(db):
    products.apply_rows(db, products.alias_rows(db))
    db.commit()
    rows = products.alias_rows(db)
    rename(rows, BUTTER_B, "MANT ACME S/SAL 200 G")

    assert products.apply_rows(db, rows) == 1
    db.commit()
    assert names(db) == ["MANT ACME S/SAL 200 G", "PAO CACETINHO"]


def test_an_emptied_name_unlinks_the_alias(db):
    products.apply_rows(db, products.alias_rows(db))
    db.commit()
    rows = products.alias_rows(db)
    rename(rows, BUTTER_B, "  ")

    products.apply_rows(db, rows)
    db.commit()
    assert product_of(db, BUTTER_B) is None


def test_a_row_that_matches_no_alias_stops_everything(db):
    rows = products.alias_rows(db)
    rows[-1]["code"] = "3.0E+00"  # what a spreadsheet does to codes
    with pytest.raises(ValueError):
        products.apply_rows(db, rows)


def test_the_file_goes_out_and_comes_back(db, tmp_path, monkeypatch):
    monkeypatch.setattr(products, "PATH", str(tmp_path / "products.csv"))
    products.main("export")
    products.main("apply")
    db.expire_all()
    assert len(names(db)) == 3
