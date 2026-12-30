from sqlalchemy import Column, Boolean, CheckConstraint, Date, Integer, Numeric, DateTime, ForeignKey, String, UniqueConstraint, exists, func, CHAR, Text
from sqlalchemy.orm import aliased, column_property, relationship
from database import Base


class DimUser(Base):
    __tablename__ = "dim_user"

    user_id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    # Store the hash, not the password itself
    hashed_password = Column(String, nullable=False)
    full_name = Column(String)

    # Relationship - one user has many expenditures
    expenditures = relationship("FactExpenditure", back_populates="user", foreign_keys="FactExpenditure.user_id")

class DimPaymentMethod(Base):
    __tablename__ = "dim_payment_method"
    payment_method_id = Column(Integer, primary_key=True)
    method_name = Column(String(255), nullable=False)
    institution = Column(String(255), nullable=True)
    is_credit = Column(Boolean, default=False)
    # A household account both people fund in advance: what it pays for is
    # already settled between them, so it never makes anyone owe anyone.
    is_joint = Column(Boolean, nullable=False, server_default="false", default=False)

    __table_args__ = (
        UniqueConstraint("method_name", "institution", name="uq_payment_method"),
    )

class HouseholdSetting(Base):
    __tablename__ = "household_setting"
    user_id = Column(Integer, ForeignKey("dim_user.user_id"), primary_key=True)
    share_pct = Column(Numeric(5, 4), nullable=False)

    user = relationship("DimUser")

class CategoryTarget(Base):
    """
    What the household means to spend a month in a primary category, or in
    one sub-category of it (shared expenses, full price): the bullet charts'
    dark tick on Our expenses. Keyed by name, as the analytics group by it;
    sub_category '' is the whole primary category. A category without a row
    has no target. A sub-category target follows a decision ("half as much
    grooming") and stands apart from its category's.
    """
    __tablename__ = "category_target"
    primary_category = Column(String(255), primary_key=True)
    sub_category = Column(String(255), primary_key=True, server_default="")
    amount = Column(Numeric(10, 2), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_category_target_amount_positive"),
    )


class DimCategory(Base):
    __tablename__ = "dim_category"
    category_id = Column(Integer, primary_key=True, index=True)
    primary_category = Column(String(255), nullable=False)
    sub_category = Column(String(255), nullable=False)
    cost_type = Column(String(50), nullable=False)
    # Expenses in this category are for the pets, so Add expense asks which
    # one (see FactExpenditure.pet_id).
    for_pets = Column(Boolean, nullable=False, server_default="false", default=False)

    __table_args__ = (
        UniqueConstraint('primary_category', 'sub_category',name="uq_category"),
    )


class DimPet(Base):
    __tablename__ = "dim_pet"
    pet_id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False, unique=True)


class FactExpenditure(Base):
    __tablename__ = "fact_expenditures"

    expenditure_id = Column(Integer, primary_key=True, index=True)
    transaction_timestamp = Column(DateTime(timezone=True), nullable=False)
    price = Column(Numeric(10, 2), nullable=False)
    nature = Column(String, default="Normal")
    # Whether it's shared isn't stored: see has_other_share, defined below
    # FactExpenditureSplit. (The old is_shared column was dropped in
    # migration "drop is_shared from fact_expenditures".)

    # Installment tracking
    current_installment = Column(Integer, default=1)
    total_installments = Column(Integer, default=1)

    # Foreign keys
    user_id = Column(Integer, ForeignKey("dim_user.user_id"), nullable=False)
    category_id = Column(Integer, ForeignKey("dim_category.category_id"))
    payment_method_id = Column(Integer, ForeignKey("dim_payment_method.payment_method_id"))
    # Only for a for_pets category: the pet it was for, or NULL for all of
    # them ("Both"). Always NULL for any other category.
    pet_id = Column(Integer, ForeignKey("dim_pet.pet_id", name="fk_fact_expenditures_pet_id"), nullable=True)
    # "It's on me": shared and split as usual, so it counts in everyone's
    # share, but the payer treated, so nobody owes them for it.
    is_treat = Column(Boolean, nullable=False, server_default="false", default=False)

    # When it was logged, as opposed to transaction_timestamp (the day it's
    # for: a bill paid early is dated on its due date). The joint account's
    # balance counts an expense from the earlier of the two, the moment the
    # money left. NULL on expenses logged before this column existed.
    created_at = Column(DateTime(timezone=True), nullable=True, server_default=func.now())

    # The trace of the last edit (PATCH /expenditures/{id}): when and by
    # whom. Both NULL on an expense never edited since it was logged.
    # Deleting that account keeps the edit's time and forgets who.
    updated_at = Column(DateTime(timezone=True), nullable=True)
    updated_by_user_id = Column(
        Integer, ForeignKey("dim_user.user_id", name="fk_fact_expenditures_updated_by", ondelete="SET NULL"),
        nullable=True,
    )

    # Removing an expense keeps the row (soft delete): deleted_at set means it
    # counts nowhere and only the Removed view shows it, until restored. Both
    # NULL on a live expense; deleting that account keeps the time and forgets who.
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by_user_id = Column(
        Integer, ForeignKey("dim_user.user_id", name="fk_fact_expenditures_deleted_by", ondelete="SET NULL"),
        nullable=True,
    )

    # Define the relationships
    user = relationship("DimUser", back_populates="expenditures", foreign_keys=[user_id])
    deleted_by = relationship("DimUser", foreign_keys=[deleted_by_user_id])
    updated_by = relationship("DimUser", foreign_keys=[updated_by_user_id])
    category = relationship("DimCategory")
    payment_method = relationship("DimPaymentMethod")
    pet = relationship("DimPet")
    # Its allocation rows, read-only here: ledger.py writes them, and the
    # database deletes them with the expense (ON DELETE CASCADE).
    splits = relationship("FactExpenditureSplit", viewonly=True, order_by="FactExpenditureSplit.user_id")

