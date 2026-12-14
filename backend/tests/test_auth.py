"""Clerk JWT verification: signature, issuer, expiry and required claims."""

import logging
import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from app.core import auth
from app.core.config import Settings

ISSUER = "https://test-instance.clerk.accounts.dev"


def _rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


SIGNING_KEY = _rsa_key()
OTHER_KEY = _rsa_key()


def _token(key=SIGNING_KEY, algorithm: str = "RS256", **overrides) -> str:
    now = int(time.time())
    claims = {"sub": "user_123", "iss": ISSUER, "iat": now, "exp": now + 300}
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": "test-kid"})


@pytest.fixture
def clerk(monkeypatch):
    """JWKS client that always hands back SIGNING_KEY's public key."""
    jwks = SimpleNamespace(
        get_signing_key_from_jwt=lambda _token: SimpleNamespace(key=SIGNING_KEY.public_key())
    )
    settings = SimpleNamespace(clerk_jwt_issuer=ISSUER, clerk_secret_key="sk_test")
    monkeypatch.setattr(auth, "_jwks_client", lambda: jwks)
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    return settings


def _assert_rejected(token: str) -> None:
    with pytest.raises(HTTPException) as exc:
        auth.verify_clerk_token(token)
    assert exc.value.status_code == 401


def test_valid_token_returns_user_id(clerk) -> None:
    assert auth.verify_clerk_token(_token()) == "user_123"


def test_wrong_issuer_is_rejected(clerk) -> None:
    """Regression: a failed issuer check used to be retried with verify_iss off."""
    _assert_rejected(_token(iss="https://evil-instance.clerk.accounts.dev"))


def test_missing_issuer_is_rejected_when_one_is_configured(clerk) -> None:
    _assert_rejected(_token(iss=None))


def test_expired_token_is_rejected(clerk) -> None:
    past = int(time.time()) - 3600
    _assert_rejected(_token(iat=past - 300, exp=past))


def test_token_without_exp_is_rejected(clerk) -> None:
    _assert_rejected(_token(exp=None))


def test_token_without_sub_is_rejected(clerk) -> None:
    _assert_rejected(_token(sub=None))


def test_token_signed_with_another_key_is_rejected(clerk) -> None:
    _assert_rejected(_token(key=OTHER_KEY))


def test_non_rs256_token_is_rejected(clerk) -> None:
    _assert_rejected(_token(key="shared-secret-that-is-long-enough-for-hs256", algorithm="HS256"))


def test_any_issuer_accepted_only_when_none_is_configured(clerk) -> None:
    clerk.clerk_jwt_issuer = None
    assert auth.verify_clerk_token(_token(iss="https://other.example")) == "user_123"


def test_startup_warning_when_issuer_unset(clerk, caplog) -> None:
    clerk.clerk_jwt_issuer = None
    with caplog.at_level(logging.WARNING, logger=auth.logger.name):
        auth.warn_if_issuer_unchecked()
    assert "issuer checking is OFF" in caplog.text


def test_no_startup_warning_when_issuer_set(clerk, caplog) -> None:
    with caplog.at_level(logging.WARNING, logger=auth.logger.name):
        auth.warn_if_issuer_unchecked()
    assert caplog.text == ""


def test_issuer_override_from_env(monkeypatch) -> None:
    monkeypatch.setenv("CLERK_JWT_ISSUER", "https://override.clerk.accounts.dev/")
    settings = Settings(_env_file=None)
    assert settings.clerk_jwt_issuer == "https://override.clerk.accounts.dev"


def test_issuer_derived_from_publishable_key(monkeypatch) -> None:
    # pk_test_ + base64("test-instance.clerk.accounts.dev$")
    publishable_key = "pk_test_" + "dGVzdC1pbnN0YW5jZS5jbGVyay5hY2NvdW50cy5kZXYk"
    monkeypatch.delenv("CLERK_JWT_ISSUER", raising=False)
    monkeypatch.setenv("CLERK_PUBLISHABLE_KEY", publishable_key)
    settings = Settings(_env_file=None)
    assert settings.clerk_jwt_issuer == ISSUER
