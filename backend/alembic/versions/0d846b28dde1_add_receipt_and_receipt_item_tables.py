"""add receipt and receipt item tables

Revision ID: 0d846b28dde1
Revises: ec6eb980bf53
Create Date: 2026-12-24 19:41:50.951132

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0d846b28dde1'
down_revision: Union[str, Sequence[str], None] = 'ec6eb980bf53'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('fact_receipt',
    sa.Column('receipt_id', sa.Integer(), nullable=False),
    sa.Column('chave', sa.CHAR(length=44), nullable=False),
    sa.Column('store_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('expenditure_id', sa.Integer(), nullable=False),
    sa.Column('purchased_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('gross_total', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('discount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('freight', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('amount_paid', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.ForeignKeyConstraint(['chave'], ['raw_nfce_page.chave'], ),
    sa.ForeignKeyConstraint(['expenditure_id'], ['fact_expenditures.expenditure_id'], ),
    sa.ForeignKeyConstraint(['store_id'], ['dim_store.store_id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['dim_user.user_id'], ),
    sa.PrimaryKeyConstraint('receipt_id'),
    sa.UniqueConstraint('chave', name='uq_receipt_chave'),
    sa.UniqueConstraint('expenditure_id', name='uq_receipt_expenditure')
    )
    op.create_table('fact_receipt_item',
    sa.Column('receipt_id', sa.Integer(), nullable=False),
    sa.Column('line_no', sa.Integer(), nullable=False),
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('raw_description', sa.String(length=255), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=10, scale=3), nullable=False),
    sa.Column('unit', sa.String(length=10), nullable=False),
    sa.Column('unit_price', sa.Numeric(precision=12, scale=4), nullable=False),
    sa.Column('line_total', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.ForeignKeyConstraint(['receipt_id'], ['fact_receipt.receipt_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('receipt_id', 'line_no')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('fact_receipt_item')
    op.drop_table('fact_receipt')
