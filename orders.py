"""Order management routes with Catalog Service inter-service communication."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.security import TokenUser, get_current_user, require_admin
from database.db import get_db
from models.order import Order, OrderItem
from schemas.order import (
    OrderCancelResponse,
    OrderCreate,
    OrderResponse,
    OrderStatus,
    OrderStatusUpdate,
)
from services.catalog_client import CatalogClient, get_catalog_client

router = APIRouter(prefix="/orders", tags=["Orders"])


def _merge_requested_items(payload: OrderCreate) -> dict[int, int]:
    """Combine duplicate product IDs in a single order request into total quantities."""
    merged: dict[int, int] = {}
    for item in payload.items:
        merged[item.product_id] = merged.get(item.product_id, 0) + item.quantity
    return merged


async def _compensate_stock(
    catalog_client: CatalogClient,
    deducted_items: list[tuple[int, int]],
) -> None:
    """Restore previously deducted stock if a later step in order creation fails."""
    for product_id, quantity in deducted_items:
        try:
            await catalog_client.restore_stock(product_id, quantity)
        except HTTPException:
            # Best-effort compensation when Catalog Service is unreachable during rollback
            pass


def _ensure_order_access(order: Order, current_user: TokenUser) -> None:
    """Ensure only the order owner or an admin can inspect or modify an order."""
    if current_user.role != "admin" and order.user_id != current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this order.",
        )


@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new order",
    description=(
        "Creates an order for an authenticated user. Communicates with the Catalog Service "
        "over REST to verify product existence, validate and reserve stock, and compute "
        "server-side pricing and total order amount."
    ),
)
async def create_order(
    payload: OrderCreate,
    db: Session = Depends(get_db),
    current_user: TokenUser = Depends(get_current_user),
    catalog_client: CatalogClient = Depends(get_catalog_client),
) -> Order:
    """Validate products and stock via Catalog Service, reserve inventory, and persist order."""
    requested_quantities = _merge_requested_items(payload)

    # Step 1: Validate existence and stock availability for all items before deducting
    for product_id, quantity in requested_quantities.items():
        product = await catalog_client.get_product(product_id)
        available_stock = int(product["stock"])
        if available_stock < quantity:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Insufficient stock for product '{product['name']}' (ID {product_id}): "
                    f"requested {quantity}, available {available_stock}."
                ),
            )

    # Step 2: Atomically deduct stock from Catalog Service (with compensation on failure)
    deducted_items: list[tuple[int, int]] = []
    order_items: list[OrderItem] = []
    total_amount = 0.0

    try:
        for product_id, quantity in requested_quantities.items():
            updated_product = await catalog_client.deduct_stock(product_id, quantity)
            deducted_items.append((product_id, quantity))

            unit_price = float(updated_product["price"])
            subtotal = round(unit_price * quantity, 2)
            total_amount = round(total_amount + subtotal, 2)

            order_items.append(
                OrderItem(
                    product_id=product_id,
                    product_name=str(updated_product["name"]),
                    unit_price=unit_price,
                    quantity=quantity,
                    subtotal=subtotal,
                )
            )
    except Exception:
        await _compensate_stock(catalog_client, deducted_items)
        raise

    # Step 3: Persist order in Order Service's independent database
    order = Order(
        user_id=current_user.user_id,
        username=current_user.username,
        user_email=current_user.email,
        status=OrderStatus.PENDING.value,
        total_amount=total_amount,
        shipping_address=payload.shipping_address,
        notes=payload.notes.strip(),
        items=order_items,
    )

    try:
        db.add(order)
        db.commit()
        db.refresh(order)
    except Exception as exc:
        db.rollback()
        await _compensate_stock(catalog_client, deducted_items)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save order. Reserved stock has been restored.",
        ) from exc

    return order


@router.get(
    "",
    response_model=list[OrderResponse],
    status_code=status.HTTP_200_OK,
    summary="List orders",
    description=(
        "Returns all orders for Admin users, or only the authenticated customer's own orders. "
        "Supports optional status filtering and pagination."
    ),
)
def list_orders(
    order_status: Optional[OrderStatus] = Query(
        default=None,
        alias="status",
        description="Filter orders by status",
    ),
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum records to return"),
    db: Session = Depends(get_db),
    current_user: TokenUser = Depends(get_current_user),
) -> list[Order]:
    """List orders scoped by user role (Admin sees all; Customer sees own orders)."""
    query = db.query(Order)
    if current_user.role != "admin":
        query = query.filter(Order.user_id == current_user.user_id)

    if order_status is not None:
        query = query.filter(Order.status == order_status.value)

    return query.order_by(Order.id.desc()).offset(skip).limit(limit).all()


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
    status_code=status.HTTP_200_OK,
    summary="Get order by ID",
    description="Retrieves a single order by ID. Accessible to the order owner or an Admin.",
)
def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: TokenUser = Depends(get_current_user),
) -> Order:
    """Fetch an order by ID with ownership or admin verification."""
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with ID {order_id} was not found.",
        )

    _ensure_order_access(order, current_user)
    return order


@router.put(
    "/{order_id}/status",
    response_model=OrderResponse,
    status_code=status.HTTP_200_OK,
    summary="Update order status (Admin only)",
    description=(
        "Updates the fulfillment status of an order. Requires an Admin JWT Bearer token. "
        "Transitioning an active order to 'cancelled' restores stock in Catalog Service."
    ),
)
async def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    db: Session = Depends(get_db),
    _: TokenUser = Depends(require_admin),
    catalog_client: CatalogClient = Depends(get_catalog_client),
) -> Order:
    """Update order status (Admin role required)."""
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with ID {order_id} was not found.",
        )

    if order.status in (OrderStatus.CANCELLED.value, OrderStatus.DELIVERED.value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot change status of an order that is already '{order.status}'.",
        )

    if payload.status == OrderStatus.CANCELLED and order.status != OrderStatus.CANCELLED.value:
        for item in order.items:
            await catalog_client.restore_stock(item.product_id, item.quantity)

    order.status = payload.status.value
    db.commit()
    db.refresh(order)
    return order


@router.delete(
    "/{order_id}",
    response_model=OrderCancelResponse,
    status_code=status.HTTP_200_OK,
    summary="Cancel an order",
    description=(
        "Cancels an active order (unless already shipped, delivered, or cancelled) and "
        "restores product stock in the Catalog Service. Accessible to the order owner or Admin."
    ),
)
async def cancel_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: TokenUser = Depends(get_current_user),
    catalog_client: CatalogClient = Depends(get_catalog_client),
) -> OrderCancelResponse:
    """Cancel an order and restore reserved stock in Catalog Service."""
    order = db.query(Order).filter(Order.id == order_id).first()
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Order with ID {order_id} was not found.",
        )

    _ensure_order_access(order, current_user)

    non_cancellable = {
        OrderStatus.SHIPPED.value,
        OrderStatus.DELIVERED.value,
        OrderStatus.CANCELLED.value,
    }
    if order.status in non_cancellable:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Order {order_id} cannot be cancelled because its status is '{order.status}'.",
        )

    for item in order.items:
        await catalog_client.restore_stock(item.product_id, item.quantity)

    order.status = OrderStatus.CANCELLED.value
    db.commit()
    db.refresh(order)
    return OrderCancelResponse(
        message=f"Order {order_id} cancelled successfully and stock restored.",
        order=OrderResponse.model_validate(order),
    )
