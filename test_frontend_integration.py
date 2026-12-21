"""Tests verifying frontend static assets, CORS preflight headers, and browser workflows."""

from pathlib import Path
import httpx


PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
FRONTEND_ORIGIN = "http://localhost:3000"


def test_frontend_required_files_exist() -> None:
    """Verify all required HTML, CSS, JS, and Docker files exist in frontend/."""
    expected_files = [
        "index.html",
        "login.html",
        "register.html",
        "products.html",
        "product-details.html",
        "cart.html",
        "checkout.html",
        "orders.html",
        "admin.html",
        "Dockerfile",
        "nginx.conf",
        "css/style.css",
        "js/api.js",
        "js/auth.js",
        "js/products.js",
        "js/cart.js",
        "js/orders.js",
    ]
    for rel_path in expected_files:
        assert (FRONTEND_DIR / rel_path).is_file(), f"Missing frontend file: {rel_path}"

    api_js = (FRONTEND_DIR / "js" / "api.js").read_text(encoding="utf-8")
    assert ":8001" in api_js
    assert ":8002" in api_js
    assert ":8003" in api_js
    assert "renderSkeletonGrid" in api_js
    assert "toggleWishlist" in api_js
    assert "pcWishlistModal" in api_js

    style_css = (FRONTEND_DIR / "css" / "style.css").read_text(encoding="utf-8").lower()
    assert "#6c3ce9" in style_css
    assert "#2878ff" in style_css
    assert "#ff7043" in style_css
    assert "#f8f9fc" in style_css
    assert "heartpop" in style_css
    assert "shimmersweep" in style_css


def test_cors_preflight_on_all_microservices(service_urls: dict[str, str]) -> None:
    """Verify Auth, Catalog, and Order services allow browser CORS requests with JWT headers."""
    checks = [
        (service_urls["auth"], "/auth/login", "POST"),
        (service_urls["catalog"], "/products", "POST"),
        (service_urls["order"], "/orders", "POST"),
    ]
    for base_url, path, method in checks:
        resp = httpx.options(
            f"{base_url}{path}",
            headers={
                "Origin": FRONTEND_ORIGIN,
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": "authorization,content-type",
            },
            timeout=5.0,
        )
        assert resp.status_code in (200, 204)
        allow_origin = resp.headers.get("access-control-allow-origin")
        assert allow_origin in ("*", FRONTEND_ORIGIN)
        allow_headers = resp.headers.get("access-control-allow-headers", "").lower()
        assert "authorization" in allow_headers or "*" in allow_headers


def test_browser_origin_end_to_end_flow(
    service_urls: dict[str, str],
    admin_token: str,
    customer_token: str,
) -> None:
    """Simulate frontend Fetch API calls with Origin header across all 3 microservices."""
    auth_url = service_urls["auth"]
    catalog_url = service_urls["catalog"]
    order_url = service_urls["order"]

    # 1. Verify /auth/me works with Origin header
    me_resp = httpx.get(
        f"{auth_url}/auth/me",
        headers={"Origin": FRONTEND_ORIGIN, "Authorization": f"Bearer {customer_token}"},
        timeout=5.0,
    )
    assert me_resp.status_code == 200
    assert me_resp.headers.get("access-control-allow-origin") in ("*", FRONTEND_ORIGIN)

    # 2. Admin adds product via Catalog Service
    prod_resp = httpx.post(
        f"{catalog_url}/products",
        json={
            "name": "Frontend Test Keyboard",
            "description": "Mechanical keyboard tested from browser origin",
            "price": 75.00,
            "stock": 12,
            "category": "Electronics",
        },
        headers={"Origin": FRONTEND_ORIGIN, "Authorization": f"Bearer {admin_token}"},
        timeout=5.0,
    )
    assert prod_resp.status_code == 201
    product_id = prod_resp.json()["id"]

    # 3. Customer places order via Order Service
    order_resp = httpx.post(
        f"{order_url}/orders",
        json={
            "items": [{"product_id": product_id, "quantity": 2}],
            "shipping_address": "100 Browser Ave, Web City, CA 94000",
            "notes": "Frontend checkout test",
        },
        headers={"Origin": FRONTEND_ORIGIN, "Authorization": f"Bearer {customer_token}"},
        timeout=5.0,
    )
    assert order_resp.status_code == 201
    order_data = order_resp.json()
    assert order_data["total_amount"] == 150.00

    # 4. Admin updates order status via Order Service
    status_resp = httpx.put(
        f"{order_url}/orders/{order_data['id']}/status",
        json={"status": "shipped"},
        headers={"Origin": FRONTEND_ORIGIN, "Authorization": f"Bearer {admin_token}"},
        timeout=5.0,
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "shipped"
