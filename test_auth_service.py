"""Automated tests for Auth Service: registration, login, JWT verification, and errors."""

from datetime import datetime, timedelta, timezone
import httpx
import jwt

from tests.conftest import TEST_JWT_SECRET


def test_user_registration_success(service_urls: dict[str, str]) -> None:
    """Registering a new customer returns 201 and omits password hash."""
    auth_url = service_urls["auth"]
    payload = {
        "username": "charlie_dev",
        "email": "charlie@shopdemo.com",
        "full_name": "Charlie Developer",
        "password": "SecurePass987!",
        "role": "customer",
    }
    response = httpx.post(f"{auth_url}/auth/register", json=payload, timeout=5.0)
    assert response.status_code == 201
    data = response.json()
    assert data["username"] == "charlie_dev"
    assert data["email"] == "charlie@shopdemo.com"
    assert data["role"] == "customer"
    assert "hashed_password" not in data
    assert "password" not in data


def test_duplicate_registration_rejected(service_urls: dict[str, str]) -> None:
    """Registering with an already-used email or username returns 409 Conflict."""
    auth_url = service_urls["auth"]
    payload = {
        "username": "dup_user",
        "email": "dup@shopdemo.com",
        "full_name": "Duplicate User",
        "password": "Password123!",
    }
    first = httpx.post(f"{auth_url}/auth/register", json=payload, timeout=5.0)
    assert first.status_code == 201

    second = httpx.post(f"{auth_url}/auth/register", json=payload, timeout=5.0)
    assert second.status_code == 409


def test_user_login_and_jwt_profile(service_urls: dict[str, str]) -> None:
    """Logging in returns a valid JWT token usable on GET /auth/me."""
    auth_url = service_urls["auth"]
    register_payload = {
        "username": "dana_user",
        "email": "dana@shopdemo.com",
        "full_name": "Dana Buyer",
        "password": "DanaPassword123!",
    }
    reg_resp = httpx.post(f"{auth_url}/auth/register", json=register_payload, timeout=5.0)
    assert reg_resp.status_code == 201

    login_resp = httpx.post(
        f"{auth_url}/auth/login",
        json={"email": "dana@shopdemo.com", "password": "DanaPassword123!"},
        timeout=5.0,
    )
    assert login_resp.status_code == 200
    token_data = login_resp.json()
    assert token_data["token_type"] == "bearer"
    assert token_data["expires_in"] > 0
    access_token = token_data["access_token"]

    me_resp = httpx.get(
        f"{auth_url}/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=5.0,
    )
    assert me_resp.status_code == 200
    me_data = me_resp.json()
    assert me_data["email"] == "dana@shopdemo.com"
    assert me_data["username"] == "dana_user"


def test_login_invalid_credentials(service_urls: dict[str, str]) -> None:
    """Wrong password or unknown user returns 401 Unauthorized."""
    auth_url = service_urls["auth"]
    resp = httpx.post(
        f"{auth_url}/auth/login",
        json={"email": "alice@shopdemo.com", "password": "WrongPassword!"},
        timeout=5.0,
    )
    assert resp.status_code == 401


def test_auth_me_unauthorized_and_expired_token(service_urls: dict[str, str]) -> None:
    """Missing, tampered, or expired JWT tokens are rejected with 401."""
    auth_url = service_urls["auth"]

    missing_resp = httpx.get(f"{auth_url}/auth/me", timeout=5.0)
    assert missing_resp.status_code == 401

    tampered_resp = httpx.get(
        f"{auth_url}/auth/me",
        headers={"Authorization": "Bearer invalid.jwt.token"},
        timeout=5.0,
    )
    assert tampered_resp.status_code == 401

    expired_payload = {
        "sub": "1",
        "username": "expired_user",
        "email": "expired@shopdemo.com",
        "role": "customer",
        "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
        "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
    }
    expired_token = jwt.encode(expired_payload, TEST_JWT_SECRET, algorithm="HS256")
    expired_resp = httpx.get(
        f"{auth_url}/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
        timeout=5.0,
    )
    assert expired_resp.status_code == 401
