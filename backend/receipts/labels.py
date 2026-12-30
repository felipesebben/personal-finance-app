"""The descriptions to label, most expensive first, as a CSV filled in by hand."""
import models
from receipts.normalize import normalize_text


def description_rows(db) -> list[dict]:
    """One row per normalized description, over receipts whose expense is still there."""
    lines = (db.query(models.FactReceiptItem, models.DimStore)
             .select_from(models.FactReceiptItem)
             .join(models.FactReceipt,
                   models.FactReceipt.receipt_id == models.FactReceiptItem.receipt_id)
             .join(models.DimStore, models.DimStore.store_id == models.FactReceipt.store_id)
             .join(models.FactExpenditure,
                   models.FactExpenditure.expenditure_id == models.FactReceipt.expenditure_id)
             .filter(models.FactExpenditure.deleted_at.is_(None)))

    found = {}
    for item, store in lines:
        description = normalize_text(item.raw_description)
        row = found.setdefault(description, {"stores": set(), "count": 0, "spend": 0})
        row["stores"].add(store.friendly_name or store.name)
        row["count"] += 1
        row["spend"] += item.line_total

    rows = [{"description": description,
             "stores": ", ".join(sorted(row["stores"])),
             "count": row["count"],
             "spend": row["spend"]}
            for description, row in found.items()]
    return sorted(rows, key=lambda row: (-row["spend"], row["description"]))


def keep_labels(rows: list[dict], old_rows: list[dict]) -> list[dict]:
    """Today's rows, with the labels already typed in the last export."""
    typed = {old["description"]: old for old in old_rows
             if old["category"] or old["subcategory"]}
    merged = []
    for row in rows:
        old = typed.pop(row["description"], {})
        merged.append({**row,
                       "category": old.get("category", ""),
                       "subcategory": old.get("subcategory", "")})
    gone = [{"description": description, "stores": "", "count": 0, "spend": 0,
             "category": old["category"], "subcategory": old["subcategory"]}
            for description, old in typed.items()]
    return merged + sorted(gone, key=lambda row: row["description"])