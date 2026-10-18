import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from threading import Lock
from uuid import UUID


@dataclass(frozen=True)
class SessionClaims:
    user_id: UUID
    org_id: UUID
    role: str
    jti: str
    expires_at: int


class LoginRateLimiter:
    def __init__(self, window_seconds: int = 900, email_limit: int = 5, ip_limit: int = 20) -> None:
        self.window_seconds = window_seconds
        self.email_limit = email_limit
        self.ip_limit = ip_limit
        self._email_failures: dict[str, tuple[float, int]] = {}
        self._ip_failures: dict[str, tuple[float, int]] = {}
        self._lock = Lock()

    def retry_after(self, email: str, client_ip: str, now: float | None = None) -> int | None:
        current = time.monotonic() if now is None else now
        with self._lock:
            email_attempts = self._active_attempts(self._email_failures, email, current)
            ip_attempts = self._active_attempts(self._ip_failures, client_ip, current)
            retry_times = []
            if email_attempts >= self.email_limit:
                retry_times.append(self._email_failures[email][0] + self.window_seconds)
            if ip_attempts >= self.ip_limit:
                retry_times.append(self._ip_failures[client_ip][0] + self.window_seconds)
            if retry_times:
                return max(1, int(max(retry_times) - current + 0.999))
        return None

    def record_failure(self, email: str, client_ip: str, now: float | None = None) -> None:
        current = time.monotonic() if now is None else now
        with self._lock:
            self._increment(self._email_failures, email, current)
            self._increment(self._ip_failures, client_ip, current)

    def record_success(self, email: str) -> None:
        with self._lock:
            self._email_failures.pop(email, None)

    def _active_attempts(self, mapping: dict[str, tuple[float, int]], key: str, now: float) -> int:
        entry = mapping.get(key)
        if entry is None:
            return 0
        started, attempts = entry
        if now - started >= self.window_seconds:
            mapping.pop(key, None)
            return 0
        return attempts

    def _increment(self, mapping: dict[str, tuple[float, int]], key: str, now: float) -> None:
        attempts = self._active_attempts(mapping, key, now)
        entry = mapping.get(key)
        started = entry[0] if entry is not None else now
        mapping[key] = (started, attempts + 1)


class SessionRevocations:
    def __init__(self) -> None:
        self._revoked: dict[str, int] = {}
        self._lock = Lock()

    def revoke(self, jti: str, expires_at: int) -> None:
        with self._lock:
            self._purge_expired(int(time.time()))
            self._revoked[jti] = expires_at

    def contains(self, jti: str) -> bool:
        now = int(time.time())
        with self._lock:
            self._purge_expired(now)
            return jti in self._revoked

    def _purge_expired(self, now: int) -> None:
        for jti, expires_at in list(self._revoked.items()):
            if expires_at <= now:
                del self._revoked[jti]


def _encode_segment(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode_segment(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def issue_session(
    user_id: UUID,
    org_id: UUID,
    role: str,
    secret: str,
    lifetime_seconds: int,
) -> str:
    payload = json.dumps(
        {
            "sub": str(user_id),
            "org": str(org_id),
            "role": role,
            "exp": int(time.time()) + lifetime_seconds,
            "jti": secrets.token_urlsafe(24),
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    encoded_payload = _encode_segment(payload)
    signature = hmac.new(secret.encode("utf-8"), encoded_payload.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded_payload}.{_encode_segment(signature)}"


def read_session(token: str | None, secret: str) -> SessionClaims | None:
    if not token:
        return None
    parts = token.split(".")
    if len(parts) != 2:
        return None
    encoded_payload, encoded_signature = parts
    try:
        signature = _decode_segment(encoded_signature)
        payload = _decode_segment(encoded_payload)
    except (binascii.Error, ValueError):
        return None

    expected = hmac.new(secret.encode("utf-8"), encoded_payload.encode("ascii"), hashlib.sha256).digest()
    if not hmac.compare_digest(signature, expected):
        return None

    try:
        claims = json.loads(payload)
        if not isinstance(claims, dict):
            return None
        user_id = UUID(claims["sub"])
        org_id = UUID(claims["org"])
        role = claims["role"]
        expires_at = claims["exp"]
        jti = claims["jti"]
    except (KeyError, TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if (
        not isinstance(role, str)
        or role not in {"owner", "staff"}
        or isinstance(expires_at, bool)
        or not isinstance(expires_at, int)
        or expires_at <= int(time.time())
        or not isinstance(jti, str)
        or not jti
    ):
        return None
    return SessionClaims(user_id=user_id, org_id=org_id, role=role, jti=jti, expires_at=expires_at)
