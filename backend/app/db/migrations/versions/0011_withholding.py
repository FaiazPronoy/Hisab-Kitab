"""VDS and TDS: a category per supplier, and the amounts withheld on each payment

One new table and three nullable columns; nothing existing changes.

Revision ID: 0011
Revises: 0010
"""
from alembic import op

from app.db.models import Base, SupplierWithholding

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

COLUMNS = [("payment_items", "gross", "NUMERIC(18, 4)"), ("payment_items", "vds", "NUMERIC(18, 4)"), ("payment_items", "tds", "NUMERIC(18, 4)")]


def upgrade():
    for table, col, typ in COLUMNS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {typ}")
    Base.metadata.create_all(op.get_bind(), tables=[SupplierWithholding.__table__])


def downgrade():
    SupplierWithholding.__table__.drop(op.get_bind(), checkfirst=True)
    for table, col, _ in reversed(COLUMNS):
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {col}")
