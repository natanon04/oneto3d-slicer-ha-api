"""Give an existing API key one more permission:

    python -m slicer_service.grant_permission <key_id> convert:create

Without arguments it lists the keys (never their secrets).
"""

import sys

from sqlalchemy import select

from slicer_service.auth.constants import SLICER_PERMISSIONS
from slicer_service.db.models import ApiKey, AuditLog
from slicer_service.db.session import get_session_factory


def main(argv: list[str]) -> int:
    db = get_session_factory()()
    try:
        if not argv:
            for key in db.scalars(select(ApiKey).order_by(ApiKey.created_at)):
                print(key.key_id, key.name, key.client_type, "enabled" if key.enabled else "disabled", *key.permissions)
            return 0
        if len(argv) != 2 or argv[1] not in SLICER_PERMISSIONS:
            print(__doc__, file=sys.stderr)
            return 2
        key = db.get(ApiKey, argv[0])
        if key is None:
            print("no such key", file=sys.stderr)
            return 1
        if argv[1] not in key.permissions:
            key.permissions = sorted({*key.permissions, argv[1]})
            db.add(
                AuditLog(actor_key_id=key.key_id, action="api_key.grant", target_type="api_key", target_id=key.key_id)
            )
            db.commit()
        print(key.key_id, *key.permissions)
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
