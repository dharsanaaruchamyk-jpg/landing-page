"""Catalog product CRUD, search, internal stock management, and DummyJSON integration routes."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import get_settings
from app.security import TokenUser, require_admin, verify_internal_service
from database.db import get_db
from models.product import Product
from schemas.product import (
    CatalogCurrencyConfigResponse,
    DummyJSONImportRequest,
    DummyJSONImportResponse,
    DummyJSONProductListResponse,
    DummyJSONProductPreview,
    MessageResponse,
    ProductCreate,
    ProductResponse,
    ProductUpdate,
    StockAdjustmentRequest,
)
from services.catalog_sync import build_sample_product
from services.dummyjson_client import DummyJSONClient, get_dummyjson_client

router = APIRouter(prefix="/products", tags=["Products"])

SAMPLE_DATA_NOTICE = (
    "Products imported from DummyJSON are sample API data for demonstration purposes, "
    "not genuine supplier inventory or real wholesale prices."
)


@router.get(
    "/external/config",
    response_model=CatalogCurrencyConfigResponse,
    status_code=status.HTTP_200_OK,
    summary="Get display currency conversion and sample API metadata",
    description="Returns the configured USD-to-INR exchange rate and sample data notice.",
)
def get_catalog_currency_config() -> CatalogCurrencyConfigResponse:
    """Expose non-secret currency conversion rate and sample data notice."""
    settings = get_settings()
    return CatalogCurrencyConfigResponse(
        base_currency="USD",
        display_currency="INR",
        usd_to_inr_rate=settings.usd_to_inr_rate,
        sample_api_provider="DummyJSON",
        sample_data_notice=SAMPLE_DATA_NOTICE,
    )


@router.get(
    "/external/categories",
    response_model=list[str],
    status_code=status.HTTP_200_OK,
    summary="List DummyJSON product categories",
    description="Fetches all available sample product categories from DummyJSON /products/category-list.",
)
async def list_external_categories(
    dummyjson_client: DummyJSONClient = Depends(get_dummyjson_client),
) -> list[str]:
    """Retrieve category slugs from DummyJSON via HTTPX."""
    return await dummyjson_client.list_categories()


@router.get(
    "/external",
    response_model=DummyJSONProductListResponse,
    status_code=status.HTTP_200_OK,
    summary="Browse DummyJSON sample products (Admin only)",
    description=(
        "Fetches sample products from DummyJSON (/products, /products/search, or "
        "/products/category/{category}) and marks products already imported in SQLite."
    ),
)
async def list_external_products(
    search: Optional[str] = Query(default=None, min_length=1, description="Search query"),
    category: Optional[str] = Query(default=None, min_length=1, description="DummyJSON category slug"),
    skip: int = Query(default=0, ge=0, description="Pagination offset"),
    limit: int = Query(default=20, ge=1, le=100, description="Page size"),
    db: Session = Depends(get_db),
    _: TokenUser = Depends(require_admin),
    dummyjson_client: DummyJSONClient = Depends(get_dummyjson_client),
) -> DummyJSONProductListResponse:
    """Browse external DummyJSON products with duplicate-import detection."""
    settings = get_settings()
    raw = await dummyjson_client.list_products(
        search=search,
        category=category,
        limit=limit,
        skip=skip,
    )
    items = raw.get("products", [])

    external_ids = [int(item["id"]) for item in items if item.get("id") is not None]
    imported_ids: set[int] = set()
    if external_ids:
        rows = (
            db.query(Product.external_id)
            .filter(Product.external_id.in_(external_ids))
            .all()
        )
        imported_ids = {int(row[0]) for row in rows if row[0] is not None}

    previews: list[DummyJSONProductPreview] = []
    for item in items:
        product = build_sample_product(item)
        price_usd = product.price
        previews.append(
            DummyJSONProductPreview(
                external_id=product.external_id,
                name=product.name,
                description=product.description,
                price_usd=price_usd,
                price_inr=round(price_usd * settings.usd_to_inr_rate, 2),
                stock=product.stock,
                category=product.category,
                image_url=product.image_url,
                images=product.images,
                rating=product.rating,
                discount_percentage=product.discount_percentage,
                brand=str(item.get("brand", "")),
                already_imported=product.external_id in imported_ids,
            )
        )

    return DummyJSONProductListResponse(
        products=previews,
        total=int(raw.get("total", len(previews))),
        skip=int(raw.get("skip", skip)),
        limit=int(raw.get("limit", limit)),
        usd_to_inr_rate=settings.usd_to_inr_rate,
        sample_data_notice=SAMPLE_DATA_NOTICE,
    )


@router.post(
    "/external/import",
    response_model=DummyJSONImportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import selected DummyJSON sample products into SQLite (Admin only)",
    description=(
        "Fetches authoritative product data from DummyJSON for each selected external ID, "
        "prevents duplicate imports using external_id, and saves sample products into catalog.db."
    ),
)
async def import_external_products(
    payload: DummyJSONImportRequest,
    db: Session = Depends(get_db),
    _: TokenUser = Depends(require_admin),
    dummyjson_client: DummyJSONClient = Depends(get_dummyjson_client),
) -> DummyJSONImportResponse:
    """Import selected DummyJSON products into the catalog database without duplicates."""
    # Preserve order while deduplicating requested IDs
    unique_ids = list(dict.fromkeys(ext_id for ext_id in payload.external_ids if ext_id > 0))
    if not unique_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide at least one valid positive external product ID.",
        )

    existing_rows = (
        db.query(Product.external_id)
        .filter(Product.external_id.in_(unique_ids))
        .all()
    )
    existing_ids = {int(row[0]) for row in existing_rows if row[0] is not None}

    skipped_ids: list[int] = [ext_id for ext_id in unique_ids if ext_id in existing_ids]
    ids_to_fetch = [ext_id for ext_id in unique_ids if ext_id not in existing_ids]

    created_products: list[Product] = []
    for ext_id in ids_to_fetch:
        item = await dummyjson_client.get_product(ext_id)
        product = build_sample_product(item)
        if product.external_id != ext_id:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"DummyJSON returned an unexpected product for ID {ext_id}.",
            )
        db.add(product)
        created_products.append(product)

    if created_products:
        db.commit()
        for prod in created_products:
            db.refresh(prod)

    return DummyJSONImportResponse(
        imported_count=len(created_products),
        skipped_count=len(skipped_ids),
        imported_products=[ProductResponse.model_validate(p) for p in created_products],
        skipped_external_ids=skipped_ids,
        message=(
            f"Imported {len(created_products)} sample DummyJSON product(s); "
            f"skipped {len(skipped_ids)} duplicate(s)."
        ),
    )


@router.post(
    "",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new product (Admin only)",
    description="Adds a new product to the catalog database. Requires an Admin JWT Bearer token.",
)
def create_product(
    payload: ProductCreate,
    db: Session = Depends(get_db),
    _: TokenUser = Depends(require_admin),
) -> Product:
    """Create a product (Admin role required)."""
    product = Product(
        name=payload.name,
        description=payload.description,
        price=payload.price,
        stock=payload.stock,
        category=payload.category,
        image_url=payload.image_url,
        images=payload.images,
        rating=payload.rating,
        discount_percentage=payload.discount_percentage,
        source="manual",
        is_sample_data=False,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


@router.get(
    "",
    response_model=list[ProductResponse],
    status_code=status.HTTP_200_OK,
    summary="List or search products",
    description=(
        "Retrieves all products from the catalog. Supports optional case-insensitive search "
        "by product name/description, filtering by category, and pagination."
    ),
)
def list_products(
    search: Optional[str] = Query(
        default=None,
        min_length=1,
        description="Search products by name or description",
    ),
    category: Optional[str] = Query(
        default=None,
        min_length=1,
        description="Filter products by category name",
    ),
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum records to return"),
    db: Session = Depends(get_db),
) -> list[Product]:
    """List products with optional search and category filtering."""
    query = db.query(Product)

    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(Product.name.ilike(term), Product.description.ilike(term))
        )

    if category:
        query = query.filter(Product.category.ilike(category.strip()))

    return query.order_by(Product.id.asc()).offset(skip).limit(limit).all()


@router.get(
    "/{product_id}",
    response_model=ProductResponse,
    status_code=status.HTTP_200_OK,
    summary="Get product by ID",
    description="Retrieves a single product by its unique ID.",
)
def get_product(
    product_id: int,
    db: Session = Depends(get_db),
) -> Product:
    """Fetch a single product by ID or return 404."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product with ID {product_id} was not found.",
        )
    return product


