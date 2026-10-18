import base64
import binascii
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class SessionClaims:
    user_id: UUID
    org_id: UUID
    role: str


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
    except (KeyError, TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if (
        not isinstance(role, str)
        or role not in {"owner", "staff"}
        or isinstance(expires_at, bool)
        or not isinstance(expires_at, int)
        or expires_at <= int(time.time())
    ):
        return None
    return SessionClaims(user_id=user_id, org_id=org_id, role=role)
