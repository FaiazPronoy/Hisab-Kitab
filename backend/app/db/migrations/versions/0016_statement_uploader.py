"""who uploaded a bank statement, by id, so whoever made a bank file cannot confirm it with their own upload

One nullable column on bank_statements; no existing value changes.

Revision ID: 0016
Revises: 0015
"""
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE bank_statements ADD COLUMN IF NOT EXISTS uploaded_by_id INTEGER")


def downgrade():
    op.execute("ALTER TABLE bank_statements DROP COLUMN IF EXISTS uploaded_by_id")
