import pytest
from unittest.mock import MagicMock
from egress_proxy.rate_limiter import RateLimiter


def make_redis(tokens=3.0, last_refill=None):
    import time
    redis = MagicMock()
    pipe = MagicMock()
    ts = last_refill or time.time()
    pipe.execute.return_value = [{b"tokens": str(tokens).encode(), b"last_refill": str(ts).encode()}]
    redis.pipeline.return_value = pipe
    return redis


def test_allows_when_tokens_available():
    redis = make_redis(tokens=2.0)
    rl = RateLimiter(redis, default_rps=1.0, default_burst=3)
    assert rl.check_and_consume("example.com") is True


def test_blocks_when_no_tokens():
    redis = make_redis(tokens=0.0)
    rl = RateLimiter(redis, default_rps=0.0, default_burst=3)
    result = rl.check_and_consume("example.com")
    assert result is False


def test_wildcard_limit_applies_when_exact_host_missing():
    redis = MagicMock()
    pipe = MagicMock()
    pipe.execute.return_value = [{}]
    redis.pipeline.return_value = pipe
    rl = RateLimiter(redis, default_rps=1.0, default_burst=3)
    rl.configure_domain("*.partslink24.com", rps=10.0, burst=60)
    assert rl.check_and_consume("cdn.partslink24.com") is True
    mapping = redis.hset.call_args.kwargs["mapping"]
    assert mapping["tokens"] == 59.0


def test_empty_bucket_initialises_to_burst():
    redis = MagicMock()
    pipe = MagicMock()
    pipe.execute.return_value = [{}]
    redis.pipeline.return_value = pipe
    rl = RateLimiter(redis, default_rps=1.0, default_burst=5)
    result = rl.check_and_consume("newdomain.com")
    assert result is True
