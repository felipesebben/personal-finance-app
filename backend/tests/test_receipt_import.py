"""POST /receipts/nfce: a receipt link becomes a receipt and an expense."""
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import database
import models
from conftest import expenditure_payload, signup_and_login, splits_for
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


def type_in(client, household, headers=None, price="375.43", **changes):
    """Logs the purchase by hand, on the receipt's day, and returns its id."""
    headers = headers or household["a"]
    body = expenditure_payload(
        household, price=price, transaction_timestamp="2026-11-20T09:00:00-03:00", **changes)
    response = client.post("/expenditures/", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return max(e["expenditure_id"] for e in client.get("/expenditures/", headers=headers).json())


def test_a_purchase_typed_by_hand_is_caught(client, household, sefaz):
    typed = type_in(client, household)
    response = import_receipt(client, household)
    assert response.status_code == 409, response.text
    [match] = response.json()["detail"]["duplicates"]
    assert match["expenditure_id"] == typed
    assert count(models.FactReceipt) == 0
    assert count(models.RawNfcePage) == 0
    assert count(models.FactExpenditure) == 1


def test_your_entry_is_caught_however_it_was_typed(client, household, sefaz):
    cash = client.post(
        "/payment_methods/", headers=household["a"], json={"method_name": "Cash"}
    ).json()["payment_method_id"]
    dining = client.post("/categories/", headers=household["a"], json={
        "primary_category": "Food", "sub_category": "Eating Out",
    }).json()["category_id"]
    typed = type_in(client, household, payment_method_id=cash, category_id=dining,
                    is_treat=True)
    response = import_receipt(client, household)
    assert response.status_code == 409, response.text
    [match] = response.json()["detail"]["duplicates"]
    assert match["expenditure_id"] == typed


def test_an_expense_that_has_a_receipt_is_not_offered(client, household, sefaz):
    other = import_receipt(client, household, chave=OTHER_CHAVE).json()
    # Make the first receipt's expense look like this one: same day and price.
    with database.SessionLocal() as db:
        expense = db.get(models.FactExpenditure, other["expenditure_id"])
        expense.price = Decimal("375.43")
        expense.transaction_timestamp = datetime(2026, 11, 20, 9, tzinfo=ZoneInfo("America/Sao_Paulo"))
        db.commit()
    assert import_receipt(client, household).status_code == 200


def test_your_partners_shared_entry_is_caught(client, household, sefaz):
    typed = type_in(client, household, headers=household["b"])
    response = import_receipt(client, household)
    assert response.status_code == 409, response.text
    [match] = response.json()["detail"]["duplicates"]
    assert match["expenditure_id"] == typed
    assert match["logged_by_me"] is False


def test_a_receipt_can_be_linked_to_the_typed_expense(client, household, sefaz):
    typed = type_in(client, household, is_shared=False)
    response = import_receipt(client, household, expenditure_id=typed)
    assert response.status_code == 200, response.text
    assert response.json()["expenditure_id"] == typed
    assert count(models.FactExpenditure) == 1
    assert count(models.FactReceiptItem) == 22
    assert len(splits_for(typed)) == 1 # Stays personal, as typed


def test_it_can_be_imported_as_a_second_purchase(client, household, sefaz):
    typed = type_in(client, household)
    response = import_receipt(client, household, allow_duplicate=True)
    assert response.status_code == 200, response.text
    assert response.json()["expenditure_id"] != typed
    assert count(models.FactExpenditure) == 2


def test_linking_needs_the_same_amount(client, household, sefaz):
    typed = type_in(client, household, price="300.00")
    response = import_receipt(client, household, expenditure_id=typed)
    assert response.status_code == 400, response.text
    assert count(models.FactReceipt) == 0


def test_an_expense_you_cannot_see_cannot_be_linked(client, household, sefaz):
    _, carol = signup_and_login(client, "carol")
    hers = type_in(client, household, headers=carol, is_shared=False)
    assert import_receipt(client, household, expenditure_id=hers).status_code == 404
    assert count(models.FactReceipt) == 0


def test_an_expense_takes_one_receipt_only(client, household, sefaz):
    first = import_receipt(client, household).json()
    response = import_receipt(
        client, household, chave=OTHER_CHAVE, expenditure_id=first["expenditure_id"])
    assert response.status_code == 400, response.text
    assert "already has a receipt" in response.json()["detail"]
    assert count(models.FactReceipt) == 1


def test_a_receipt_is_read_back_with_its_lines(client, household, sefaz):
    receipt_id = import_receipt(client, household).json()["receipt_id"]
    response = client.get(f"/receipts/{receipt_id}", headers=household["a"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["amount_paid"], body["discount"]) == ("375.43", "20.00")
    assert body["item_count"] == len(body["items"]) == 22
    assert body["items"][0]["line_no"] == 1
    assert body["items"][0]["description"] == "ESP GARIBALDI P.NOIR B.RSE 750ML"

def test_receipts_are_listed_newest_first(client, household, sefaz):
    import_receipt(client, household)
    import_receipt(client, household, chave=OTHER_CHAVE)
    receipts = client.get("/receipts/", headers=household["b"]).json()
    dates = [r["purchased_at"] for r in receipts]
    assert len(dates) == 2
    assert dates == sorted(dates, reverse=True)


def test_an_outsider_sees_no_receipts(client, household, sefaz):
    receipt_id = import_receipt(client, household).json()["receipt_id"]
    _, carol = signup_and_login(client, "carol")
    assert client.get("/receipts/", headers=carol).json() == []
    assert client.get(f"/receipts/{receipt_id}", headers=carol).status_code == 404


def test_removing_the_expense_hides_the_receipt(client, household, sefaz):
    first = import_receipt(client, household).json()
    client.delete(f"/expenditures/{first['expenditure_id']}", headers=household["a"])
    assert client.get("/receipts/", headers=household["a"]).json() == []
    assert client.get(f"/receipts/{first['receipt_id']}", headers=household["a"]).status_code == 404

def test_gate_every_fixture_twice_changes_nothing(client, household, sefaz):
    """Phase 2's gate: importing again writes nothing, and every total matches."""
    chaves = sorted(page.stem for page in FIXTURES.glob("*.html"))
    saved = (models.RawNfcePage, models.DimStore, models.FactReceipt,
             models.FactReceiptItem, models.FactExpenditure, models.FactExpenditureSplit)

    for chave in chaves:
        response = import_receipt(client, household, chave=chave, allow_duplicate=True)
        assert response.status_code == 200, response.text
    before = [count(model) for model in saved]

    for chave in chaves:
        assert import_receipt(client, household, chave=chave).json()["already_imported"] is True
    assert [count(model) for model in saved] == before

    with database.SessionLocal() as db:
        receipts = db.query(models.FactReceipt).all()
        assert len(receipts) == len(chaves)
        for receipt in receipts:
            expense = db.get(models.FactExpenditure, receipt.expenditure_id)
            assert expense.price == receipt.amount_paid


def test_each_line_is_measured(client, household, sefaz):
    receipt_id = import_receipt(client, household).json()["receipt_id"]
    with database.SessionLocal() as db:
        first = db.get(models.FactReceiptItem, (receipt_id, 1))
        assert first.normalized_description == "ESP GARIBALDI P.NOIR B.RSE 750 ML"
        assert (first.size, first.size_unit) == (Decimal("0.750"), "L")
        assert first.price_per_unit == (first.unit_price / Decimal("0.750")).quantize(Decimal("0.0001"))

        items = db.query(models.FactReceiptItem).all()
        assert all(item.price_per_unit is not None for item in items)
        weighed = [item for item in items if item.unit == "KG"]
        assert weighed
        for item in weighed:
            assert (item.size, item.size_unit, item.price_per_unit) == (1, "KG", item.unit_price)


def test_lines_imported_earlier_are_measured_once(client, household, sefaz):
    from receipts.backfill import measure_items

    import_receipt(client, household)
    measured = ("normalized_description", "size", "size_unit", "price_per_unit")
    with database.SessionLocal() as db:
        db.query(models.FactReceiptItem).update({name: None for name in measured})
        db.commit()

        assert measure_items(db) == 22
        db.commit()
        assert measure_items(db) == 0  # nothing left to change

        first = db.query(models.FactReceiptItem).filter_by(line_no=1).one()
        assert (first.size, first.size_unit) == (Decimal("0.750"), "L")


def alias_keys():
    with database.SessionLocal() as db:
        return {(a.chain_cnpj, a.code, a.raw_description) for a in db.query(models.MapProductAlias)}


def line_keys():
    """(chain, code, description) of every saved line: what each alias should be."""
    with database.SessionLocal() as db:
        rows = (db.query(models.DimStore.cnpj, models.FactReceiptItem.code,
                         models.FactReceiptItem.raw_description)
                .select_from(models.FactReceiptItem)
                .join(models.FactReceipt,
                      models.FactReceipt.receipt_id == models.FactReceiptItem.receipt_id)
                .join(models.DimStore, models.DimStore.store_id == models.FactReceipt.store_id))
        return {(cnpj[:8], code, description) for cnpj, code, description in rows}


def test_an_import_adds_an_alias_for_each_new_product(client, household, sefaz):
    import_receipt(client, household)
    assert alias_keys() == line_keys()

    import_receipt(client, household, chave=OTHER_CHAVE)  # same chain
    assert alias_keys() == line_keys()
    with database.SessionLocal() as db:
        assert all(alias.product_id is None for alias in db.query(models.MapProductAlias))


def test_an_alias_is_added_once_and_keeps_its_product(client, household):
    from receipts.importer import ensure_alias

    with database.SessionLocal() as db:
        assert ensure_alias(db, "93015006", "1", "PAO CACETINHO") is True
        assert ensure_alias(db, "93015006", "1", "PAO CACETINHO") is False  # same receipt, twice
        product = models.DimProduct(name="Pao frances")
        db.add(product)
        db.flush()
        alias = db.get(models.MapProductAlias, ("93015006", "1", "PAO CACETINHO"))
        alias.product_id = product.product_id
        db.commit()

        assert ensure_alias(db, "93015006", "1", "PAO CACETINHO") is False
        assert alias.product_id == product.product_id


def test_lines_imported_earlier_get_their_alias(client, household, sefaz):
    from receipts.backfill import add_missing_aliases

    import_receipt(client, household)
    with database.SessionLocal() as db:
        db.query(models.MapProductAlias).delete()
        db.commit()

        assert add_missing_aliases(db) == len(line_keys())
        db.commit()
        assert add_missing_aliases(db) == 0
    assert alias_keys() == line_keys()


def test_stores_get_their_city_written_one_way(client, household, sefaz):
    from receipts.backfill import tidy_stores

    import_receipt(client, household)
    with database.SessionLocal() as db:
        store = db.query(models.DimStore).one()
        assert store.city == "Porto Alegre"  # the page prints it in capitals

        store.city = "PORTO ALEGRE"  # as saved before this rule
        db.commit()
        assert tidy_stores(db) == 1
        db.commit()
        assert tidy_stores(db) == 0
        assert store.city == "Porto Alegre"


def test_the_review_list_shows_each_description_once_failures_first(client, household, sefaz):
    from receipts.review import review_rows

    import_receipt(client, household)
    import_receipt(client, household, chave=OTHER_CHAVE)  # same branch
    with database.SessionLocal() as db:
        db.query(models.DimStore).one().friendly_name = "Zaffari Bom Fim"
        db.commit()
        rows = review_rows(db)

    assert len(rows) == len(line_keys())
    assert {row["store"] for row in rows} == {"Zaffari Bom Fim"}
    without_size = [row["has_size"] for row in rows].count(False)
    assert without_size > 0
    assert not any(row["has_size"] for row in rows[:without_size])


def test_the_review_list_prints(client, household, sefaz, capsys):
    from receipts import review

    import_receipt(client, household)
    review.main()
    printed = capsys.readouterr().out
    assert "ESP GARIBALDI P.NOIR B.RSE 750ML" in printed
    assert "without a size" in printed
