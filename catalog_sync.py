"""Import and synchronize sample products from DummyJSON into the catalog."""

import math
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from models.product import Product
from services.dummyjson_client import DummyJSONClient


def _external_id(item: dict[str, Any]) -> int:
    try:
        product_id = int(item["id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="DummyJSON returned a product without a valid ID.",
        ) from exc

    if product_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="DummyJSON returned a product with an invalid ID.",
        )
    return product_id


def _image_urls(item: dict[str, Any]) -> list[str]:
    candidates: list[str] = []
    thumbnail = item.get("thumbnail")
    if isinstance(thumbnail, str) and thumbnail.strip():
        candidates.append(thumbnail.strip())

    images = item.get("images")
    if isinstance(images, list):
        candidates.extend(
            image.strip()
            for image in images
            if isinstance(image, str) and image.strip()
        )

    return list(dict.fromkeys(url[:500] for url in candidates))


def _optional_rating(value: Any) -> float | None:
    try:
        rating = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(rating) or not 0 <= rating <= 5:
        return None
    return round(rating, 2)


def _optional_discount(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        discount = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(discount) or not 0 <= discount <= 100:
        return None
    return round(discount, 2)


def _format_category(raw_category: Any) -> str:
    category = str(raw_category or "General").strip()
    return category.replace("-", " ").title() if category else "General"


def build_sample_product(item: dict[str, Any]) -> Product:
    """Map one DummyJSON record to the existing catalog product model."""
    product_id = _external_id(item)
    title = str(item.get("title") or f"Sample Product {product_id}").strip()

    try:
        price = float(item.get("price", 0))
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"DummyJSON returned an invalid price for product {product_id}.",
        ) from exc
    if not math.isfinite(price) or price <= 0:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"DummyJSON returned an invalid price for product {product_id}.",
        )

    try:
        stock = max(0, int(item.get("stock", 0)))
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"DummyJSON returned invalid stock for product {product_id}.",
        ) from exc

    images = _image_urls(item)
    return Product(
        name=title[:150],
        description=str(item.get("description", "")).strip()[:2000],
        price=round(price, 2),
        stock=stock,
        category=_format_category(item.get("category"))[:80],
        image_url=images[0] if images else "",
        images=images,
        rating=_optional_rating(item.get("rating")),
        discount_percentage=_optional_discount(item.get("discountPercentage")),
        external_id=product_id,
        source="dummyjson",
        is_sample_data=True,
    )


async def sync_dummyjson_catalog(db: Session, client: DummyJSONClient) -> int:
    """Insert all unseen DummyJSON products in one transaction without overwriting catalog data."""
    items = await client.list_all_products()
    item_by_id: dict[int, dict[str, Any]] = {}
    for item in items:
        item_by_id.setdefault(_external_id(item), item)

    if not item_by_id:
        return 0

    existing_ids = {
        int(row[0])
        for row in db.query(Product.external_id)
        .filter(Product.external_id.in_(item_by_id))
        .all()
        if row[0] is not None
    }
    new_products = [
        build_sample_product(item)
        for product_id, item in item_by_id.items()
        if product_id not in existing_ids
    ]
    if not new_products:
        return 0

    try:
        db.add_all(new_products)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise

    return len(new_products)
