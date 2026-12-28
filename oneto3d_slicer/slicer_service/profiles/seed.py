from sqlalchemy import select
from sqlalchemy.orm import Session

from slicer_service.db.models import Profile, ProfileVersion


def seed_profiles(db: Session) -> None:
    catalog = [
        ("bambu_a1", "printer", "Bambu A1", [0.08, 0.12, 0.16, 0.20, 0.24], "printers/bambu_a1.json"),
        ("pla", "material", "PLA", None, "materials/pla.json"),
        ("petg", "material", "PETG", None, "materials/petg.json"),
        ("asa", "material", "ASA", None, "materials/asa.json"),
    ]
    for profile_id, kind, name, heights, relpath in catalog:
        existing = db.get(Profile, profile_id)
        if existing is None:
            db.add(Profile(profile_id=profile_id, kind=kind, display_name=name, layer_heights=heights))
            db.flush()
        elif heights and existing.layer_heights != heights:
            existing.layer_heights = heights
        version = db.scalar(
            select(ProfileVersion).where(
                ProfileVersion.profile_id == profile_id,
                ProfileVersion.version == "1.0.0",
            )
        )
        if version is None:
            db.add(ProfileVersion(profile_id=profile_id, version="1.0.0", file_relpath=relpath))
    db.commit()
