"""Saves a parsed receipt and the expense it becomes, without committing."""
from datetime import datetime, timezone

from sqlalchemy.orm import Session

import models
from ledger import add_expenditure
from receipts.normalize import measure_item, tidy_city

# Raise this when the parser changes, to know which saved pages to read again.
PARSER_VERSION = "1"


def find_or_add_store(db: Session, nfce: dict) -> models.DimStore:
    store = db.query(models.DimStore).filter(models.DimStore.cnpj == nfce["cnpj"]).first()
    if store is None:
        store = models.DimStore(
            cnpj=nfce["cnpj"],
            name=nfce["store_name"],
            address=nfce["address"],
            city=tidy_city(nfce["city"]),
            state=nfce["state"]
        )
        db.add(store)
        db.flush()
    return store


def ensure_alias(db: Session, chain_cnpj: str, code: str, raw_description: str) -> bool:
    """Makes sure this printed product has an alias row; True if it was new."""
    key = (chain_cnpj, code, raw_description)
    if db.get(models.MapProductAlias, key) is not None:
        return False
    db.add(models.MapProductAlias(
        chain_cnpj=chain_cnpj, code=code, raw_description=raw_description
    ))
    db.flush()
    return True


def save_receipt(db: Session, user_id: int, url: str, html: str, nfce: dict,
                 category_id: int, payment_method_id: int, shared: bool,
                 expenditure: models.FactExpenditure | None = None) -> models.FactReceipt:
    db.add(models.RawNfcePage(
        chave=nfce["chave"], url=url, html=html, parser_version=PARSER_VERSION
    ))
    db.flush() # The receipt points at this page, so it has to exist first
    store = find_or_add_store(db, nfce)
    if expenditure is None:
        expenditure = add_expenditure(db, user_id, {
            "transaction_timestamp": nfce["issued_at"],
            "price": nfce["amount_paid"],
            "category_id": category_id,
            "payment_method_id": payment_method_id,
            "created_at": datetime.now(timezone.utc),
        }, shared=shared)

    receipt = models.FactReceipt(
        chave=nfce["chave"],
        store_id=store.store_id,
        user_id=user_id,
        expenditure_id=expenditure.expenditure_id,
        purchased_at=nfce["issued_at"],
        gross_total=nfce["gross_total"],
        discount=nfce["discount"],
        freight=nfce["freight"],
        amount_paid=nfce["amount_paid"]
    )
    db.add(receipt)
    db.flush() # Assigns receipt_id for the lines

    for item in nfce["items"]:
        ensure_alias(db, store.cnpj[:8], item["code"], item["description"])
        db.add(models.FactReceiptItem(
            receipt_id=receipt.receipt_id,
            line_no=item["line_no"],
            code=item["code"],
            raw_description=item["description"],
            quantity=item["quantity"],
            unit=item["unit"],
            unit_price=item["unit_price"],
            line_total=item["line_total"],
            **measure_item(item["description"], item["unit"], item["unit_price"]),
        ))
    return receipt