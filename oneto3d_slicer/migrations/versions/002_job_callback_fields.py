"""add client job id and callback URL

Revision ID: 002
Revises: 001
Create Date: 2026-12-20
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("jobs")}
    if "client_job_id" not in columns:
        op.add_column("jobs", sa.Column("client_job_id", sa.String(length=64), nullable=True))
        op.create_index("ix_jobs_client_job_id", "jobs", ["client_job_id"])
    if "callback_url" not in columns:
        op.add_column("jobs", sa.Column("callback_url", sa.String(length=1024), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("jobs")}
    indexes = {index["name"] for index in inspect(bind).get_indexes("jobs")}
    if "ix_jobs_client_job_id" in indexes:
        op.drop_index("ix_jobs_client_job_id", table_name="jobs")
    if "callback_url" in columns:
        op.drop_column("jobs", "callback_url")
    if "client_job_id" in columns:
        op.drop_column("jobs", "client_job_id")
