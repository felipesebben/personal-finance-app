"""receipts/labels.py: the descriptions to label, exported to a CSV."""
import shutil
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

import database
import models
from conftest import expenditure_payload
from receipts import labels
from receipts.nfce import parse_nfce
from receipts.normalize import normalize_text

# A committed page (no personal data), standing in for someone else's receipt.
SAMPLE = sorted((Path(__file__).parent / "fixtures" / "nfce").glob("*.html"))[0]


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
        {**described("CAFE"), "category": "", "subcategory": "", "protein": ""}]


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
    # never the real sample pages in artifacts/
    monkeypatch.setattr(labels, "SAMPLES", str(tmp_path / "samples"))
    return target


def test_export_writes_a_file_to_type_into(buy, path):
    buy("Mercado Um", ("CAFE", "30.00"), ("PAO FRANCES", "4.50"))

    labels.main("export")

    assert path.read_bytes().startswith(b"\xef\xbb\xbf")  # so editors show accents
    assert path.read_text(encoding="utf-8-sig").splitlines() == [
        "description,category,subcategory,protein,source,stores,count,spend",
        "CAFE,,,,ours,Mercado Um,1,30.00",
        "PAO FRANCES,,,,ours,Mercado Um,1,4.50",
    ]


def test_exporting_again_keeps_what_was_typed(buy, path):
    buy("Mercado Um", ("CAFE", "30.00"))
    labels.main("export")
    text = path.read_text(encoding="utf-8-sig")
    path.write_text(text.replace("CAFE,,,,", "CAFE,Mercearia,Café,,"), encoding="utf-8")

    buy("Mercado Dois", ("CAFE", "20.00"))
    labels.main("export")

    assert path.read_text(encoding="utf-8-sig").splitlines()[1] == (
        'CAFE,Mercearia,Café,,ours,"Mercado Dois, Mercado Um",2,50.00')


def test_a_file_saved_with_semicolons_is_left_alone(buy, path):
    buy("Mercado Um", ("CAFE", "30.00"))
    path.parent.mkdir()
    saved = "description;category;subcategory\nCAFE;Mercearia;\n"
    path.write_text(saved, encoding="utf-8")

    with pytest.raises(KeyError):
        labels.main("export")

    assert path.read_text(encoding="utf-8") == saved


def test_an_unknown_command_says_how_to_use_it(client):
    with pytest.raises(SystemExit, match="export"):
        labels.main("")


@pytest.fixture
def sample(tmp_path):
    """A folder holding one sample page, and what that page lists."""
    folder = tmp_path / "samples"
    folder.mkdir()
    shutil.copy(SAMPLE, folder)
    return folder, parse_nfce(SAMPLE.read_text(encoding="utf-8"))


def test_a_sample_page_adds_its_descriptions(sample):
    folder, page = sample
    wanted = {normalize_text(item["description"]) for item in page["items"]}

    rows = labels.sample_rows(str(folder), set())

    assert {row["description"] for row in rows} == wanted
    assert {row["source"] for row in rows} == {"sample"}
    assert {row["stores"] for row in rows} == {page["store_name"]}
    assert sum(row["count"] for row in rows) == len(page["items"])
    assert sum(row["spend"] for row in rows) == page["gross_total"]
    assert [row["spend"] for row in rows] == sorted((row["spend"] for row in rows), reverse=True)


def test_what_we_already_buy_is_not_listed_as_a_sample(sample):
    folder, page = sample
    ours = normalize_text(page["items"][0]["description"])

    rows = labels.sample_rows(str(folder), {ours})

    assert ours not in [row["description"] for row in rows]


def test_no_samples_folder_means_no_samples(tmp_path):
    assert labels.sample_rows(str(tmp_path / "nothing"), set()) == []


def test_our_descriptions_come_before_the_samples(buy, path, sample):
    buy("Mercado Um", ("CAFE TEST", "0.01"))  # cheaper than anything on the page

    labels.main("export")

    lines = path.read_text(encoding="utf-8-sig").splitlines()[1:]
    assert lines[0].startswith("CAFE TEST,,,,ours,")
    assert len(lines) > 1
    assert all(",,,,sample," in line for line in lines[1:])


