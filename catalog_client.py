"""HTTPX client for communicating with the Catalog Service REST API."""

from typing import Any, Optional
import httpx
from fastapi import HTTPException, status

from app.config import get_settings


class CatalogClient:
    """Async REST client for validating products and managing stock in Catalog Service."""

    def __init__(
        self,
        base_url: str,
        service_secret: str,
        timeout: float = 5.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.service_secret = service_secret
        self.timeout = timeout
        self.transport = transport

    def _build_client(self) -> httpx.AsyncClient:
        """Create a configured AsyncClient with timeout and optional custom transport."""
        kwargs: dict[str, Any] = {
            "base_url": self.base_url,
            "timeout": httpx.Timeout(self.timeout),
        }
        if self.transport is not None:
            kwargs["transport"] = self.transport
        return httpx.AsyncClient(**kwargs)

    async def _request(
        self,
        method: str,
        path: str,
        timeout_detail: str,
        unavailable_detail: str,
        **kwargs: Any,
    ) -> httpx.Response:
        """Execute an HTTP request against Catalog Service with unified timeout and error handling."""
        try:
            async with self._build_client() as client:
                return await client.request(method, path, **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=unavailable_detail,
            ) from exc
        except httpx.TimeoutException as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=timeout_detail,
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=unavailable_detail,
            ) from exc

    async def get_product(self, product_id: int) -> dict[str, Any]:
        """Fetch product details from Catalog Service and handle errors gracefully."""
        response = await self._request(
            "GET",
            f"/products/{product_id}",
            timeout_detail="Catalog Service timed out while fetching product details.",
            unavailable_detail="Catalog Service is currently unavailable. Please try again later.",
        )

        if response.status_code == status.HTTP_404_NOT_FOUND:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Product with ID {product_id} was not found in the catalog.",
            )

        if response.status_code >= status.HTTP_400_BAD_REQUEST:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Catalog Service returned an unexpected error (HTTP {response.status_code}).",
            )

        return response.json()

    async def deduct_stock(self, product_id: int, quantity: int) -> dict[str, Any]:
        """Request Catalog Service to atomically validate and deduct stock."""
        response = await self._request(
            "POST",
            f"/products/{product_id}/deduct-stock",
            timeout_detail="Catalog Service timed out while reserving product stock.",
            unavailable_detail="Catalog Service is currently unavailable. Please try again later.",
            json={"quantity": quantity},
            headers={"X-Service-Secret": self.service_secret},
        )

        if response.status_code == status.HTTP_404_NOT_FOUND:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Product with ID {product_id} was not found in the catalog.",
            )

        if response.status_code in (status.HTTP_400_BAD_REQUEST, status.HTTP_409_CONFLICT):
            detail = response.json().get("detail", "Insufficient product stock.")
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=detail,
            )

        if response.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Inter-service authentication with Catalog Service failed.",
            )

        if response.status_code >= status.HTTP_400_BAD_REQUEST:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Catalog Service returned an unexpected error (HTTP {response.status_code}).",
            )

        return response.json()

    async def restore_stock(self, product_id: int, quantity: int) -> None:
        """Request Catalog Service to restore stock on order cancellation or rollback."""
        response = await self._request(
            "POST",
            f"/products/{product_id}/restore-stock",
            timeout_detail="Catalog Service timed out while restoring product stock.",
            unavailable_detail="Catalog Service is currently unavailable while restoring stock.",
            json={"quantity": quantity},
            headers={"X-Service-Secret": self.service_secret},
        )

        if response.status_code >= status.HTTP_400_BAD_REQUEST and response.status_code != status.HTTP_404_NOT_FOUND:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Catalog Service failed to restore stock (HTTP {response.status_code}).",
            )


def get_catalog_client() -> CatalogClient:
    """FastAPI dependency providing a configured CatalogClient instance."""
    settings = get_settings()
    return CatalogClient(
        base_url=settings.catalog_service_url,
        service_secret=settings.internal_service_secret,
        timeout=settings.service_request_timeout,
    )
