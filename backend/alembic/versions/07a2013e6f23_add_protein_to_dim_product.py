"""add protein to dim_product

Revision ID: 07a2013e6f23
Revises: 4a25f4676d56
Create Date: 2026-12-30 18:38:34.825105

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '07a2013e6f23'
down_revision: Union[str, Sequence[str], None] = '4a25f4676d56'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('dim_product', sa.Column('protein', sa.String(length=20), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('dim_product', 'protein')
