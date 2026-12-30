"""The descriptions to label, most expensive first, as a CSV filled in by hand.

    python -m receipts.labels export    # writes artifacts/labels.csv
    python -m receipts.labels load      # copies the typed labels onto the products
"""
import csv
import os
import sys
from pathlib import Path

import database
import models
from receipts.nfce import parse_nfce
from receipts.normalize import normalize_text

PATH = "artifacts/labels.csv"
# Typed by hand, so an export must carry them over.
TYPED = ["category", "subcategory", "protein"]
# Saved pages of other people's receipts: more to learn from, never expenses.
SAMPLES = "artifacts/samples"
COLUMNS = ["description", *TYPED, "source", "stores", "count", "spend"]

# The classes in notes/07-labeling-guide.md: a category and its subcategories.
TAXONOMY = {
    "Hortifruti": [""],
    "Carnes & peixes": ["Frescos", "Frios & embutidos"],
    "Laticínios & ovos": [""],
    "Padaria": [""],
    "Mercearia": ["Café", "Geral"],
    "Bebidas": [""],
    "Bebidas alcoólicas": [""],
    "Castanhas & oleaginosas": [""],
    "Doces & snacks": [""],
    "Prontos & congelados": [""],
    "Limpeza": [""],
    "Higiene pessoal": [""],
    "Utilidades domésticas": [""],
    "Pet": [""],
    "Outros": [""],
}
PROTEINS = ["", "Bovina", "Suína", "Aves", "Peixes"]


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


def sample_rows(folder: str, ours: set) -> list[dict]:
    """The descriptions on the sample pages that we haven't bought ourselves."""
    found = {}
    for page in sorted(Path(folder).glob("*.html")):
        receipt = parse_nfce(page.read_text(encoding="utf-8"))
        for item in receipt["items"]:
            description = normalize_text(item["description"])
            if description in ours:
                continue
            row = found.setdefault(description, {"stores": set(), "count": 0, "spend": 0})
            row["stores"].add(receipt["store_name"])
            row["count"] += 1
            row["spend"] += item["line_total"]

    rows = [{"description": description,
             "source": "sample",
             "stores": ", ".join(sorted(row["stores"])),
             "count": row["count"],
             "spend": row["spend"]}
            for description, row in found.items()]
    return sorted(rows, key=lambda row: (-row["spend"], row["description"]))


def keep_labels(rows: list[dict], old_rows: list[dict]) -> list[dict]:
    """Today's rows, with the labels already typed in the last export."""
    typed = {old["description"]: old for old in old_rows
             if old["category"] or old["subcategory"] or old.get("protein")}
    merged = []
    for row in rows:
        old = typed.pop(row["description"], {})
        merged.append({**row, **{column: old.get(column, "") for column in TYPED}})
    gone = [{"description": description, "stores": "", "count": 0, "spend": 0,
             **{column: old.get(column, "") for column in TYPED}}
            for description, old in typed.items()]
    return merged + sorted(gone, key=lambda row: row["description"])


def check_label(name: str, category: str, subcategory: str, protein: str) -> None:
    if (subcategory not in TAXONOMY.get(category, [])
            or protein not in PROTEINS
            or (protein and category != "Carnes & peixes")):
        raise ValueError(f"{name}: {category!r} / {subcategory!r} / {protein!r} "
                         "is not in the labelling guide")


def load_rows(db, rows: list[dict]) -> int:
    """Copies each description's labels to its product; returns how many changed."""
    typed = {row["description"]: tuple(row[column] for column in TYPED)
             for row in rows if row["category"]}

    found = {}
    aliases = db.query(models.MapProductAlias).filter(
        models.MapProductAlias.product_id.isnot(None))
    for alias in aliases:
        label = typed.get(normalize_text(alias.raw_description))
        if label:
            found.setdefault(alias.product_id, set()).add(label)

    checked = []
    for product_id, labels in found.items():
        product = db.get(models.DimProduct, product_id)
        if len(labels) > 1:
            raise ValueError(f"{product.name}: different labels {sorted(labels)}")
        label = labels.pop()
        check_label(product.name, *label)
        checked.append((product, [value or None for value in label]))

    changed = 0
    for product, values in checked:
        if [product.category, product.subcategory, product.protein] != values:
            product.category, product.subcategory, product.protein = values
            changed += 1
    db.flush()
    return changed


def main(command: str) -> None:
    if command not in ("export", "load"):
        raise SystemExit("Use: python -m receipts.labels export|load")
    if command == "load":
        with open(PATH, encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
        with database.SessionLocal() as db:
            changed = load_rows(db, rows)
            db.commit()
        print(f"Labelled {changed} products")
        return
    old_rows = []
    if os.path.exists(PATH):
        with open(PATH, encoding="utf-8-sig", newline="") as file:
            old_rows = list(csv.DictReader(file, delimiter=","))
    with database.SessionLocal() as db:
        ours = [{**row, "source": "ours"} for row in description_rows(db)]
    samples = sample_rows(SAMPLES, {row["description"] for row in ours})
    rows = keep_labels(ours + samples, old_rows)
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS, delimiter=",")
        writer.writeheader()
        writer.writerows(rows)
    labelled = sum(bool(row["category"]) for row in rows)
    print(f"Wrote {PATH}: {len(rows)} descriptions, {labelled} labelled")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")