from collections import defaultdict, deque
from time import time

_windows: dict[str, deque[float]] = defaultdict(deque)


def allow(key_id: str, per_minute: int, per_hour: int) -> bool:
    now = time()
    q = _windows[key_id]
    while q and now - q[0] > 3600:
        q.popleft()
    hour_count = len(q)
    minute_count = sum(1 for t in q if now - t <= 60)
    if minute_count >= per_minute or hour_count >= per_hour:
        return False
    q.append(now)
    return True


def reset_limits() -> None:
    _windows.clear()
