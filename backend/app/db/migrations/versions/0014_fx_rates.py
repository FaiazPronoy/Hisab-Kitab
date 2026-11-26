"""rates an admin types in, to show what is owed in taka

A new table only; no existing value changes.

Revision ID: 0014
Revises: 0013
"""
from alembic import op

from app.db.models import Base, FxRate

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(op.get_bind(), tables=[FxRate.__table__])


def downgrade():
    FxRate.__table__.drop(op.get_bind(), checkfirst=True)
