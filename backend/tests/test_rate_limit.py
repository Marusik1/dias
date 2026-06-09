from app.core.rate_limit import FixedWindowRateLimiter


def test_rate_limiter_allows_within_limit():
    limiter = FixedWindowRateLimiter(max_attempts=2, window_seconds=60)

    assert limiter.hit("user", now=100.0) is True
    assert limiter.hit("user", now=101.0) is True


def test_rate_limiter_blocks_after_limit():
    limiter = FixedWindowRateLimiter(max_attempts=2, window_seconds=60)

    assert limiter.hit("user", now=100.0) is True
    assert limiter.hit("user", now=101.0) is True
    assert limiter.hit("user", now=102.0) is False


def test_rate_limiter_resets_after_window():
    limiter = FixedWindowRateLimiter(max_attempts=2, window_seconds=10)

    assert limiter.hit("user", now=100.0) is True
    assert limiter.hit("user", now=101.0) is True
    assert limiter.hit("user", now=111.0) is True
