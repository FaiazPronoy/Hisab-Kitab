"""an index for findings that point at another invoice, read on every recheck and delete

Revision ID: 0017
Revises: 0016
"""
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE INDEX IF NOT EXISTS ix_validation_results_related ON validation_results (related_invoice_id) WHERE related_invoice_id IS NOT NULL")


def downgrade():
    op.execute("DROP INDEX IF EXISTS ix_validation_results_related")
