"""JWT tokens and a sliding-window rate limiter."""
from __future__ import annotations

import time
from collections import defaultdict, deque

import jwt


class AuthError(Exception):
    pass


class RateLimited(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__("rate limit exceeded")
        self.retry_after = retry_after


def issue_token(user_id: str, secret: str, ttl_s: int, now: float | None = None) -> str:
    t = int(now if now is not None else time.time())
    return jwt.encode({"sub": user_id, "iat": t, "exp": t + ttl_s}, secret, algorithm="HS256")


def read_token(token: str, secret: str) -> str:
    try:
        claims = jwt.decode(token, secret, algorithms=["HS256"], options={"require": ["sub", "exp"]})
    except jwt.PyJWTError as e:
        raise AuthError("invalid or expired token") from e
    return str(claims["sub"])


class RateLimiter:
    """Per-key sliding window, in memory. With several gateway replicas each keeps its own window,
    so the effective limit is limit x replicas (see decision record); fine for this project."""

    def __init__(self, limit: int, window_s: float = 60.0) -> None:
        self.limit, self.window = limit, window_s
        self.hits: dict[str, deque[float]] = defaultdict(deque)
        self.rejected = 0

    def check(self, key: str, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        q = self.hits[key]
        while q and q[0] <= t - self.window:
            q.popleft()
        if len(q) >= self.limit:
            self.rejected += 1
            raise RateLimited(max(1, int(q[0] + self.window - t) + 1))
        q.append(t)
