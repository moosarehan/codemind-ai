import pytest

from app.security import TokenError, create_access_token, hash_password, revoke_token, validate_token, verify_password


def test_hash_and_verify_password():
    stored = hash_password("s3cret-password!")
    assert stored.startswith("pbkdf2_sha256$")
    assert verify_password("s3cret-password!", stored)
    assert not verify_password("wrong-password", stored)


def test_validate_token_roundtrip():
    token = create_access_token(7, "editor", now=1_000_000)
    payload = validate_token(token, now=1_000_100)
    assert payload["sub"] == "7"
    assert payload["role"] == "editor"


def test_tampered_token_is_rejected():
    token = create_access_token(1, "viewer")
    header, body, sig = token.split(".")
    with pytest.raises(TokenError):
        validate_token(f"{header}.{body}x.{sig}")


def test_expired_token_is_rejected():
    token = create_access_token(1, "viewer", now=1_000_000)
    with pytest.raises(TokenError, match="expired"):
        validate_token(token, now=1_000_000 + 31 * 60)


def test_revoked_token_is_rejected():
    token = create_access_token(3, "viewer")
    payload = validate_token(token)
    revoke_token(payload["jti"])
    with pytest.raises(TokenError, match="revoked"):
        validate_token(token)
