"""Automated tests for DummyJSON Product API integration, INR conversion, and import deduplication."""

from __future__ import annotations

from pathlib import Path
import sys
import httpx
import jwt
from fastapi.testclient import TestClient

from tests.conftest import TEST_JWT_SECRET


PROJECT_ROOT = Path(__file__).resolve().parent.parent
CATALOG_DIR = str(PROJECT_ROOT / "catalog-service")

SAMPLE_CATEGORIES = ["beauty", "fragrances", "smartphones", "laptops"]

SAMPLE_PRODUCTS = [
    {
        "id": 101,
        "title": "Sample Essence Mascara",
        "description": "Sample mascara item from DummyJSON API.",
        "category": "beauty",
        "price": 10.00,
        "rating": 4.94,
        "discountPercentage": 12.5,
        "stock": 25,
        "brand": "Essence",
        "thumbnail": "https://cdn.dummyjson.com/products/images/beauty/101/thumbnail.png",
        "images": [
            "https://cdn.dummyjson.com/products/images/beauty/101/1.png",
            "https://cdn.dummyjson.com/products/images/beauty/101/2.png",
        ],
    },
    {
        "id": 102,
        "title": "Sample Pro Smartphone",
        "description": "Sample smartphone item from DummyJSON API.",
        "category": "smartphones",
        "price": 500.00,
        "rating": 4.55,
        "stock": 12,
        "brand": "TechDemo",
        "thumbnail": "https://cdn.dummyjson.com/products/images/smartphones/102/thumbnail.png",
        "images": ["https://cdn.dummyjson.com/products/images/smartphones/102/1.png"],
    },
]