def test_a_typed_protein_is_kept_even_when_its_description_is_gone():
    beef = {**typed("CARNE MOIDA", "Carnes & peixes", "Frescos"), "protein": "Bovina"}
    pork = {**typed("LOMBO"), "protein": "Suína"}  # protein typed first

    rows = labels.keep_labels([described("CARNE MOIDA")], [beef, pork])

    assert [(row["description"], row["protein"]) for row in rows] == [
        ("CARNE MOIDA", "Bovina"), ("LOMBO", "Suína")]


def product(db, name, *descriptions):
    """A product with one alias for each printed description."""
    item = models.DimProduct(name=name)
    db.add(item)
    db.flush()
    for number, description in enumerate(descriptions):
        db.add(models.MapProductAlias(
            chain_cnpj="12345678", code=f"{item.product_id}-{number}",
            raw_description=description, product_id=item.product_id))
    db.flush()
    return item


def labelled(description, category, subcategory="", protein=""):
    return {"description": normalize_text(description), "category": category,
            "subcategory": subcategory, "protein": protein}


def labels_of(item):
    return item.category, item.subcategory, item.protein


def test_a_product_takes_the_labels_of_its_description(db):
    chicken = product(db, "PEITO", "Peito  de frango")
    bananas = product(db, "BANANA", "Banana")

    changed = labels.load_rows(db, [
        labelled("Peito de frango", "Carnes & peixes", "Frescos", "Aves"),
        labelled("Banana", "Hortifruti")])

    assert changed == 2
    assert labels_of(chicken) == ("Carnes & peixes", "Frescos", "Aves")
    assert labels_of(bananas) == ("Hortifruti", None, None)  # empty cells stay NULL


def test_loading_again_changes_nothing(db):
    product(db, "BANANA", "Banana")
    rows = [labelled("Banana", "Hortifruti")]
    labels.load_rows(db, rows)
    assert labels.load_rows(db, rows) == 0


def test_a_product_without_a_label_is_left_alone(db):
    bananas = product(db, "BANANA", "Banana", "Banana prata")
    milk = product(db, "LEITE", "Leite")

    changed = labels.load_rows(db, [
        labelled("Banana", "Hortifruti"), labelled("Banana prata", ""),
        labelled("Something never bought", "Bebidas")])

    assert changed == 1
    assert bananas.category == "Hortifruti"
    assert milk.category is None


def test_a_product_with_two_different_labels_stops_the_load(db):
    bananas = product(db, "BANANA", "Banana", "Banana prata")

    with pytest.raises(ValueError, match="BANANA"):
        labels.load_rows(db, [labelled("Banana", "Hortifruti"),
                              labelled("Banana prata", "Doces & snacks")])

    assert bananas.category is None


@pytest.mark.parametrize("category, subcategory, protein", [
    ("Hortifrutti", "", ""),                  # misspelt category
    ("Carnes & peixes", "", ""),              # a subcategory is missing
    ("Hortifruti", "Frescos", ""),            # this category has none
    ("Carnes & peixes", "Frescos", "Frango"), # not one of the four proteins
    ("Hortifruti", "", "Aves"),               # protein outside meat and fish
])
def test_a_label_outside_the_taxonomy_stops_the_load(db, category, subcategory, protein):
    bananas = product(db, "BANANA", "Banana")
    good = product(db, "LEITE", "Leite")

    with pytest.raises(ValueError, match="BANANA"):
        labels.load_rows(db, [labelled("Leite", "Laticínios & ovos"),
                              labelled("Banana", category, subcategory, protein)])

    assert good.category is None and bananas.category is None  # nothing is half loaded


def test_the_load_command_reads_the_file_and_saves(db, tmp_path, monkeypatch):
    product(db, "BANANA", "Banana")
    db.commit()
    path = tmp_path / "labels.csv"
    path.write_text("description,category,subcategory,protein\nBANANA,Hortifruti,,\n",
                    encoding="utf-8-sig")
    monkeypatch.setattr(labels, "PATH", str(path))

    labels.main("load")

    with database.SessionLocal() as other:
        assert other.query(models.DimProduct).one().category == "Hortifruti"
