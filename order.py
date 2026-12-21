"""Request and response schemas for order creation, viewing, status updates, and cancellation."""

from datetime import datetime
from enum import Enum
from pydantic import BaseModel, ConfigDict, Field, field_validator


class OrderStatus(str, Enum):
    """Lifecycle states for a customer order."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class OrderItemCreate(BaseModel):
    """Single product line item requested by the customer."""

    product_id: int = Field(..., gt=0, description="ID of the product in Catalog Service")
    quantity: int = Field(..., gt=0, le=1000, description="Quantity to purchase (1-1000)")


class OrderCreate(BaseModel):
    """Payload for placing a new customer order."""

    items: list[OrderItemCreate] = Field(
        ...,
        min_length=1,
        description="List of one or more products and quantities",
    )
    shipping_address: str = Field(
        ...,
        min_length=5,
        max_length=500,
        description="Delivery street address",
    )
    notes: str = Field(
        default="",
        max_length=1000,
        description="Optional delivery instructions",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "items": [
                    {"product_id": 1, "quantity": 2}
                ],
                "shipping_address": "221B Baker Street, Apt 4, New York, NY 10001",
                "notes": "Please leave package at the front desk.",
            }
        }
    )

    @field_validator("shipping_address")
    @classmethod
    def validate_shipping_address(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("Shipping address must be at least 5 characters long.")
        return cleaned


class OrderStatusUpdate(BaseModel):
    """Payload for updating an order's fulfillment status (Admin only)."""

    status: OrderStatus = Field(..., description="New order status")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "confirmed",
            }
        }
    )


class OrderItemResponse(BaseModel):
    """Serialized order line item."""

    id: int
    product_id: int
    product_name: str
    unit_price: float
    quantity: int
    subtotal: float

    model_config = ConfigDict(from_attributes=True)


class OrderResponse(BaseModel):
    """Serialized order confirmation and details."""

    id: int
    user_id: int
    username: str
    user_email: str
    status: OrderStatus
    total_amount: float
    shipping_address: str
    notes: str
    items: list[OrderItemResponse]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": 1,
                "user_id": 2,
                "username": "alice_buyer",
                "user_email": "alice@shopdemo.com",
                "status": "pending",
                "total_amount": 179.98,
                "shipping_address": "221B Baker Street, Apt 4, New York, NY 10001",
                "notes": "Please leave package at the front desk.",
                "items": [
                    {
                        "id": 1,
                        "product_id": 1,
                        "product_name": "Wireless Mechanical Keyboard",
                        "unit_price": 89.99,
                        "quantity": 2,
                        "subtotal": 179.98,
                    }
                ],
                "created_at": "2026-12-17T10:40:00Z",
                "updated_at": "2026-12-17T10:40:00Z",
            }
        },
    )


class OrderCancelResponse(BaseModel):
    """Confirmation returned when an order is cancelled."""

    message: str
    order: OrderResponse