def _make_jwt(role: str, user_id: int = 1) -> str:
    return jwt.encode(
        {
            "sub": str(user_id),
            "username": f"test_{role}",
            "email": f"{role}@shopdemo.com",
            "role": role,
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )


def _mock_dummyjson_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/products/category-list":
        return httpx.Response(200, json=SAMPLE_CATEGORIES)

    if path == "/products":
        return httpx.Response(
            200,
            json={"products": SAMPLE_PRODUCTS, "total": len(SAMPLE_PRODUCTS), "skip": 0, "limit": 20},
        )

    if path == "/products/search":
        q = (request.url.params.get("q") or "").lower()
        matched = [
            p
            for p in SAMPLE_PRODUCTS
            if q in p["title"].lower() or q in p["description"].lower()
        ]
        return httpx.Response(
            200,
            json={"products": matched, "total": len(matched), "skip": 0, "limit": 20},
        )

    if path.startswith("/products/category/"):
        slug = path.split("/products/category/")[-1].lower()
        matched = [p for p in SAMPLE_PRODUCTS if p["category"].lower() == slug]
        return httpx.Response(
            200,
            json={"products": matched, "total": len(matched), "skip": 0, "limit": 20},
        )

    if path.startswith("/products/"):
        raw_id = path.split("/products/")[-1]
        if raw_id.isdigit():
            ext_id = int(raw_id)
            for p in SAMPLE_PRODUCTS:
                if p["id"] == ext_id:
                    return httpx.Response(200, json=p)
        return httpx.Response(404, json={"message": "Product not found"})

    return httpx.Response(404, json={"message": "Not found"})


def _load_catalog_app(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DISABLE_SQLALCHEMY_CEXT", "1")
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_JWT_SECRET)
    monkeypatch.setenv("INTERNAL_SERVICE_SECRET", "test-internal-secret")
    monkeypatch.setenv("USD_TO_INR_RATE", "84.00")
    monkeypatch.setenv("DUMMYJSON_AUTO_IMPORT", "false")
    monkeypatch.setenv("CATALOG_DATABASE_URL", f"sqlite:///{(tmp_path / 'cat_dj.db').as_posix()}")

    if CATALOG_DIR not in sys.path:
        sys.path.insert(0, CATALOG_DIR)

    # Clear previously cached modules from other services if any
    for mod_name in list(sys.modules):
        if mod_name == "app" or mod_name.startswith(("app.", "database", "models", "routes", "schemas", "services")):
            del sys.modules[mod_name]

    from database.db import reset_engine, init_db
    from app.main import app
    from services.dummyjson_client import DummyJSONClient, get_dummyjson_client

    reset_engine()
    init_db()

    transport = httpx.MockTransport(_mock_dummyjson_handler)
    app.dependency_overrides[get_dummyjson_client] = lambda: DummyJSONClient(
        base_url="https://dummyjson.com",
        timeout=5.0,
        transport=transport,
    )
    return app, reset_engine


def test_dummyjson_browse_filter_import_and_deduplication(tmp_path: Path, monkeypatch) -> None:
    """Verify category listing, search/filter, INR conversion, Admin import, and duplicate guard."""
    app, reset_engine = _load_catalog_app(tmp_path, monkeypatch)
    admin_headers = {"Authorization": f"Bearer {_make_jwt('admin', 1)}"}
    customer_headers = {"Authorization": f"Bearer {_make_jwt('customer', 2)}"}

    try:
        with TestClient(app) as client:
            # 1. Currency config
            cfg_resp = client.get("/products/external/config")
            assert cfg_resp.status_code == 200
            cfg = cfg_resp.json()
            assert cfg["display_currency"] == "INR"
            assert cfg["usd_to_inr_rate"] == 84.00
            assert "sample" in cfg["sample_data_notice"].lower()

            # 2. Categories from /products/category-list
            cat_resp = client.get("/products/external/categories")
            assert cat_resp.status_code == 200
            assert cat_resp.json() == SAMPLE_CATEGORIES

            # 3. Customer cannot browse or import admin external endpoints
            assert client.get("/products/external").status_code == 401
            assert client.get("/products/external", headers=customer_headers).status_code == 403
            assert (
                client.post(
                    "/products/external/import",
                    json={"external_ids": [101]},
                    headers=customer_headers,
                ).status_code
                == 403
            )

            # 4. Admin browses external products with search & category filter
            all_ext = client.get("/products/external", headers=admin_headers)
            assert all_ext.status_code == 200
            body = all_ext.json()
            assert body["total"] == 2
            assert body["products"][0]["price_usd"] == 10.00
            assert body["products"][0]["price_inr"] == 840.00
            assert body["products"][0]["rating"] == 4.94
            assert body["products"][0]["discount_percentage"] == 12.5
            assert len(body["products"][0]["images"]) == 3
            assert body["products"][0]["already_imported"] is False

            search_ext = client.get(
                "/products/external",
                params={"search": "Smartphone"},
                headers=admin_headers,
            )
            assert search_ext.status_code == 200
            assert len(search_ext.json()["products"]) == 1
            assert search_ext.json()["products"][0]["external_id"] == 102

            cat_ext = client.get(
                "/products/external",
                params={"category": "beauty"},
                headers=admin_headers,
            )
            assert cat_ext.status_code == 200
            assert len(cat_ext.json()["products"]) == 1
            assert cat_ext.json()["products"][0]["external_id"] == 101

            # 5. Admin imports selected products into SQLite
            import_resp = client.post(
                "/products/external/import",
                json={"external_ids": [101, 102]},
                headers=admin_headers,
            )
            assert import_resp.status_code == 201
            imp_data = import_resp.json()
            assert imp_data["imported_count"] == 2
            assert imp_data["skipped_count"] == 0

            # Verify stored in GET /products with INR, image, rating, and sample flags
            local_products = client.get("/products").json()
            assert len(local_products) == 2
            first = local_products[0]
            assert first["external_id"] == 101
            assert first["source"] == "dummyjson"
            assert first["is_sample_data"] is True
            assert first["price"] == 10.00
            assert first["price_inr"] == 840.00
            assert first["rating"] == 4.94
            assert first["discount_percentage"] == 12.5
            assert len(first["images"]) == 3
            assert first["image_url"].startswith("https://cdn.dummyjson.com/")

            # 6. Duplicate import is prevented cleanly
            dup_resp = client.post(
                "/products/external/import",
                json={"external_ids": [101, 102]},
                headers=admin_headers,
            )
            assert dup_resp.status_code == 201
            dup_data = dup_resp.json()
            assert dup_data["imported_count"] == 0
            assert dup_data["skipped_count"] == 2
            assert dup_data["skipped_external_ids"] == [101, 102]
            assert len(client.get("/products").json()) == 2

            # 7. External list now marks both as already_imported
            after_ext = client.get("/products/external", headers=admin_headers).json()
            assert all(item["already_imported"] is True for item in after_ext["products"])
    finally:
        app.dependency_overrides.clear()
        reset_engine()


def test_startup_imports_all_products_once_and_keeps_catalog_on_api_failure(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Startup imports all products, deduplicates by external ID, and retains stored items on API failure."""
    app, reset_engine = _load_catalog_app(tmp_path, monkeypatch)
    monkeypatch.setenv("DUMMYJSON_AUTO_IMPORT", "true")
    from app import main
    from database.db import get_session
    from models.product import Product
    from services.dummyjson_client import DummyJSONClient

    with get_session() as db:
        db.add(
            Product(
                name="Existing Studio Headphones",
                description="Existing manually managed product.",
                price=49.99,
                stock=4,
                category="Audio",
                image_url="",
                source="manual",
                is_sample_data=False,
            )
        )
        db.commit()

    startup_limits: list[str | None] = []

    def startup_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/products":
            startup_limits.append(request.url.params.get("limit"))
        return _mock_dummyjson_handler(request)

    success_client = DummyJSONClient(
        base_url="https://dummyjson.com",
        transport=httpx.MockTransport(startup_handler),
    )
    monkeypatch.setattr(main, "get_dummyjson_client", lambda: success_client)

    try:
        with TestClient(app) as client:
            products = client.get("/products").json()
            assert len(products) == len(SAMPLE_PRODUCTS) + 1
            assert any(item["name"] == "Existing Studio Headphones" for item in products)
            imported = next(product for product in products if product["external_id"] == 101)
            assert imported["source"] == "dummyjson"
            assert imported["is_sample_data"] is True
            assert imported["discount_percentage"] == 12.5
            assert len(imported["images"]) == 3

        with TestClient(app) as client:
            assert len(client.get("/products").json()) == len(SAMPLE_PRODUCTS) + 1
        assert startup_limits == ["0", "0"]

        def fail_connect(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused", request=request)

        failed_client = DummyJSONClient(
            base_url="https://dummyjson.com",
            transport=httpx.MockTransport(fail_connect),
        )
        monkeypatch.setattr(main, "get_dummyjson_client", lambda: failed_client)
        with TestClient(app) as client:
            products_after_failure = client.get("/products").json()
            assert len(products_after_failure) == len(SAMPLE_PRODUCTS) + 1
            assert any(
                item["name"] == "Existing Studio Headphones"
                for item in products_after_failure
            )
    finally:
        app.dependency_overrides.clear()
        reset_engine()


def test_dummyjson_error_handling_unavailable_and_timeout(tmp_path: Path, monkeypatch) -> None:
    """Verify Catalog Service returns 503/504 gracefully when DummyJSON fails."""
    app, reset_engine = _load_catalog_app(tmp_path, monkeypatch)
    admin_headers = {"Authorization": f"Bearer {_make_jwt('admin', 1)}"}
    from services.dummyjson_client import DummyJSONClient, get_dummyjson_client

    try:
        def fail_connect(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused", request=request)

        app.dependency_overrides[get_dummyjson_client] = lambda: DummyJSONClient(
            base_url="https://dummyjson.com",
            transport=httpx.MockTransport(fail_connect),
        )
        with TestClient(app) as client:
            resp = client.get("/products/external/categories")
            assert resp.status_code == 503

        def fail_timeout(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("Timed out", request=request)

        app.dependency_overrides[get_dummyjson_client] = lambda: DummyJSONClient(
            base_url="https://dummyjson.com",
            transport=httpx.MockTransport(fail_timeout),
        )
        with TestClient(app) as client:
            resp = client.get("/products/external", headers=admin_headers)
            assert resp.status_code == 504
    finally:
        app.dependency_overrides.clear()
        reset_engine()


def test_frontend_dummyjson_ui_and_inr_helpers_present() -> None:
    """Verify frontend exposes DummyJSON import UI, INR conversion, ratings, and sample notice."""
    admin_html = (PROJECT_ROOT / "frontend" / "admin.html").read_text(encoding="utf-8")
    assert "admin-open-import-products" in admin_html
    assert "adminImportModal" in admin_html
    assert "DummyJSON provides sample product data" in admin_html

    api_js = (PROJECT_ROOT / "frontend" / "js" / "api.js").read_text(encoding="utf-8")
    assert "/products/external/config" in api_js
    assert "formatInr" in api_js
    assert "JWT_SECRET" not in api_js
    assert "INTERNAL_SERVICE_SECRET" not in api_js

    products_js = (PROJECT_ROOT / "frontend" / "js" / "products.js").read_text(encoding="utf-8")
    assert "/products/external/categories" in products_js
    assert "/products/external/import" in products_js
    assert "Sample API Product" in products_js
