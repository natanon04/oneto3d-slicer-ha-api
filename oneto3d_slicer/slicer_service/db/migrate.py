from __future__ import annotations

import hashlib
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from slicer_service.config import get_settings

# Stable advisory lock id for concurrent API/worker container startup on PostgreSQL.
_MIGRATION_ADVISORY_LOCK = int.from_bytes(
    hashlib.sha256(b"oneto3d.slicer.alembic.migrate").digest()[:8],
    byteorder="big",
    signed=True,
)


def alembic_config(database_url: str | None = None) -> Config:
    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    url = database_url or get_settings().database_url
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def _upgrade_head(database_url: str) -> None:
    command.upgrade(alembic_config(database_url), "head")


def run_migrations(database_url: str | None = None) -> None:
    """Apply Alembic migrations. Concurrent callers on PostgreSQL serialize via pg_advisory_lock."""
    url = database_url or get_settings().database_url
    scheme = url.split("://", 1)[0]
    if scheme.startswith("postgresql"):
        engine = create_engine(url, poolclass=NullPool)
        try:
            with engine.connect() as conn:
                autocommit = conn.execution_options(isolation_level="AUTOCOMMIT")
                autocommit.execute(
                    text("SELECT pg_advisory_lock(:lock_id)"),
                    {"lock_id": _MIGRATION_ADVISORY_LOCK},
                )
                try:
                    _upgrade_head(url)
                finally:
                    autocommit.execute(
                        text("SELECT pg_advisory_unlock(:lock_id)"),
                        {"lock_id": _MIGRATION_ADVISORY_LOCK},
                    )
        finally:
            engine.dispose()
        return
    _upgrade_head(url)


def main() -> None:
    run_migrations()


if __name__ == "__main__":
    main()
