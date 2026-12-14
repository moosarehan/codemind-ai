"""Password hashing and signed access tokens.

Passwords are hashed with PBKDF2-HMAC-SHA256 from the standard library. Access tokens are compact
HMAC-SHA256 signed tokens (JWT-compatible header/payload/signature layout).
"""
import base64
import hashlib
import hmac
import json
import secrets
import time

from .config import require_secret_key, settings


class TokenError(Exception):
    """Raised when an access token is malformed, forged, revoked or expired."""


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, settings.password_hash_iterations)
    return f"pbkdf2_sha256${settings.password_hash_iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations))
    return hmac.compare_digest(candidate.hex(), digest_hex)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def create_access_token(user_id: int, role: str, now: float | None = None) -> str:
    issued = int(now if now is not None else time.time())
    payload = {"sub": str(user_id), "role": role, "iss": settings.token_issuer, "iat": issued,
               "exp": issued + settings.access_token_expire_minutes * 60, "jti": secrets.token_hex(8)}
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(require_secret_key().encode(), f"{header}.{body}".encode(), hashlib.sha256).digest()
    return f"{header}.{body}.{_b64(signature)}"


_revoked_token_ids: set[str] = set()


def revoke_token(jti: str) -> None:
    _revoked_token_ids.add(jti)


def validate_token(token: str, now: float | None = None) -> dict:
    """Verify signature, issuer, revocation and expiry; return the payload.

    Expiry enforcement was added after issue #3 showed that expired tokens were still accepted.
    """
    try:
        header, body, signature = token.split(".")
    except ValueError as exc:
        raise TokenError("malformed token") from exc
    expected = hmac.new(require_secret_key().encode(), f"{header}.{body}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _unb64(signature)):
        raise TokenError("invalid signature")
    payload = json.loads(_unb64(body))
    if payload.get("iss") != settings.token_issuer:
        raise TokenError("unexpected issuer")
    if payload.get("jti") in _revoked_token_ids:
        raise TokenError("token revoked")
    current = now if now is not None else time.time()
    if payload.get("exp", 0) <= current:
        raise TokenError("token expired")
    return payload
