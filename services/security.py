import time

_user_cooldowns: dict[int, float] = {}


def check_rate_limit(user_id: int, cooldown_seconds: int) -> bool:
    now = time.time()
    last = _user_cooldowns.get(user_id, 0)

    if now - last < cooldown_seconds:
        return False

    _user_cooldowns[user_id] = now
    return True
