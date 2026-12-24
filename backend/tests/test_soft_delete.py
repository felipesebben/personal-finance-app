"""Removing an expense keeps the row but takes it out of everything; an admin may set who paid."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

import database
from config import settings
from etl.main import extract_allocations, extract_cashflow, extract_data

NOW = datetime.now(ZoneInfo("America/Sao_Paulo")).replace(hour=12, minute=0, second=0, microsecond=0)


def log(client, household, headers="a", **extra):
    body = {
        "transaction_timestamp": NOW.isoformat(), "price": "100.00",
        "category_id": household["category_id"], "payment_method_id": household["payment_method_id"], **extra,
    }
    return client.post("/expenditures/", headers=household[headers], json=body)


def only_id(client, household):
    return client.get("/expenditures/", headers=household["a"]).json()[0]["expenditure_id"]


def test_removed_expense_counts_nowhere_and_can_be_restored(client, household):
    a, b = household["a"], household["b"]
    assert log(client, household).status_code == 200
    assert log(client, household, is_shared=False, price="7.00").status_code == 200
    ids = [e["expenditure_id"] for e in client.get("/expenditures/", headers=a).json()]

    def seen():
        month = NOW.strftime("%Y-%m")
        day = NOW.date().isoformat()
        get = lambda path: client.get(path, headers=a).json()
        return {
            "list": len(get("/expenditures/")),
            "balance": get("/balances/")["transfers"],
            "summary": get("/summary/")["me"]["total"],
            "shared": get("/analytics/shared")["rows"],
            "shared_list": get(f"/analytics/shared/expenses?month={month}"),
            "shared_day": get(f"/analytics/shared/expenses?day={day}"),
            "shared_daily": get("/analytics/shared/daily")["rows"],
            "personal": get("/analytics/personal")["rows"],
            "personal_list": get("/analytics/personal/expenses"),
            "personal_daily": get("/analytics/personal/daily")["rows"],
            "first": get("/analytics/shared")["first_date"],
            "etl": [extract(database.engine) for extract in (extract_data, extract_allocations, extract_cashflow)],
        }

    before = seen()
    assert before["list"] == 2 and before["balance"]

    for expenditure_id in ids:
        assert client.delete(f"/expenditures/{expenditure_id}", headers=b if expenditure_id == ids[0] else a).status_code in (200, 404)
    for expenditure_id in ids:
        client.delete(f"/expenditures/{expenditure_id}", headers=a)

    after = seen()
    etl = after.pop("etl")
    assert all(df is None or df.empty for df in etl)
    assert after == {
        "list": 0, "balance": [], "summary": "0.00", "shared": [], "shared_list": [], "shared_day": [],
        "shared_daily": [], "personal": [], "personal_list": [], "personal_daily": [], "first": None,
    }

    removed = client.get("/expenditures/removed", headers=a).json()
    assert {e["expenditure_id"] for e in removed} == set(ids)
    assert removed[0]["deleted_at"] and removed[0]["deleted_by"]["full_name"] in ("alice", "bob")
    # The partner sees the shared one only, and nobody can edit or remove it again.
    assert len(client.get("/expenditures/removed", headers=b).json()) == 1
    assert client.patch(f"/expenditures/{ids[0]}", headers=a, json={"price": "1.00"}).status_code == 404
    assert client.delete(f"/expenditures/{ids[0]}", headers=a).status_code == 404
    # Logging it again isn't a duplicate of the removed one.
    assert log(client, household).status_code == 200

    for expenditure_id in ids:
        assert client.post(f"/expenditures/{expenditure_id}/restore", headers=a).status_code == 200
    assert client.get("/expenditures/removed", headers=a).json() == []
    assert len(client.get("/expenditures/", headers=a).json()) == 3


@pytest.fixture
def alice_is_admin(monkeypatch):
    monkeypatch.setattr(settings, "admin_emails", frozenset({"alice@example.com"}))


def test_admin_can_set_who_paid(client, household, alice_is_admin):
    a, b = household["a"], household["b"]
    assert client.get("/users/me", headers=a).json() == {"user_id": household["a_id"], "is_admin": True}
    assert client.get("/users/me", headers=b).json()["is_admin"] is False

    assert log(client, household, paid_by_user_id=household["b_id"]).status_code == 200
    expense = client.get("/expenditures/", headers=a).json()[0]
    assert expense["user"]["user_id"] == household["b_id"]
    transfer = client.get("/balances/", headers=a).json()["transfers"][0]
    assert (transfer["from_user_id"], transfer["amount"]) == (household["a_id"], "60.00")

    edited = client.patch(f"/expenditures/{expense['expenditure_id']}", headers=a,
                          json={"paid_by_user_id": household["a_id"]})
    assert edited.status_code == 200, edited.text
    assert edited.json()["user"]["user_id"] == household["a_id"]
    assert edited.json()["updated_at"]
    assert client.get("/balances/", headers=a).json()["transfers"][0]["from_user_id"] == household["b_id"]


def test_others_cannot_set_who_paid(client, household, alice_is_admin):
    assert log(client, household, "b", paid_by_user_id=household["a_id"]).status_code == 403
    assert log(client, household, "b", paid_by_user_id=household["b_id"]).status_code == 200
    expense_id = only_id(client, household)
    resp = client.patch(f"/expenditures/{expense_id}", headers=household["b"],
                        json={"paid_by_user_id": household["a_id"]})
    assert resp.status_code == 403


def test_payer_must_be_in_the_household(client, household, alice_is_admin):
    assert log(client, household, paid_by_user_id=999).status_code == 400