class FactExpenditureSplit(Base):
    __tablename__ = "fact_expenditure_split"

    expenditure_id = Column(Integer, ForeignKey("fact_expenditures.expenditure_id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(Integer, ForeignKey("dim_user.user_id"), primary_key=True)
    share_pct = Column(Numeric(5, 4), nullable=False)
    share_amount = Column(Numeric(10, 2), nullable=False)

    # split_source = "household_default" (used the current household ratio)
    # "manual" (this expense's split was deliberately overridden)
    # "not_shared" (personal expense, not split – one row at 100%)
    split_source = Column(String, nullable=False)
    expenditure = relationship("FactExpenditure")
    user = relationship("DimUser")



# Whether an expense is shared is derived from its allocation rows: it's
# shared when someone other than the payer bears part of it. Defined here, after FactExpenditureSplit exists, so every
# query and response uses the same definition (FactExpenditure.has_other_share).
_other_share = aliased(FactExpenditureSplit)
FactExpenditure.has_other_share = column_property(
    exists().where(
        _other_share.expenditure_id == FactExpenditure.expenditure_id,
        _other_share.user_id != FactExpenditure.user_id,
    )
)

class FactSettlement(Base):
    """
    Money moved between household members to square up shared expenses.
    Subtracts out of the /balances/ net position: when Bob pays Alice 40,
    Bob's net rises by 40 and Alice's falls by 40.
    """
    __tablename__ = "fact_settlement"

    settlement_id = Column(Integer, primary_key=True, index=True)
    # When the money actually moved.
    settled_at = Column(DateTime(timezone=True), nullable=False)
    # Which month's balance this squares up (first day of that month), or
    # NULL for a payment against the running all-time balance. Kept apart
    # from settled_at because October is usually settled in early November.
    period_month = Column(Date, nullable=True)
    from_user_id = Column(Integer, ForeignKey("dim_user.user_id"), nullable=False)
    to_user_id = Column(Integer, ForeignKey("dim_user.user_id"), nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    note = Column(String, nullable=True)
    recorded_by_user_id = Column(Integer, ForeignKey("dim_user.user_id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_settlement_amount_positive"),
        CheckConstraint("from_user_id <> to_user_id", name="ck_settlement_distinct_users"),
    )

    from_user = relationship("DimUser", foreign_keys=[from_user_id])
    to_user = relationship("DimUser", foreign_keys=[to_user_id])


class FactJointEntry(Base):
    """
    Money going into a joint account, so the app knows what's left in it.
    A "deposit" adds to the pot; a "balance" says what the bank showed at
    that moment (the starting balance, or a correction when unlogged
    spending has made the app drift). What's left is the latest balance
    plus deposits since, minus what the account paid since. Who deposited
    isn't recorded: the pot is the household's, and deposits never affect
    who owes whom.
    """
    __tablename__ = "fact_joint_entry"

    joint_entry_id = Column(Integer, primary_key=True)
    payment_method_id = Column(Integer, ForeignKey("dim_payment_method.payment_method_id"), nullable=False)
    kind = Column(String(20), nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    entry_at = Column(DateTime(timezone=True), nullable=False)
    note = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("kind IN ('deposit', 'balance')", name="ck_joint_entry_kind"),
        CheckConstraint("amount >= 0", name="ck_joint_entry_amount_not_negative"),
    )

    payment_method = relationship("DimPaymentMethod")


class PasswordResetToken(Base):
    """
    A one-time password-reset link. Only the SHA-256 of the token is stored,
    so a leaked database (or pgAdmin screen) can't be used to reset anyone's
    password; the raw token exists only in the email that was sent.
    """
    __tablename__ = "password_reset_token"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("dim_user.user_id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False)
    # Set when the token is redeemed, or superseded by a newer request.
    used_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_password_reset_token_hash"),
    )

    user = relationship("DimUser")


class DimStore(Base):
    """One branch of a supermarket. The chain is the first 8 digits of the CNPJ."""
    __tablename__ = "dim_store"

    store_id = Column(Integer, primary_key=True)
    cnpj = Column(CHAR(14), nullable=False)
    name = Column(String(255), nullable=False)
    # What we call it, when the registered name isn't recognizable.
    friendly_name = Column(String(255), nullable=True)
    address = Column(String(255), nullable=False)
    city = Column(String(100), nullable=False)
    state = Column(CHAR(2), nullable=False)

    __table_args__ = (
        UniqueConstraint("cnpj", name="uq_store_cnpj"),
    )


class RawNfcePage(Base):
    """One fetched receipt page, stored only after mask_consumer()."""
    __tablename__ = "raw_nfce_page"

    chave = Column(CHAR(44), primary_key=True)
    url = Column(Text, nullable=False)
    html = Column(Text, nullable=False)
    fetched_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    parser_version = Column(String(20), nullable=False)


class DimProduct(Base):
    """A product as we think of it, whichever chain sold it."""
    __tablename__ = "dim_product"

    product_id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    # The grocery taxonomy, separate from dim_category. Labelled in phase 4.
    category = Column(String(100), nullable=True)
    subcategory = Column(String(100), nullable=True)
    protein = Column(String(20), nullable=True)
    size = Column(Numeric(10, 3), nullable=True)
    size_unit = Column(String(5), nullable=True)


class MapProductAlias(Base):
    """One code and description at one chain, and the product it stands for."""
    __tablename__ = "map_product_alias"

    chain_cnpj = Column(CHAR(8), primary_key=True)
    code = Column(String(30), primary_key=True)
    raw_description = Column(String(255), primary_key=True)
    # NULL until someone, or the model, says which product it is.
    product_id = Column(Integer, ForeignKey("dim_product.product_id"), nullable=True)
    source = Column(String(10), nullable=True)
    confidence = Column(Numeric(5, 4), nullable=True)

    __table_args__ = (
        CheckConstraint("source IN ('manual', 'model', 'llm')", name="ck_alias_source"),
    )


class FactReceipt(Base):
    """One purchase, read from a saved page, and the expense it became."""
    __tablename__ = "fact_receipt"

    receipt_id = Column(Integer, primary_key=True)
    chave = Column(CHAR(44), ForeignKey("raw_nfce_page.chave"), nullable=False)
    store_id = Column(Integer, ForeignKey("dim_store.store_id"), nullable=False)
    # Who imported it; who paid is on the expense.
    user_id = Column(Integer, ForeignKey("dim_user.user_id"), nullable=False)
    expenditure_id = Column(Integer, ForeignKey("fact_expenditures.expenditure_id"), nullable=False)
    purchased_at = Column(DateTime(timezone=True), nullable=False)
    gross_total = Column(Numeric(10, 2), nullable=False)
    discount = Column(Numeric(10, 2), nullable=False)
    freight = Column(Numeric(10, 2), nullable=False)
    amount_paid = Column(Numeric(10, 2), nullable=False)

    __table_args__ = (
        UniqueConstraint("chave", name="uq_receipt_chave"),
        UniqueConstraint("expenditure_id", name="uq_receipt_expenditure"),
    )


class FactReceiptItem(Base):
    """One printed line of a receipt, with prices as printed."""
    __tablename__ = "fact_receipt_item"

    receipt_id = Column(Integer, ForeignKey("fact_receipt.receipt_id", ondelete="CASCADE"), primary_key=True)
    line_no = Column(Integer, primary_key=True)
    code = Column(String(30), nullable=False)
    raw_description = Column(String(255), nullable=False)
    quantity = Column(Numeric(10, 3), nullable=False)
    unit = Column(String(10), nullable=False)
    unit_price = Column(Numeric(12, 4), nullable=False)
    line_total = Column(Numeric(10, 2), nullable=False)
    # Read from the description by receipts/normalize.py; empty until measured.
    normalized_description = Column(String(255), nullable=True)
    size = Column(Numeric(10, 3), nullable=True)
    size_unit = Column(String(5), nullable=True)
    price_per_unit = Column(Numeric(12, 4), nullable=True)