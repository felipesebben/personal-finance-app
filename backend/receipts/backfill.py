"""Measures the receipt lines already saved. Run again when the rules improve."""
import database
import models
from receipts.normalize import measure_item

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


if __name__ == "__main__":
    with database.SessionLocal() as db:
        count = measure_items(db)
        db.commit()
    print(f"Measured {count} lines.")