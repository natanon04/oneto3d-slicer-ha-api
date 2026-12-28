from sqlalchemy import func, select
from sqlalchemy.orm import Session

from slicer_service.db.models import JobLog


def append_log(db: Session, job_id: str, event: str, payload: dict) -> JobLog:
    next_seq = db.scalar(select(func.coalesce(func.max(JobLog.seq), 0)).where(JobLog.job_id == job_id)) or 0
    row = JobLog(job_id=job_id, seq=int(next_seq) + 1, event=event, payload=payload)
    db.add(row)
    db.flush()
    return row
