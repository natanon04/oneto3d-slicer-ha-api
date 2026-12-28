from ulid import ULID


def new_job_id() -> str:
    return f"job_{ULID()}"
