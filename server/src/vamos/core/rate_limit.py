"""외부 API를 부를 수 있는 요청의 사용자별 호출 제한(D26)과 기기 등록의 주소별 제한(D49)."""

from collections import OrderedDict, deque
from collections.abc import Callable, Hashable
from ipaddress import IPv6Address, IPv6Network, ip_address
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
DEVICE_REGISTRATIONS_PER_WINDOW = 10
DEVICE_REGISTRATION_WINDOW_SECONDS = 3600


class RateLimiter:
    """이 프로세스에서 키마다 최근 window_seconds초 동안 허용한 요청을 센다."""

    def __init__(
        self,
        limit: int = USER_REQUESTS_PER_MINUTE,
        window_seconds: int = _WINDOW_SECONDS,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self._limit = limit
        self._window_seconds = window_seconds
        self._clock = clock
        self._lock = Lock()
        self._requests: OrderedDict[Hashable, deque[float]] = OrderedDict()

    def consume(self, key: Hashable) -> None:
        with self._lock:
            now = self._clock()
            cutoff = now - self._window_seconds
            # 마지막 요청이 오래된 사용자부터 버려 유휴 사용자의 기록을 정리한다.
            while self._requests:
                oldest = next(iter(self._requests.values()))
                if oldest[-1] > cutoff:
                    break
                self._requests.popitem(last=False)
            requests = self._requests.setdefault(key, deque())
            while requests and requests[0] <= cutoff:
                requests.popleft()
            if len(requests) >= self._limit:
                raise APIError(
                    ErrorCode.RATE_LIMITED,
                    headers={"Retry-After": str(max(1, ceil(requests[0] - cutoff)))},
                )
            requests.append(now)
            self._requests.move_to_end(key)


def get_rate_limited_user_id(request: Request, user_id: CurrentUserId) -> UUID:
    """인증한 사용자에게 외부 호출 요청 한 건을 부과한다. X-02에서도 함께 쓴다."""
    limiter: RateLimiter = request.app.state.rate_limiter
    limiter.consume(user_id)
    return user_id


RateLimitedUserId = Annotated[UUID, Depends(get_rate_limited_user_id)]


def client_key(host: str) -> str:
    """제한에 쓸 클라이언트 주소. IPv6는 /64 접두사로 묶고, IPv4 매핑 주소는 IPv4로 본다(D49).

    IP 주소가 아니면(테스트 클라이언트 등) 그대로 쓴다.
    """
    try:
        address = ip_address(host)
    except ValueError:
        return host
    if isinstance(address, IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(IPv6Network((address, 64), strict=False))
    return str(address)


def limit_device_registration(request: Request) -> None:
    """인증 없는 기기 등록을 클라이언트 주소마다 제한한다(D49).

    Uvicorn은 신뢰한 프록시(기본 127.0.0.1, ::1)가 보낸 X-Forwarded-For로 클라이언트 주소를 바꾼다.
    """
    limiter: RateLimiter = request.app.state.device_rate_limiter
    limiter.consume(client_key(request.client.host if request.client else ""))