@router.put(
    "/{product_id}",
    response_model=ProductResponse,
    status_code=status.HTTP_200_OK,
    summary="Update product details (Admin only)",
    description="Updates one or more fields of an existing product. Requires an Admin JWT Bearer token.",
)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
    _: TokenUser = Depends(require_admin),
) -> Product:
    """Update product fields (Admin role required)."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product with ID {product_id} was not found.",
        )

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one field must be provided for update.",
        )

    for field, value in updates.items():
        setattr(product, field, value)

    db.commit()
    db.refresh(product)
    return product


@router.delete(
    "/{product_id}",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete a product (Admin only)",
    description="Deletes a product from the catalog database. Requires an Admin JWT Bearer token.",
)
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    _: TokenUser = Depends(require_admin),
) -> MessageResponse:
    """Delete a product by ID (Admin role required)."""
    product = db.query(Product).filter(Product.id == product_id).first()
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product with ID {product_id} was not found.",
        )

    db.delete(product)
    db.commit()
    return MessageResponse(message=f"Product {product_id} deleted successfully.")


@router.post(
    "/{product_id}/deduct-stock",
    response_model=ProductResponse,
    status_code=status.HTTP_200_OK,
    summary="Deduct product stock (Internal Service API)",
    description=(
        "Atomically validates and deducts product inventory during order placement. "
        "Protected by the X-Service-Secret internal header."
    ),
    dependencies=[Depends(verify_internal_service)],
)
def deduct_product_stock(
    product_id: int,
    payload: StockAdjustmentRequest,
    db: Session = Depends(get_db),
) -> Product:
    """Atomically decrement stock if sufficient inventory exists."""
    updated_rows = (
        db.query(Product)
        .filter(Product.id == product_id, Product.stock >= payload.quantity)
        .update({Product.stock: Product.stock - payload.quantity})
    )
    if updated_rows == 0:
        db.rollback()
        product = db.query(Product).filter(Product.id == product_id).first()
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Product with ID {product_id} was not found.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Insufficient stock for product '{product.name}' (ID {product_id}): "
                f"requested {payload.quantity}, available {product.stock}."
            ),
        )

    db.commit()
    product = db.query(Product).filter(Product.id == product_id).first()
    return product


@router.post(
    "/{product_id}/restore-stock",
    response_model=ProductResponse,
    status_code=status.HTTP_200_OK,
    summary="Restore product stock (Internal Service API)",
    description=(
        "Restores product inventory when an order is cancelled or rolled back. "
        "Protected by the X-Service-Secret internal header."
    ),
    dependencies=[Depends(verify_internal_service)],
)
def restore_product_stock(
    product_id: int,
    payload: StockAdjustmentRequest,
    db: Session = Depends(get_db),
) -> Product:
    """Increment stock back when an order is cancelled or compensated."""
    updated_rows = (
        db.query(Product)
        .filter(Product.id == product_id)
        .update({Product.stock: Product.stock + payload.quantity})
    )
    if updated_rows == 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product with ID {product_id} was not found.",
        )

    db.commit()
    product = db.query(Product).filter(Product.id == product_id).first()
    return product
