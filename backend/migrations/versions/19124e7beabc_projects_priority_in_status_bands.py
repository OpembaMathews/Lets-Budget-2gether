"""projects priority in status bands

Every active project now comes before any planning one, then on hold, then completed and
cancelled. This puts existing projects in that order, keeping their order inside each band.

Revision ID: 19124e7beabc
Revises: a719fcc0ea33
Create Date: 2026-12-05
"""
from alembic import op
import sqlalchemy as sa


revision = '19124e7beabc'
down_revision = 'a719fcc0ea33'
branch_labels = None
depends_on = None

BAND = {"active": 0, "planning": 1, "on_hold": 2, "completed": 3, "cancelled": 3}


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, status FROM goal ORDER BY rank, id")).fetchall()
    ordered = sorted(rows, key=lambda r: BAND.get(r.status, 3))
    for rank, row in enumerate(ordered, start=1):
        conn.execute(sa.text("UPDATE goal SET rank = :rank WHERE id = :id"), {"rank": rank, "id": row.id})


def downgrade() -> None:
    pass  # the earlier order is not kept; the banded order works with older code too
