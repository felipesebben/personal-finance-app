"""Measures the receipt lines already saved. Run again when the rules improve."""
import database
import models
from receipts.normalize import measure_item, tidy_city
from receipts.importer import ensure_alias

def measure_items(db) -> int:
    """Fills the phase 3 columns of every line; returns how many changed."""
    changed = 0
    for item in db.query(models.FactReceiptItem):
        values = measure_item(item.raw_description, item.unit, item.unit_price)
        if any(getattr(item, name) != value for name, value in values.items()):
            for name, value in values.items():
                setattr(item, name, value)
            changed += 1
    return changed


def add_missing_aliases(db) -> int:
    """Gives every saved line's product an alias row; returns how many were new."""
    lines = (db.query(models.DimStore.cnpj, models.FactReceiptItem.code,
                      models.FactReceiptItem.raw_description)
            .select_from(models.FactReceiptItem)
            .join(models.FactReceipt,
                  models.FactReceipt.receipt_id == models.FactReceiptItem.receipt_id)
            .join(models.DimStore, models.DimStore.store_id == models.FactReceipt.store_id)
            .all())
    return sum(ensure_alias(db, cnpj[:8], code, description) for cnpj, code, description in lines)


def tidy_stores(db) -> int:
    """Rewrites each store's city with tidy_city; returns how many changed."""
    changed = 0
    for store in db.query(models.DimStore):
        city = tidy_city(store.city)
        if store.city != city:
            store.city = city
            changed += 1
    return changed


if __name__ == "__main__":
    with database.SessionLocal() as db:
        count = measure_items(db)
        added = add_missing_aliases(db)
        stores = tidy_stores(db)
        db.commit()
    print(f"Measured {count} lines, added {added} aliases, tidied {stores} stores.")