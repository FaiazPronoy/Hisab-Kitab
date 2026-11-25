"""bank statements, their lines, and a column mapping per bank

New tables only; nothing existing changes.

Revision ID: 0008
Revises: 0007
"""
from alembic import op

from app.db.models import Base, BankProfile, BankStatement, BankStatementLine

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TABLES = [BankProfile.__table__, BankStatement.__table__, BankStatementLine.__table__]


def upgrade():
    # 0001 builds every table from the current models, so on a new database these exist already
    Base.metadata.create_all(op.get_bind(), tables=TABLES)


def downgrade():
    for t in reversed(TABLES):
        t.drop(op.get_bind(), checkfirst=True)
