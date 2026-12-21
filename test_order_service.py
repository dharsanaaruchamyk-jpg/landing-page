"""Automated end-to-end tests for Order Service and Catalog inter-service communication."""

import httpx


def _create_sample_product(
    catalog_url: str,
    admin_token: str,
    name: str,
    price: float,
    stock: int,
) -> dict:
    """Helper to seed a product in Catalog Service as Admin."""
    resp = httpx.post(
        f"{catalog_url}/products",
        json={
            "name": name,
            "description": f"{name} description",
            "price": price,
            "stock": stock,
            "category": "Electronics",
        },
        headers={"Authorization": f"Bearer {admin_token}"},
        timeout=5.0,
    )
    assert resp.status_code == 201
    return resp.json()


def test_order_creation_and_stock_deduction(
    service_urls: dict[str, str],
    admin_token: str,
    customer_token: str,
) -> None:
    """Creating an order validates catalog items, deducts stock, and computes total price."""
    catalog_url = service_urls["catalog"]
    order_url = service_urls["order"]

    laptop = _create_sample_product(catalog_url, admin_token, "Gaming Laptop", 1200.00, 10)
    mouse = _create_sample_product(catalog_url, admin_token, "Ergonomic Mouse", 45.50, 20)

    order_payload = {
        "items": [
            {"product_id": laptop["id"], "quantity": 2},
            {"product_id": mouse["id"], "quantity": 3},
        ],
        "shipping_address": "100 University Ave, Boston, MA 02115",
        "notes": "Deliver to Engineering Building",
    }
    order_resp = httpx.post(
        f"{order_url}/orders",
        json=order_payload,
        headers={"Authorization": f"Bearer {customer_token}"},
        timeout=5.0,
    )
    assert order_resp.status_code == 201
    order = order_resp.json()

    expected_total = round((1200.00 * 2) + (45.50 * 3), 2)
    assert order["total_amount"] == expected_total
    assert order["status"] == "pending"
    assert len(order["items"]) == 2

    # Verify Catalog Service stock was decremented via service-to-service communication
    laptop_after = httpx.get(f"{catalog_url}/products/{laptop['id']}", timeout=5.0).json()
    mouse_after = httpx.get(f"{catalog_url}/products/{mouse['id']}", timeout=5.0).json()
    assert laptop_after["stock"] == 8
    assert mouse_after["stock"] == 17


def test_invalid_product_order_returns_404(
    service_urls: dict[str, str],
    customer_token: str,
) -> None:
    """Ordering a nonexistent product ID returns 404 Not Found."""
    order_url = service_urls["order"]
    resp = httpx.post(
        f"{order_url}/orders",
        json={
            "items": [{"product_id": 999999, "quantity": 1}],
            "shipping_address": "100 University Ave, Boston, MA",
        },
        headers={"Authorization": f"Bearer {customer_token}"},
        timeout=5.0,
    )
    assert resp.status_code == 404


def test_insufficient_stock_order_rejected_and_rolled_back(
    service_urls: dict[str, str],
    admin_token: str,
    customer_token: str,
) -> None:
    """Ordering more units than available stock returns 409 and leaves stock untouched."""
    catalog_url = service_urls["catalog"]
    order_url = service_urls["order"]

    monitor = _create_sample_product(catalog_url, admin_token, "4K Monitor", 350.00, 5)
    stand = _create_sample_product(catalog_url, admin_token, "Monitor Stand", 60.00, 2)

    # First item has enough stock, second item exceeds available stock
    resp = httpx.post(
        f"{order_url}/orders",
        json={
            "items": [
                {"product_id": monitor["id"], "quantity": 2},
                {"product_id": stand["id"], "quantity": 5},
            ],
            "shipping_address": "742 Evergreen Terrace, Springfield",
        },
        headers={"Authorization": f"Bearer {customer_token}"},
        timeout=5.0,
    )
    assert resp.status_code == 409

    # Neither product should have stock deducted
    monitor_after = httpx.get(f"{catalog_url}/products/{monitor['id']}", timeout=5.0).json()
    stand_after = httpx.get(f"{catalog_url}/products/{stand['id']}", timeout=5.0).json()
    assert monitor_after["stock"] == 5
    assert stand_after["stock"] == 2


