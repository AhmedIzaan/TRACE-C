"""A shared limit on Gemini requests per minute, kept in Redis so every worker counts against the same budget.

Fixed window: one counter per clock minute (INCR, expires by itself). Over the limit, wait for the next minute.
A burst across a minute boundary can reach twice the limit; set GEMINI_RPM with that in mind.
Redis is passed in, so scripts without Redis simply pass no limiter.
"""
import time


class RateLimiter:
    def __init__(self, redis, per_minute, key="fyp:gemini:rpm", clock=time.time, sleep=time.sleep):
        self.redis, self.per_minute, self.key, self.clock, self.sleep = redis, per_minute, key, clock, sleep

    def wait(self, timeout=None):
        """Return when one more request is allowed (it is counted). per_minute <= 0 means no limit."""
        deadline = self.clock() + timeout if timeout is not None else None
        while self.per_minute > 0:
            now = self.clock()
            window = int(now // 60)
            name = f"{self.key}:{window}"
            count = self.redis.incr(name)
            if count == 1:
                self.redis.expire(name, 120)
            if count <= self.per_minute:
                return
            delay = max(0.5, (window + 1) * 60 - now + 0.05)
            if deadline is not None and now + delay >= deadline:
                raise TimeoutError("The shared model rate limit is busy. Try again shortly.")
            self.sleep(delay)
