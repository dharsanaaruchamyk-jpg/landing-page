"""Pytest configuration and live multi-service fixtures for end-to-end testing."""

from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from typing import Generator
import httpx
import pytest


PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEST_JWT_SECRET = "test-jwt-secret-key-for-automated-pytest-suite-2026"
TEST_INTERNAL_SECRET = "test-internal-service-secret-2026"


def _get_free_port() -> int:
    """Bind to port 0 on localhost to reserve an unused ephemeral TCP port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(base_url: str, timeout_seconds: float = 15.0) -> None:
    """Poll a microservice /health endpoint until it responds 200 OK or times out."""
    deadline = time.monotonic() + timeout_seconds
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            response = httpx.get(f"{base_url}/health", timeout=1.0)
            if response.status_code == 200:
                return
        except httpx.RequestError as exc:
            last_error = exc
        time.sleep(0.2)
    raise RuntimeError(f"Service at {base_url} failed health check: {last_error}")


def _start_uvicorn_service(
    service_dir: Path,
    port: int,
    extra_env: dict[str, str],
) -> subprocess.Popen[str]:
    """Launch a FastAPI microservice in a subprocess on localhost."""
    env = os.environ.copy()
    env.update(extra_env)
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=str(service_dir),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return process


def _stop_process(process: subprocess.Popen[str]) -> None:
    """Terminate a background uvicorn process cleanly."""
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


@pytest.fixture(scope="session")
def service_urls(tmp_path_factory: pytest.TempPathFactory) -> Generator[dict[str, str], None, None]:
    """Spin up Auth, Catalog, and Order services with isolated SQLite DBs."""
    db_dir = tmp_path_factory.mktemp("databases")

    auth_port = _get_free_port()
    catalog_port = _get_free_port()
    order_port = _get_free_port()

    auth_url = f"http://127.0.0.1:{auth_port}"
    catalog_url = f"http://127.0.0.1:{catalog_port}"
    order_url = f"http://127.0.0.1:{order_port}"

    common_env = {
        "DISABLE_SQLALCHEMY_CEXT": "1",
        "JWT_SECRET_KEY": TEST_JWT_SECRET,
        "JWT_ALGORITHM": "HS256",
        "ACCESS_TOKEN_EXPIRE_MINUTES": "60",
        "INTERNAL_SERVICE_SECRET": TEST_INTERNAL_SECRET,
        "SERVICE_REQUEST_TIMEOUT": "3.0",
        "DUMMYJSON_AUTO_IMPORT": "false",
    }

    processes: list[subprocess.Popen[str]] = []
    try:
        auth_proc = _start_uvicorn_service(
            PROJECT_ROOT / "auth-service",
            auth_port,
            {
                **common_env,
                "AUTH_DATABASE_URL": f"sqlite:///{(db_dir / 'auth.db').as_posix()}",
            },
        )
        processes.append(auth_proc)
        _wait_for_health(auth_url)

        catalog_proc = _start_uvicorn_service(
            PROJECT_ROOT / "catalog-service",
            catalog_port,
            {
                **common_env,
                "CATALOG_DATABASE_URL": f"sqlite:///{(db_dir / 'catalog.db').as_posix()}",
            },
        )
        processes.append(catalog_proc)
        _wait_for_health(catalog_url)

        order_proc = _start_uvicorn_service(
            PROJECT_ROOT / "order-service",
            order_port,
            {
                **common_env,
                "ORDER_DATABASE_URL": f"sqlite:///{(db_dir / 'orders.db').as_posix()}",
                "CATALOG_SERVICE_URL": catalog_url,
                "AUTH_SERVICE_URL": auth_url,
            },
        )
        processes.append(order_proc)
        _wait_for_health(order_url)

        yield {
            "auth": auth_url,
            "catalog": catalog_url,
            "order": order_url,
        }
    finally:
        for proc in reversed(processes):
            _stop_process(proc)


@pytest.fixture(scope="session")
def unavailable_order_service_url(
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[str, None, None]:
    """Spin up an isolated Order Service pointing to a closed Catalog Service port."""
    db_dir = tmp_path_factory.mktemp("order_unavailable_db")
    closed_catalog_port = _get_free_port()
    order_port = _get_free_port()
    order_url = f"http://127.0.0.1:{order_port}"

    proc = _start_uvicorn_service(
        PROJECT_ROOT / "order-service",
        order_port,
        {
            "DISABLE_SQLALCHEMY_CEXT": "1",
            "JWT_SECRET_KEY": TEST_JWT_SECRET,
            "JWT_ALGORITHM": "HS256",
            "INTERNAL_SERVICE_SECRET": TEST_INTERNAL_SECRET,
            "ORDER_DATABASE_URL": f"sqlite:///{(db_dir / 'orders_down.db').as_posix()}",
            "CATALOG_SERVICE_URL": f"http://127.0.0.1:{closed_catalog_port}",
            "SERVICE_REQUEST_TIMEOUT": "2.0",
        },
    )
    try:
        _wait_for_health(order_url)
        yield order_url
    finally:
        _stop_process(proc)


@pytest.fixture(scope="session")
def admin_token(service_urls: dict[str, str]) -> str:
    """Register and authenticate an admin user, returning their JWT token."""
    auth_url = service_urls["auth"]
    register_payload = {
        "username": "store_admin",
        "email": "admin@shopdemo.com",
        "full_name": "Store Administrator",
        "password": "AdminPassword123!",
        "role": "admin",
    }
    resp = httpx.post(f"{auth_url}/auth/register", json=register_payload, timeout=5.0)
    assert resp.status_code in (201, 409)

    login_resp = httpx.post(
        f"{auth_url}/auth/login",
        json={"email": "admin@shopdemo.com", "password": "AdminPassword123!"},
        timeout=5.0,
    )
    assert login_resp.status_code == 200
    return login_resp.json()["access_token"]


@pytest.fixture(scope="session")
def customer_token(service_urls: dict[str, str]) -> str:
    """Register and authenticate a customer user, returning their JWT token."""
    auth_url = service_urls["auth"]
    register_payload = {
        "username": "alice_customer",
        "email": "alice@shopdemo.com",
        "full_name": "Alice Customer",
        "password": "CustomerPassword123!",
        "role": "customer",
    }
    resp = httpx.post(f"{auth_url}/auth/register", json=register_payload, timeout=5.0)
    assert resp.status_code in (201, 409)

    login_resp = httpx.post(
        f"{auth_url}/auth/login",
        json={"email": "alice@shopdemo.com", "password": "CustomerPassword123!"},
        timeout=5.0,
    )
    assert login_resp.status_code == 200
    return login_resp.json()["access_token"]


@pytest.fixture(scope="session")
def second_customer_token(service_urls: dict[str, str]) -> str:
    """Register and authenticate a second customer to test order ownership isolation."""
    auth_url = service_urls["auth"]
    register_payload = {
        "username": "bob_customer",
        "email": "bob@shopdemo.com",
        "full_name": "Bob Customer",
        "password": "BobPassword123!",
        "role": "customer",
    }
    resp = httpx.post(f"{auth_url}/auth/register", json=register_payload, timeout=5.0)
    assert resp.status_code in (201, 409)

    login_resp = httpx.post(
        f"{auth_url}/auth/login",
        json={"email": "bob@shopdemo.com", "password": "BobPassword123!"},
        timeout=5.0,
    )
    assert login_resp.status_code == 200
    return login_resp.json()["access_token"]
