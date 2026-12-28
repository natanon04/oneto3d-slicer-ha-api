"""initial slicer schema

Revision ID: 001
Revises:
Create Date: 2026-10-08
"""

from alembic import op

from slicer_service.db.base import Base
from slicer_service.db import models  # noqa: F401

revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind)
