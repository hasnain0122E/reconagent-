"""In-memory login rate limiter (spec 09 hardening): 5 failed logins per minute per email."""

import time
from collections import defaultdict, deque
from collections.abc import Callable

MAX_FAILURES = 5
WINDOW_SECONDS = 60.0


class LoginRateLimiter:
    """Sliding-window counter keyed by normalized email address."""

    def __init__(
        self,
        max_failures: int = MAX_FAILURES,
        window_seconds: float = WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._clock = clock
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._failures[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if not bucket:
            self._failures.pop(key, None)
        return bucket

    def retry_after(self, email: str) -> int | None:
        """Seconds until the email may try again, or None if not rate-limited."""
        key = email.strip().lower()
        now = self._clock()
        bucket = self._prune(key, now)
        if len(bucket) < self.max_failures:
            return None
        remaining = self.window_seconds - (now - bucket[0])
        return max(1, int(remaining) + 1)

    def record_failure(self, email: str) -> None:
        key = email.strip().lower()
        now = self._clock()
        self._prune(key, now)
        self._failures[key].append(now)

    def clear(self, email: str) -> None:
        self._failures.pop(email.strip().lower(), None)

    def reset(self) -> None:
        self._failures.clear()


login_limiter = LoginRateLimiter()
