"""Request and response schemas for product management, stock operations, and DummyJSON import."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.config import get_settings


class ProductCreate(BaseModel):
    """Payload for creating a new catalog product."""

    name: str = Field(..., min_length=2, max_length=150, description="Product title")
    description: str = Field(
        default="",
        max_length=2000,
        description="Detailed product description",
    )
    price: float = Field(..., gt=0, description="Base unit price in USD (must be greater than 0)")
    stock: int = Field(..., ge=0, description="Available inventory quantity")
    category: str = Field(..., min_length=2, max_length=80, description="Product category")
    image_url: str = Field(default="", max_length=500, description="Optional product image URL")
    images: list[str] = Field(default_factory=list, description="Product image URLs")
    rating: Optional[float] = Field(
        default=None, ge=0, le=5, description="Optional product rating (0-5)"
    )
    discount_percentage: Optional[float] = Field(
        default=None, ge=0, le=100, description="Optional discount percentage"
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Wireless Mechanical Keyboard",
                "description": "Compact 75% mechanical keyboard with hot-swappable switches and USB-C.",
                "price": 89.99,
                "stock": 25,
                "category": "Electronics",
                "image_url": "",
                "rating": 4.7,
            }
        }
    )

    @field_validator("name", "category")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Field must contain at least 2 non-whitespace characters.")
        return cleaned

    @field_validator("image_url")
    @classmethod
    def strip_image_url(cls, value: str) -> str:
        return value.strip()

    @field_validator("price")
    @classmethod
    def round_price(cls, value: float) -> float:
        return round(value, 2)


class ProductUpdate(BaseModel):
    """Payload for updating an existing product (all fields optional)."""

    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    description: Optional[str] = Field(default=None, max_length=2000)
    price: Optional[float] = Field(default=None, gt=0)
    stock: Optional[int] = Field(default=None, ge=0)
    category: Optional[str] = Field(default=None, min_length=2, max_length=80)
    image_url: Optional[str] = Field(default=None, max_length=500)
    images: Optional[list[str]] = None
    rating: Optional[float] = Field(default=None, ge=0, le=5)
    discount_percentage: Optional[float] = Field(default=None, ge=0, le=100)

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Wireless Mechanical Keyboard Pro",
                "price": 99.99,
                "stock": 30,
            }
        }
    )

    @field_validator("name", "category")
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Field must contain at least 2 non-whitespace characters.")
        return cleaned

    @field_validator("image_url")
    @classmethod
    def strip_optional_image(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return value.strip()

    @field_validator("price")
    @classmethod
    def round_optional_price(cls, value: Optional[float]) -> Optional[float]:
        if value is None:
            return None
        return round(value, 2)


class StockAdjustmentRequest(BaseModel):
    """Internal payload sent by Order Service to deduct or restore product stock."""

    quantity: int = Field(..., gt=0, description="Positive quantity to deduct or restore")


class ProductResponse(BaseModel):
    """Serialized product representation returned by Catalog Service."""

    id: int
    name: str
    description: str
    price: float
    stock: int
    category: str
    image_url: str = ""
    images: list[str] = Field(default_factory=list)
    rating: Optional[float] = None
    discount_percentage: Optional[float] = None
    external_id: Optional[int] = None
    source: str = "manual"
    is_sample_data: bool = False
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def price_inr(self) -> float:
        """Convert base USD price into INR using the configured exchange rate."""
        rate = get_settings().usd_to_inr_rate
        return round(float(self.price) * rate, 2)

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": 1,
                "name": "Wireless Mechanical Keyboard",
                "description": "Compact 75% mechanical keyboard with hot-swappable switches and USB-C.",
                "price": 89.99,
                "price_inr": 7514.17,
                "stock": 25,
                "category": "Electronics",
                "image_url": "",
                "images": [],
                "rating": 4.7,
                "discount_percentage": None,
                "external_id": None,
                "source": "manual",
                "is_sample_data": False,
                "created_at": "2026-12-17T10:35:00Z",
                "updated_at": "2026-12-17T10:35:00Z",
            }
        },
    )


class MessageResponse(BaseModel):
    """Standard operation confirmation message."""

    message: str


class CatalogCurrencyConfigResponse(BaseModel):
    """Public currency conversion & sample API configuration (contains no secrets)."""

    base_currency: str = "USD"
    display_currency: str = "INR"
    usd_to_inr_rate: float
    sample_api_provider: str = "DummyJSON"
    sample_data_notice: str


class DummyJSONProductPreview(BaseModel):
    """Preview of an external DummyJSON sample product prior to import."""

    external_id: int
    name: str
    description: str
    price_usd: float
    price_inr: float
    stock: int
    category: str
    image_url: str
    images: list[str] = Field(default_factory=list)
    rating: Optional[float] = None
    discount_percentage: Optional[float] = None
    brand: str = ""
    already_imported: bool = False
    source: str = "dummyjson"
    is_sample_data: bool = True


class DummyJSONProductListResponse(BaseModel):
    """Paginated response of DummyJSON sample products."""

    products: list[DummyJSONProductPreview]
    total: int
    skip: int
    limit: int
    usd_to_inr_rate: float
    sample_data_notice: str


class DummyJSONImportRequest(BaseModel):
    """Payload specifying external DummyJSON product IDs to import into SQLite."""

    external_ids: list[int] = Field(
        ...,
        min_length=1,
        max_length=50,
        description="List of DummyJSON product IDs to import",
    )


class DummyJSONImportResponse(BaseModel):
    """Summary of imported and skipped (duplicate) DummyJSON sample products."""

    imported_count: int
    skipped_count: int
    imported_products: list[ProductResponse]
    skipped_external_ids: list[int]
    message: str