def test_order_cancellation_restores_stock(
    service_urls: dict[str, str],
    admin_token: str,
    customer_token: str,
) -> None:
    """Cancelling an order marks it cancelled and restores product stock in Catalog Service."""
    catalog_url = service_urls["catalog"]
    order_url = service_urls["order"]

    speaker = _create_sample_product(catalog_url, admin_token, "Smart Speaker", 79.00, 6)
    cust_headers = {"Authorization": f"Bearer {customer_token}"}

    order_resp = httpx.post(
        f"{order_url}/orders",
        json={
            "items": [{"product_id": speaker["id"], "quantity": 4}],
            "shipping_address": "500 Oak Road, Austin, TX 78701",
        },
        headers=cust_headers,
        timeout=5.0,
    )
    assert order_resp.status_code == 201
    order_id = order_resp.json()["id"]

    mid_stock = httpx.get(f"{catalog_url}/products/{speaker['id']}", timeout=5.0).json()["stock"]
    assert mid_stock == 2

    cancel_resp = httpx.delete(
        f"{order_url}/orders/{order_id}",
        headers=cust_headers,
        timeout=5.0,
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["order"]["status"] == "cancelled"

    restored_stock = httpx.get(f"{catalog_url}/products/{speaker['id']}", timeout=5.0).json()["stock"]
    assert restored_stock == 6


def test_order_authorization_and_admin_status_update(
    service_urls: dict[str, str],
    admin_token: str,
    customer_token: str,
    second_customer_token: str,
) -> None:
    """Enforce JWT auth, customer ownership isolation, and admin-only status updates."""
    catalog_url = service_urls["catalog"]
    order_url = service_urls["order"]

    webcam = _create_sample_product(catalog_url, admin_token, "HD Webcam", 65.00, 10)

    # Unauthenticated order access -> 401
    assert httpx.get(f"{order_url}/orders", timeout=5.0).status_code == 401
    assert (
        httpx.post(
            f"{order_url}/orders",
            json={
                "items": [{"product_id": webcam["id"], "quantity": 1}],
                "shipping_address": "123 Main Street",
            },
            timeout=5.0,
        ).status_code
        == 401
    )

    # Customer 1 places an order
    create_resp = httpx.post(
        f"{order_url}/orders",
        json={
            "items": [{"product_id": webcam["id"], "quantity": 1}],
            "shipping_address": "123 Main Street, Seattle, WA",
        },
        headers={"Authorization": f"Bearer {customer_token}"},
        timeout=5.0,
    )
    assert create_resp.status_code == 201
    order_id = create_resp.json()["id"]

    # Customer 2 cannot view or cancel Customer 1's order -> 403
    bob_headers = {"Authorization": f"Bearer {second_customer_token}"}
    assert httpx.get(f"{order_url}/orders/{order_id}", headers=bob_headers, timeout=5.0).status_code == 403
    assert httpx.delete(f"{order_url}/orders/{order_id}", headers=bob_headers, timeout=5.0).status_code == 403

    # Customer 1 cannot update order status -> 403
    assert (
        httpx.put(
            f"{order_url}/orders/{order_id}/status",
            json={"status": "shipped"},
            headers={"Authorization": f"Bearer {customer_token}"},
            timeout=5.0,
        ).status_code
        == 403
    )

    # Admin can update order status -> 200
    admin_status_resp = httpx.put(
        f"{order_url}/orders/{order_id}/status",
        json={"status": "confirmed"},
        headers={"Authorization": f"Bearer {admin_token}"},
        timeout=5.0,
    )
    assert admin_status_resp.status_code == 200
    assert admin_status_resp.json()["status"] == "confirmed"


def test_catalog_service_unavailable_returns_503(
    unavailable_order_service_url: str,
    customer_token: str,
) -> None:
    """When Catalog Service is unreachable, Order Service returns HTTP 503."""
    resp = httpx.post(
        f"{unavailable_order_service_url}/orders",
        json={
            "items": [{"product_id": 1, "quantity": 1}],
            "shipping_address": "999 Network Down Lane",
        },
        headers={"Authorization": f"Bearer {customer_token}"},
        timeout=10.0,
    )
    assert resp.status_code == 503
    assert "unavailable" in resp.json()["detail"].lower()
