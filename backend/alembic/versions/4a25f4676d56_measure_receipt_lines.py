"""measure receipt lines

Revision ID: 4a25f4676d56
Revises: 0d846b28dde1
Create Date: 2026-12-28 18:13:57.192529

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4a25f4676d56'
down_revision: Union[str, Sequence[str], None] = '0d846b28dde1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('fact_receipt_item', sa.Column('normalized_description', sa.String(length=255), nullable=True))
    op.add_column('fact_receipt_item', sa.Column('size', sa.Numeric(precision=10, scale=3), nullable=True))
    op.add_column('fact_receipt_item', sa.Column('size_unit', sa.String(length=5), nullable=True))
    op.add_column('fact_receipt_item', sa.Column('price_per_unit', sa.Numeric(precision=12, scale=4), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('fact_receipt_item', 'price_per_unit')
    op.drop_column('fact_receipt_item', 'size_unit')
    op.drop_column('fact_receipt_item', 'size')
    op.drop_column('fact_receipt_item', 'normalized_description')
