"""/stores/: what we call each supermarket branch a receipt came from."""
from test_receipt_import import import_receipt, sefaz  # noqa: F401 (sefaz is a fixture)


def only_store(client, household):
    [store] = client.get("/stores/", headers=household["a"]).json()
    return store


def rename(client, household, store_id, name):
    return client.patch(f"/stores/{store_id}", headers=household["a"], json={"friendly_name": name})


def test_a_friendly_name_is_shown_on_receipts(client, household, sefaz):
    import_receipt(client, household)
    store = only_store(client, household)
    assert store["friendly_name"] is None
    response = rename(client, household, store["store_id"], "  Zaffari Ipiranga  ")
    assert response.status_code == 200, response.text
    assert response.json()["friendly_name"] == "Zaffari Ipiranga"
    assert response.json()["name"] == store["name"]
    [receipt] = client.get("/receipts/", headers=household["a"]).json()
    assert receipt["store_name"] == "Zaffari Ipiranga"


def test_a_blank_name_goes_back_to_the_registered_one(client, household, sefaz):
    import_receipt(client, household)
    store = only_store(client, household)
    rename(client, household, store["store_id"], "Zaffari")
    assert rename(client, household, store["store_id"], "  ").json()["friendly_name"] is None
    [receipt] = client.get("/receipts/", headers=household["a"]).json()
    assert receipt["store_name"] == store["name"]


def test_an_unknown_store_or_a_long_name_is_refused(client, household):
    assert rename(client, household, 999, "X").status_code == 404
    assert rename(client, household, 999, "x" * 256).status_code == 422
