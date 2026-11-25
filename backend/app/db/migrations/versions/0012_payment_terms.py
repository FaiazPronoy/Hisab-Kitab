"""payment terms as printed, and the due date they give when none is printed

Two nullable columns on invoices; no existing value changes.

Revision ID: 0012
Revises: 0011
"""
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

COLUMNS = [("invoices", "payment_terms", "JSONB"), ("invoices", "terms_due_date", "DATE")]


def upgrade():
    for table, col, typ in COLUMNS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {typ}")


def downgrade():
    for table, col, _ in reversed(COLUMNS):
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {col}")
