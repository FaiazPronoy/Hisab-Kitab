"""credit and debit notes: the invoice they correct, and where a credit is set

Three nullable columns on invoices; no existing value changes.

Revision ID: 0010
Revises: 0009
"""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

COLUMNS = [
    ("invoices", "related_invoice_number", "VARCHAR(100)"),
    ("invoices", "related_evidence", "JSONB"),
    ("invoices", "applied_to_invoice_id", "UUID"),
]


def upgrade():
    for table, col, typ in COLUMNS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {typ}")
    op.execute("CREATE INDEX IF NOT EXISTS ix_invoices_applied_to_invoice_id ON invoices (applied_to_invoice_id)")


def downgrade():
    op.execute("DROP INDEX IF EXISTS ix_invoices_applied_to_invoice_id")
    for table, col, _ in reversed(COLUMNS):
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {col}")
