"""Automated tests for Catalog Service: product CRUD, search, and RBAC."""

import httpx


def test_admin_create_retrieve_update_delete_product(
    service_urls: dict[str, str],
    admin_token: str,
) -> None:
    """Admin can create, retrieve, search, update, and delete catalog products."""
    catalog_url = service_urls["catalog"]
    headers = {"Authorization": f"Bearer {admin_token}"}

    # Create
    create_payload = {
        "name": "Noise Cancelling Headphones",
        "description": "Over-ear wireless Bluetooth headphones with 30h battery.",
        "price": 199.99,
        "stock": 15,
        "category": "Audio",
    }
    create_resp = httpx.post(
        f"{catalog_url}/products",
        json=create_payload,
        headers=headers,
        timeout=5.0,
    )
    assert create_resp.status_code == 201
    product = create_resp.json()
    product_id = product["id"]
    assert product["name"] == "Noise Cancelling Headphones"
    assert product["price"] == 199.99
    assert product["stock"] == 15

    # Retrieve by ID
    get_resp = httpx.get(f"{catalog_url}/products/{product_id}", timeout=5.0)
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == product_id

    # Search by name
    search_resp = httpx.get(
        f"{catalog_url}/products",
        params={"search": "Headphones", "category": "Audio"},
        timeout=5.0,
    )
    assert search_resp.status_code == 200
    assert any(item["id"] == product_id for item in search_resp.json())

    # Update
    update_resp = httpx.put(
        f"{catalog_url}/products/{product_id}",
        json={"price": 179.50, "stock": 20},
        headers=headers,
        timeout=5.0,
    )
    assert update_resp.status_code == 200
    updated = update_resp.json()
    assert updated["price"] == 179.50
    assert updated["stock"] == 20

    # Delete
    delete_resp = httpx.delete(
        f"{catalog_url}/products/{product_id}",
        headers=headers,
        timeout=5.0,
    )
    assert delete_resp.status_code == 200

    # Verify deleted
    missing_resp = httpx.get(f"{catalog_url}/products/{product_id}", timeout=5.0)
    assert missing_resp.status_code == 404


def test_customer_cannot_modify_catalog(
    service_urls: dict[str, str],
    admin_token: str,
    customer_token: str,
) -> None:
    """Non-admin customers and unauthenticated requests cannot mutate catalog products."""
    catalog_url = service_urls["catalog"]

    # Unauthenticated POST -> 401
    unauth_resp = httpx.post(
        f"{catalog_url}/products",
        json={
            "name": "Unauthorized Item",
            "description": "Should fail",
            "price": 10.0,
            "stock": 5,
            "category": "Misc",
        },
        timeout=5.0,
    )
    assert unauth_resp.status_code == 401

    # Customer POST -> 403
    cust_headers = {"Authorization": f"Bearer {customer_token}"}
    cust_create = httpx.post(
        f"{catalog_url}/products",
        json={
            "name": "Customer Item",
            "description": "Should be forbidden",
            "price": 10.0,
            "stock": 5,
            "category": "Misc",
        },
        headers=cust_headers,
        timeout=5.0,
    )
    assert cust_create.status_code == 403

    # Admin creates product, customer tries PUT and DELETE -> 403
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    created = httpx.post(
        f"{catalog_url}/products",
        json={
            "name": "USB-C Dock",
            "description": "Multiport hub",
            "price": 49.99,
            "stock": 10,
            "category": "Accessories",
        },
        headers=admin_headers,
        timeout=5.0,
    )
    assert created.status_code == 201
    pid = created.json()["id"]

    cust_put = httpx.put(
        f"{catalog_url}/products/{pid}",
        json={"price": 1.0},
        headers=cust_headers,
        timeout=5.0,
    )
    assert cust_put.status_code == 403

    cust_delete = httpx.delete(
        f"{catalog_url}/products/{pid}",
        headers=cust_headers,
        timeout=5.0,
    )
    assert cust_delete.status_code == 403
