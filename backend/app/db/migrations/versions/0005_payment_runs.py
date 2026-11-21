"""payment runs and paid invoices

Revision ID: 0005
Revises: 0004
"""
from alembic import op

from app.db.models import Base, PaymentRun

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

COLUMNS = [
    ("invoices", "payment_run_id", "UUID"),
    ("invoices", "paid_at", "TIMESTAMPTZ"),
]


def upgrade():
    for table, col, typ in COLUMNS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {typ}")
    op.execute("CREATE INDEX IF NOT EXISTS ix_invoices_payment_run_id ON invoices (payment_run_id)")
    Base.metadata.create_all(op.get_bind(), tables=[PaymentRun.__table__])


def downgrade():
    PaymentRun.__table__.drop(op.get_bind(), checkfirst=True)
    for table, col, _ in reversed(COLUMNS):
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {col}")
