"""외부 API를 부를 수 있는 요청의 사용자별 호출 제한(D26)."""

from collections import OrderedDict, deque
from collections.abc import Callable
from math import ceil
from threading import Lock
from time import monotonic
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request

from vamos.core.auth import CurrentUserId
from vamos.core.errors import APIError, ErrorCode

USER_REQUESTS_PER_MINUTE = 20
_WINDOW_SECONDS = 60


class RateLimiter:
    """이 프로세스에서 최근 60초 동안 허용한 요청을 센다."""

    def __init__(self, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._lock = Lock()
        self._requests: OrderedDict[UUID, deque[float]] = OrderedDict()

    def consume(self, user_id: UUID) -> None:
        with self._lock:
            now = self._clock()
            cutoff = now - _WINDOW_SECONDS
            # 마지막 요청이 오래된 사용자부터 버려 유휴 사용자의 기록을 정리한다.
            while self._requests:
                oldest = next(iter(self._requests.values()))
                if oldest[-1] > cutoff:
                    break
                self._requests.popitem(last=False)
            requests = self._requests.setdefault(user_id, deque())
            while requests and requests[0] <= cutoff:
                requests.popleft()
            if len(requests) >= USER_REQUESTS_PER_MINUTE:
                raise APIError(
                    ErrorCode.RATE_LIMITED,
                    headers={"Retry-After": str(max(1, ceil(requests[0] - cutoff)))},
                )
            requests.append(now)
            self._requests.move_to_end(user_id)


def get_rate_limited_user_id(request: Request, user_id: CurrentUserId) -> UUID:
    """인증한 사용자에게 외부 호출 요청 한 건을 부과한다. X-02에서도 함께 쓴다."""
    limiter: RateLimiter = request.app.state.rate_limiter
    limiter.consume(user_id)
    return user_id


RateLimitedUserId = Annotated[UUID, Depends(get_rate_limited_user_id)]
