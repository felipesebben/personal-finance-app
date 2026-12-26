"""add receipt page, store and product tables

Revision ID: ec6eb980bf53
Revises: 10133ccec128
Create Date: 2026-12-24 14:43:29.336007

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ec6eb980bf53'
down_revision: Union[str, Sequence[str], None] = '10133ccec128'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('dim_product',
    sa.Column('product_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('category', sa.String(length=100), nullable=True),
    sa.Column('subcategory', sa.String(length=100), nullable=True),
    sa.Column('size', sa.Numeric(precision=10, scale=3), nullable=True),
    sa.Column('size_unit', sa.String(length=5), nullable=True),
    sa.PrimaryKeyConstraint('product_id')
    )
    op.create_table('dim_store',
    sa.Column('store_id', sa.Integer(), nullable=False),
    sa.Column('cnpj', sa.CHAR(length=14), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('friendly_name', sa.String(length=255), nullable=True),
    sa.Column('address', sa.String(length=255), nullable=False),
    sa.Column('city', sa.String(length=100), nullable=False),
    sa.Column('state', sa.CHAR(length=2), nullable=False),
    sa.PrimaryKeyConstraint('store_id'),
    sa.UniqueConstraint('cnpj', name='uq_store_cnpj')
    )
    op.create_table('raw_nfce_page',
    sa.Column('chave', sa.CHAR(length=44), nullable=False),
    sa.Column('url', sa.Text(), nullable=False),
    sa.Column('html', sa.Text(), nullable=False),
    sa.Column('fetched_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('parser_version', sa.String(length=20), nullable=False),
    sa.PrimaryKeyConstraint('chave')
    )
    op.create_table('map_product_alias',
    sa.Column('chain_cnpj', sa.CHAR(length=8), nullable=False),
    sa.Column('code', sa.String(length=30), nullable=False),
    sa.Column('raw_description', sa.String(length=255), nullable=False),
    sa.Column('product_id', sa.Integer(), nullable=True),
    sa.Column('source', sa.String(length=10), nullable=True),
    sa.Column('confidence', sa.Numeric(precision=5, scale=4), nullable=True),
    sa.CheckConstraint("source IN ('manual', 'model', 'llm')", name='ck_alias_source'),
    sa.ForeignKeyConstraint(['product_id'], ['dim_product.product_id'], ),
    sa.PrimaryKeyConstraint('chain_cnpj', 'code', 'raw_description')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('map_product_alias')
    op.drop_table('raw_nfce_page')
    op.drop_table('dim_store')
    op.drop_table('dim_product')
