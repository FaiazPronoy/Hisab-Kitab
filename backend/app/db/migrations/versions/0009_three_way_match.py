"""purchase order lines and goods received notes for the three-way match

New tables only; nothing existing changes.

Revision ID: 0009
Revises: 0008
"""
from alembic import op

from app.db.models import Base, GoodsReceipt, GoodsReceiptLine, PurchaseOrderLine

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

TABLES = [PurchaseOrderLine.__table__, GoodsReceipt.__table__, GoodsReceiptLine.__table__]


def upgrade():
    Base.metadata.create_all(op.get_bind(), tables=TABLES)


def downgrade():
    for t in reversed(TABLES):
        t.drop(op.get_bind(), checkfirst=True)
