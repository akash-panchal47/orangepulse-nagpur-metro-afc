"""Authentication security helpers including login rate limiting."""

from django.core.cache import cache

LOGIN_FAIL_LIMIT = 10
LOGIN_FAIL_WINDOW_SECONDS = 60


class LoginRateLimitExceeded(Exception):
    """Raised when too many failed login attempts occur in a short window."""


def _login_cache_key(ip_address: str, identifier: str) -> str:
    ip_part = (ip_address or 'unknown').strip()
    id_part = (identifier or 'anon').strip().lower()
    return f"login_fail:{ip_part}:{id_part}"


def check_login_rate_limit(ip_address: str, identifier: str):
    key = _login_cache_key(ip_address, identifier)
    if cache.get(key, 0) >= LOGIN_FAIL_LIMIT:
        raise LoginRateLimitExceeded(
            'Too many failed login attempts. Please wait 1 minute before trying again.'
        )


def record_failed_login(ip_address: str, identifier: str):
    key = _login_cache_key(ip_address, identifier)
    count = cache.get(key, 0)
    if count == 0:
        cache.set(key, 1, timeout=LOGIN_FAIL_WINDOW_SECONDS)
    else:
        cache.incr(key)


def clear_failed_login(ip_address: str, identifier: str):
    cache.delete(_login_cache_key(ip_address, identifier))
