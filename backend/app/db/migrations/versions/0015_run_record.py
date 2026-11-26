"""how each invoice was read: provider, model, prompt and schema versions, tokens, cost and time

One nullable column on invoices; no existing value changes.

Revision ID: 0015
Revises: 0014
"""
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE invoices ADD COLUMN IF NOT EXISTS run_record JSONB")


def downgrade():
    op.execute("ALTER TABLE invoices DROP COLUMN IF EXISTS run_record")
