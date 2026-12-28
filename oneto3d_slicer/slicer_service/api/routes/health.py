import time

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from slicer_service.db.models import Profile
from slicer_service.db.session import get_db
from slicer_service.runtime import get_storage

router = APIRouter()
_STARTED_AT = time.time()


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    available = int(db.scalar(select(func.count()).select_from(Profile)) or 0)
    expected = 4
    ready = available >= expected
    return {
        "status": "ok" if ready else "degraded",
        "uptime": max(0.0, time.time() - _STARTED_AT),
        "profiles": {
            "ready": ready,
            "expected": expected,
            "available": available,
        },
    }


@router.get("/ready")
def ready(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    get_storage().ping()
    return {"status": "ready"}
