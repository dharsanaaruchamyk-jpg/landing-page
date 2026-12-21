"""Async HTTPX client for fetching sample products and categories from DummyJSON."""

from typing import Any, Optional
import httpx
from fastapi import HTTPException, status

from app.config import get_settings


class DummyJSONClient:
    """Async REST client for DummyJSON Product API (https://dummyjson.com)."""

    def __init__(
        self,
        base_url: str,
        timeout: float = 8.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.transport = transport

    def _build_client(self) -> httpx.AsyncClient:
        """Create a configured AsyncClient with timeout and optional mock transport."""
        kwargs: dict[str, Any] = {
            "base_url": self.base_url,
            "timeout": httpx.Timeout(self.timeout),
        }
        if self.transport is not None:
            kwargs["transport"] = self.transport
        return httpx.AsyncClient(**kwargs)

    async def _get_json(self, path: str, params: Optional[dict[str, Any]] = None) -> Any:
        """Perform an HTTP GET request against DummyJSON with consistent error handling."""
        try:
            async with self._build_client() as client:
                response = await client.get(path, params=params)
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="DummyJSON Product API timed out. Please try again.",
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to reach DummyJSON Product API. Check network connectivity.",
            ) from exc

        if response.status_code == status.HTTP_404_NOT_FOUND:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Requested external product or category was not found on DummyJSON.",
            )

        if response.status_code >= status.HTTP_400_BAD_REQUEST:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"DummyJSON API returned an unexpected error (HTTP {response.status_code}).",
            )

        try:
            return response.json()
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="DummyJSON Product API returned invalid JSON.",
            ) from exc

    async def list_categories(self) -> list[str]:
        """Fetch all category slugs from DummyJSON /products/category-list."""
        data = await self._get_json("/products/category-list")
        if not isinstance(data, list):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Invalid category list format received from DummyJSON.",
            )
        return [str(item) for item in data]

    async def list_products(
        self,
        search: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 20,
        skip: int = 0,
    ) -> dict[str, Any]:
        """Fetch products from DummyJSON /products, /products/search, or /products/category/{cat}."""
        cleaned_search = search.strip() if search else ""
        cleaned_category = category.strip() if category else ""

        if cleaned_category and cleaned_search:
            # DummyJSON has separate /category/{cat} and /search endpoints; fetch category and filter locally.
            data = await self._get_json(
                f"/products/category/{cleaned_category}",
                params={"limit": 100, "skip": 0},
            )
            items = data.get("products", [])
            term = cleaned_search.lower()
            filtered = [
                p
                for p in items
                if term in str(p.get("title", "")).lower()
                or term in str(p.get("description", "")).lower()
            ]
            paged = filtered[skip : skip + limit]
            return {
                "products": paged,
                "total": len(filtered),
                "skip": skip,
                "limit": limit,
            }

        if cleaned_search:
            return await self._get_json(
                "/products/search",
                params={"q": cleaned_search, "limit": limit, "skip": skip},
            )

        if cleaned_category:
            return await self._get_json(
                f"/products/category/{cleaned_category}",
                params={"limit": limit, "skip": skip},
            )

        return await self._get_json(
            "/products",
            params={"limit": limit, "skip": skip},
        )

    async def list_all_products(self) -> list[dict[str, Any]]:
        """Fetch the complete DummyJSON catalog using its unbounded limit query."""
        data = await self._get_json("/products", params={"limit": 0})
        if not isinstance(data, dict) or not isinstance(data.get("products"), list):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Invalid product list format received from DummyJSON.",
            )
        if not all(isinstance(item, dict) for item in data["products"]):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="DummyJSON returned an invalid product record.",
            )
        return data["products"]

    async def get_product(self, external_id: int) -> dict[str, Any]:
        """Fetch a single product by ID from DummyJSON /products/{id}."""
        return await self._get_json(f"/products/{external_id}")


def get_dummyjson_client() -> DummyJSONClient:
    """FastAPI dependency returning a configured DummyJSONClient."""
    settings = get_settings()
    return DummyJSONClient(
        base_url=settings.dummyjson_base_url,
        timeout=settings.dummyjson_timeout,
    )
