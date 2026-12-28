from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from slicer_service.api.errors import ApiError
from slicer_service.auth.deps import require_permission
from slicer_service.db.models import ApiKey, Profile, ProfileVersion
from slicer_service.db.session import get_db

router = APIRouter()


def _profile_payload(printer: Profile, materials: list[Profile]) -> dict:
    return {
        "printer": printer.profile_id,
        "materials": [m.display_name for m in materials],
        "layer_heights": printer.layer_heights or [],
        "infill": {"min": 0, "max": 100},
    }


@router.get("/v1/profiles")
def list_profiles(
    printer: str | None = None,
    db: Session = Depends(get_db),
    _key: ApiKey = Depends(require_permission("profiles:read")),
) -> dict:
    materials = db.scalars(select(Profile).where(Profile.kind == "material").order_by(Profile.profile_id)).all()
    printers = db.scalars(select(Profile).where(Profile.kind == "printer").order_by(Profile.profile_id)).all()
    if printer:
        row = next((p for p in printers if p.profile_id == printer), None)
        if row is None:
            raise ApiError(400, "PROFILE_NOT_FOUND", "printer profile not found")
        return _profile_payload(row, materials)
    return {"items": [_profile_payload(p, materials) for p in printers]}


@router.get("/v1/profiles/{profile_id}/versions")
def list_versions(
    profile_id: str,
    db: Session = Depends(get_db),
    _key: ApiKey = Depends(require_permission("profiles:read")),
) -> dict:
    profile = db.get(Profile, profile_id)
    if profile is None:
        raise ApiError(404, "NOT_FOUND", "profile not found")
    versions = db.scalars(
        select(ProfileVersion).where(ProfileVersion.profile_id == profile_id).order_by(ProfileVersion.id)
    ).all()
    return {"profile_id": profile_id, "versions": [{"version": v.version} for v in versions]}
