"""reviewer notes, people managed in the app, and where a document came from

Revision ID: 0006
Revises: 0005
"""
from alembic import op

from app.db.models import Base, InvoiceNote

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

COLUMNS = [
    ("users", "is_admin", "BOOLEAN NOT NULL DEFAULT false"),
    ("users", "active", "BOOLEAN NOT NULL DEFAULT true"),
    ("users", "approval_limit", "NUMERIC(18, 4)"),
    ("documents", "source", "VARCHAR(20) DEFAULT 'upload'"),
    ("documents", "sender", "VARCHAR(255)"),
]


def upgrade():
    for table, col, typ in COLUMNS:
        op.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {typ}")
    # whoever approves today keeps running the team
    op.execute("UPDATE users SET is_admin = true WHERE role = 'approver' AND NOT EXISTS (SELECT 1 FROM users WHERE is_admin)")
    Base.metadata.create_all(op.get_bind(), tables=[InvoiceNote.__table__])


def downgrade():
    InvoiceNote.__table__.drop(op.get_bind(), checkfirst=True)
    for table, col, _ in reversed(COLUMNS):
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {col}")
