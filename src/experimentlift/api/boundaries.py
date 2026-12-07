"""Process-local direct API boundaries; shared ingress controls remain required."""

import asyncio
import math
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import BoundedSemaphore, Lock

from starlette.responses import JSONResponse

from experimentlift.api.auth import AuthenticationError


@dataclass(frozen=True)
class ApiLimits:
    max_body_bytes: int = 8192
    body_timeout: float = 10
    auth_workers: int = 8
    auth_timeout: float = 3
    auth_queue_timeout: float = .05
    requests_per_window: int = 3000
    rate_window: float = 60
    max_rate_subjects: int = 10000

    def __post_init__(self):
        values = (self.max_body_bytes, self.auth_workers, self.requests_per_window, self.max_rate_subjects)
        if any(type(value) is not int or value < 1 for value in values):
            raise ValueError("Capacity limits must be positive integers")
        if any(not math.isfinite(value) or value <= 0 for value in (
            self.body_timeout, self.auth_timeout, self.auth_queue_timeout, self.rate_window,
        )):
            raise ValueError("Timeouts and windows must be positive and finite")


class IdentityUnavailable(Exception):
    """Verification admission or execution exhausted its finite budget."""


class RequestTooLarge(Exception):
    """The received body exceeds the finite byte allowance."""


async def read_payload(receive, limits):
    chunks = []
    size = 0
    async with asyncio.timeout(limits.body_timeout):
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return None
            body = message.get("body", b"")
            size += len(body)
            if size > limits.max_body_bytes:
                raise RequestTooLarge
            if body:
                chunks.append(body)
            if not message.get("more_body", False):
                return b"".join(chunks)
            # Empty ASGI chunks must neither grow memory nor starve deadline
            # cancellation when the receive coroutine is immediately ready.
            await asyncio.sleep(0)


class AuthExecutor:
    def __init__(self, verifier, limits):
        self.verifier = verifier
        self.limits = limits
        self.async_subject = getattr(verifier, "subject_async", None)
        self.pool = None if self.async_subject else ThreadPoolExecutor(max_workers=limits.auth_workers, thread_name_prefix="oidc")
        self.slots = BoundedSemaphore(limits.auth_workers)
        self.closed = False

    async def subject(self, token):
        if self.closed:
            raise IdentityUnavailable
        if self.async_subject:
            return await self._subject_async(token)
        deadline = time.monotonic() + self.limits.auth_queue_timeout
        while not self.slots.acquire(blocking=False):
            if time.monotonic() >= deadline:
                raise IdentityUnavailable
            await asyncio.sleep(min(.005, max(0, deadline - time.monotonic())))
        try:
            work = self.pool.submit(self.verifier.subject, token)
        except RuntimeError as exc:
            self.slots.release()
            raise IdentityUnavailable from exc
        # Releasing on actual completion, rather than awaiter cancellation,
        # prevents timed-out clients from growing the executor's work queue.
        work.add_done_callback(lambda _future: self.slots.release())
        pending = asyncio.wrap_future(work)
        pending.add_done_callback(lambda future: None if future.cancelled() else future.exception())
        try:
            return await asyncio.wait_for(asyncio.shield(pending), self.limits.auth_timeout)
        except TimeoutError as exc:
            raise IdentityUnavailable from exc

    def close(self):
        self.closed = True
        if self.pool is not None:
            self.pool.shutdown(wait=False, cancel_futures=True)

    async def _subject_async(self, token):
        try:
            async with asyncio.timeout(self.limits.auth_timeout):
                deadline = time.monotonic() + self.limits.auth_queue_timeout
                while not self.slots.acquire(blocking=False):
                    if time.monotonic() >= deadline or self.closed:
                        raise IdentityUnavailable
                    await asyncio.sleep(.005)
                try:
                    if self.closed:
                        raise IdentityUnavailable
                    return await self.async_subject(token)
                finally:
                    self.slots.release()
        except TimeoutError as exc:
            raise IdentityUnavailable from exc

    async def aclose(self):
        self.close()
        close = getattr(self.verifier, "aclose", None)
        if close:
            await close()


class SubjectRates:
    def __init__(self, limits):
        self.limits = limits
        self.entries = {}
        self.lock = Lock()

    def admit(self, subject):
        now = time.monotonic()
        with self.lock:
            start, count = self.entries.get(subject, (now, 0))
            if now - start >= self.limits.rate_window:
                start, count = now, 0
            if subject not in self.entries and len(self.entries) >= self.limits.max_rate_subjects:
                self.entries = {key: value for key, value in self.entries.items()
                                if now - value[0] < self.limits.rate_window}
                if len(self.entries) >= self.limits.max_rate_subjects:
                    raise IdentityUnavailable
            if count >= self.limits.requests_per_window:
                return max(1, math.ceil(self.limits.rate_window - (now - start)))
            self.entries[subject] = (start, count + 1)
            return None


async def reject(scope, receive, send, status, code, message, retry=None):
    headers = {"retry-after": str(retry)} if retry is not None else None
    await JSONResponse({"success": False, "data": None,
                        "error": {"code": code, "message": message}},
                       status_code=status, headers=headers)(scope, receive, send)


class ApiBoundaryMiddleware:
    def __init__(self, app, verifier, limits):
        self.app = app
        self.limits = limits
        self.auth = AuthExecutor(verifier, limits)
        self.rates = SubjectRates(limits)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            try:
                await self.app(scope, receive, send)
            finally:
                await self.auth.aclose()
            return
        if scope["type"] != "http" or not scope["path"].startswith("/v1/"):
            await self.app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        scheme, separator, token = headers.get(b"authorization", b"").partition(b" ")
        if scheme.lower() != b"bearer" or not separator or not token or token.strip() != token or len(token) > 8192:
            await reject(scope, receive, send, 401, "unauthorized", "A valid bearer token is required")
            return
        try:
            subject = await self.auth.subject(token.decode("latin-1"))
            retry = self.rates.admit(subject)
        except AuthenticationError:
            await reject(scope, receive, send, 401, "unauthorized", "A valid bearer token is required")
            return
        except IdentityUnavailable:
            await reject(scope, receive, send, 503, "unavailable", "Identity admission is temporarily unavailable", 1)
            return
        if retry is not None:
            await reject(scope, receive, send, 429, "rate_limited", "Request rate exceeded", retry)
            return
        scope.setdefault("state", {})["subject"] = subject
        length = headers.get(b"content-length")
        if length is not None and (not length.isdigit() or len(length) > 12 or int(length) > self.limits.max_body_bytes):
            await reject(scope, receive, send, 413, "request_too_large", "Request body exceeds the supported limit")
            return
        try:
            payload = await read_payload(receive, self.limits)
        except RequestTooLarge:
            await reject(scope, receive, send, 413, "request_too_large", "Request body exceeds the supported limit")
            return
        except TimeoutError:
            await reject(scope, receive, send, 408, "request_timeout", "Request body did not complete in time")
            return
        if payload is None:
            return
        delivered = False

        async def buffered_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": payload, "more_body": False}
            return await receive()

        await self.app(scope, buffered_receive, send)
