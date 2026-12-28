"""Links printed aliases to products through a CSV edited by hand.

    python -m receipts.products export    # writes artifacts/products.csv
    python -m receipts.products apply     # reads it back
"""
import csv
import os
import sys

import database
import models
from receipts.normalize import normalize_text

PATH = "artifacts/products.csv"
COLUMNS = ["product", "chain", "code", "description"]


def alias_rows(db) -> list[dict]:
    """One row per alias: the product it has, or a suggested name."""
    rows = []
    for alias in db.query(models.MapProductAlias):
        product = db.get(models.DimProduct, alias.product_id) if alias.product_id else None
        rows.append({
            "product": product.name if product else normalize_text(alias.raw_description),
            "chain": alias.chain_cnpj,
            "code": alias.code,
            "description": alias.raw_description,
        })
    return sorted(rows, key=lambda row: (row["product"], row["chain"], row["code"]))


def new_product(db, name: str, alias: models.MapProductAlias) -> models.DimProduct:
    line = db.query(models.FactReceiptItem).filter_by(
        code=alias.code, raw_description=alias.raw_description).first()
    product = models.DimProduct(
        name=name,
        size=line.size if line else None,
        size_unit=line.size_unit if line else None,
    )
    db.add(product)
    db.flush()
    return product


def apply_rows(db, rows: list[dict]) -> int:
    """Links each alias to the product named on its row; returns how many moved."""
    products = {product.name: product for product in db.query(models.DimProduct)}
    moved = 0
    for row in rows:
        key = (row["chain"], row["code"], row["description"])
        alias = db.get(models.MapProductAlias, key)
        if alias is None:
            raise ValueError(f"No alias for {key}: was a column changed?")
        name = normalize_text(row["product"])
        if name and name not in products:
            products[name] = new_product(db, name, alias)
        product_id = products[name].product_id if name else None
        if alias.product_id != product_id:
            alias.product_id = product_id
            alias.source = "manual" if name else None
            moved += 1
    db.flush()
    linked = db.query(models.MapProductAlias.product_id).filter(
        models.MapProductAlias.product_id.isnot(None))
    db.query(models.DimProduct).filter(
        models.DimProduct.product_id.notin_(linked)).delete(synchronize_session=False)
    return moved


def main(command: str) -> None:
    with database.SessionLocal() as db:
        if command == "export":
            os.makedirs(os.path.dirname(PATH), exist_ok=True)
            with open(PATH, "w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, COLUMNS, delimiter=";")
                writer.writeheader()
                writer.writerows(alias_rows(db))
            print(f"Wrote {PATH}")
        elif command == "apply":
            with open(PATH, encoding="utf-8-sig", newline="") as file:
                moved = apply_rows(db, list(csv.DictReader(file, delimiter=";")))
            db.commit()
            print(f"Moved {moved} aliases, {db.query(models.DimProduct).count()} products.")
        else:
            raise SystemExit("Use: python -m receipts.products export|apply")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
