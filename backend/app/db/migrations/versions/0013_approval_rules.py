"""approval rules, delegations and the approval steps given on an invoice

New tables only; with no rule in the table the app approves as before.

Revision ID: 0013
Revises: 0012
"""
from alembic import op

from app.db.models import ApprovalRule, Base, Delegation, InvoiceApproval

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

TABLES = [ApprovalRule.__table__, Delegation.__table__, InvoiceApproval.__table__]


def upgrade():
    Base.metadata.create_all(op.get_bind(), tables=TABLES)


def downgrade():
    for t in reversed(TABLES):
        t.drop(op.get_bind(), checkfirst=True)
