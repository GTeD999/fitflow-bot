import time
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from db.models.app_setting import AppSetting

_cache: dict[str, tuple[bool, float]] = {}
CACHE_TTL = 60.0


async def get_flag(session: AsyncSession, key: str, default: bool = True) -> bool:
    now = time.monotonic()
    if key in _cache:
        val, ts = _cache[key]
        if now - ts < CACHE_TTL:
            return val

    r = await session.execute(select(AppSetting).where(AppSetting.key == key))
    setting = r.scalar_one_or_none()
    val = (setting.value == "true") if setting else default
    _cache[key] = (val, now)
    return val


def bust_flag_cache(key: str) -> None:
    _cache.pop(key, None)
