import logging
from typing import Any, Callable, Optional

from django.core.cache import cache

logger = logging.getLogger(__name__)


def safe_cache_get(key: str, default: Any = None) -> Any:
    try:
        return cache.get(key, default)
    except Exception:
        logger.warning(
            "Cache GET failed for key '%s'; falling back.", key, exc_info=True
        )
        return default


def safe_cache_set(key: str, value: Any, timeout: Optional[int] = None) -> bool:
    try:
        cache.set(key, value, timeout=timeout)
        return True
    except Exception:
        logger.warning("Cache SET failed for key '%s'; continuing.", key, exc_info=True)
        return False


def safe_cache_delete(key: str) -> bool:
    try:
        cache.delete(key)
        return True
    except Exception:
        logger.warning(
            "Cache DELETE failed for key '%s'; continuing.", key, exc_info=True
        )
        return False


def safe_cache_get_or_set(
    key: str, loader: Callable[[], Any], timeout: int = 300
) -> Any:
    cached = safe_cache_get(key)
    if cached is not None:
        return cached
    value = loader()
    safe_cache_set(key, value, timeout=timeout)
    return value
