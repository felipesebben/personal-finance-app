"""Lists every printed description with what we read from it, failures first."""
import database
import models
from receipts.normalize import parse_size

def review_rows(db) -> list[dict]:
    """One row per store and description, as last bought."""
    lines = (db.query(models.FactReceiptItem, models.DimStore)
            .select_from(models.FactReceiptItem)
            .join(models.FactReceipt,
                   models.FactReceipt.receipt_id == models.FactReceiptItem.receipt_id)
             .join(models.DimStore, models.DimStore.store_id == models.FactReceipt.store_id)
             .order_by(models.FactReceipt.purchased_at))
    latest = {}
    for item, store in lines: # oldest first, so a later purchase overwrites
        latest[(store.store_id, item.raw_description)] = {
            "store": store.friendly_name or store.name,
            "description": item.raw_description,
            "has_size": item.unit == "KG" or parse_size(item.normalized_description) is not None,
            "size": item.size,
            "size_unit": item.size_unit,
            "price_per_unit": item.price_per_unit,            
        }
    # False sorts before True, so the failures lead; then the dearest of each unit
    return sorted(latest.values(), key=lambda row: (
        row["has_size"], row["size_unit"], -row["price_per_unit"]))

def main() -> None:
    with database.SessionLocal() as db:
        rows = review_rows(db)
    for row in rows:
        size = f"{float(row['size']):g} {row['size_unit']}" if row["has_size"] else "NO SIZE"
        print(f"{row['description'][:40]:40}  {size:>10}  "
              f"{row['price_per_unit']:8.2f}  {row['store'][:24]}")
    missing = sum(not row["has_size"] for row in rows)
    print(f"{len(rows)} descriptions, {missing} without a size")


if __name__ == "__main__":
    main()