"""FastAPI entrypoint for the Order Service."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from database.db import init_db
from routes.orders import router as orders_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Validate configuration and initialize order database tables on startup."""
    get_settings()
    init_db()
    yield


app = FastAPI(
    title="E-Commerce Order Service",
    version="1.0.0",
    description=(
        "Independent order processing microservice that coordinates with the Catalog Service "
        "over HTTP REST APIs to validate products, reserve stock, calculate totals, and "
        "persist customer orders.\n\n"
        "### Authorization\n"
        "- All `/orders` endpoints require a valid JWT Bearer token.\n"
        "- Customers can create and manage their own orders.\n"
        "- Admins can view all orders and update fulfillment statuses."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(orders_router)


@app.get("/health", tags=["Health"], summary="Service health check")
def health_check() -> dict[str, str]:
    """Return service health status for container orchestration."""
    return {"status": "healthy", "service": "order-service"}
