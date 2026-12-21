# Multi-Service E-Commerce Backend

A complete, containerized **Multi-Service E-Commerce Backend** built with **Python**, **FastAPI**, **SQLAlchemy (SQLite)**, **JWT Authentication**, **bcrypt**, **HTTPX**, **Pytest**, and **Docker Compose**.

---

## 1. Project Introduction

Modern e-commerce platforms require modular, independently deployable services that separate concerns such as user identity management, product catalog administration, and order processing. This project demonstrates a clean, beginner-friendly microservices backend where three independent FastAPI services run in separate Docker containers, persist data in isolated SQLite databases, authenticate users via signed JSON Web Tokens (JWT), and communicate over internal REST APIs using Docker service DNS names.

---

## 2. Problem Statement

Monolithic e-commerce applications tightly couple authentication, inventory management, and order workflows into a single codebase and database. As the application grows, any change to one module requires redeploying the entire system, scaling individual components becomes difficult, and failures in one area can impact the entire platform.

This project solves those challenges by decomposing the backend into three autonomous microservices with clear boundaries, independent databases, role-based access control (RBAC), and resilient HTTP service-to-service communication.

---

## 3. Project Objectives

- Design and implement three independent FastAPI microservices: **Auth Service**, **Catalog Service**, and **Order Service**.
- Enforce secure user registration and login using **bcrypt** password hashing and **JWT** Bearer tokens.
- Implement **Role-Based Access Control (RBAC)** separating `admin` and `customer` privileges.
- Enable **database-per-service isolation** using SQLAlchemy ORM and SQLite with persistent Docker volumes.
- Implement **synchronous/async REST service-to-service communication** using `HTTPX` with timeouts, stock validation, atomic stock deduction, and rollback/cancellation stock restoration.
- Orchestrate all services, networks, volumes, environment variables, and health checks using **Docker Compose**.
- Provide interactive **Swagger UI** documentation for every service and a full **Pytest** automated test suite.

---

## 4. System Architecture

```mermaid
flowchart LR
    Client["Client (Swagger UI / Postman / curl)"]

    subgraph DockerNetwork["Docker Bridge Network (ecommerce-network)"]
        Auth["Auth Service :8001"]
        Catalog["Catalog Service :8002"]
        Order["Order Service :8003"]

        AuthDB[("auth.db\n(auth_data volume)")]
        CatalogDB[("catalog.db\n(catalog_data volume)")]
        OrderDB[("orders.db\n(order_data volume)")]

        Auth --- AuthDB
        Catalog --- CatalogDB
        Order --- OrderDB

        Order -- "HTTP REST (HTTPX)\nhttp://catalog-service:8002\nX-Service-Secret" --> Catalog
    end

    Client -- "POST /auth/register, /auth/login\nGET /auth/me" --> Auth
    Client -- "CRUD /products (JWT Admin/Public)" --> Catalog
    Client -- "CRUD /orders (JWT Customer/Admin)" --> Order
```

### Order Placement Workflow (Service-to-Service Communication)

1. Customer registers (`POST /auth/register`) and logs in (`POST /auth/login`) on **Auth Service** to obtain a signed JWT Bearer token.
2. Customer browses products (`GET /products`) on **Catalog Service**.
3. Customer submits an order request (`POST /orders`) with their JWT token to **Order Service**.
4. **Order Service** verifies the JWT token locally using the shared `JWT_SECRET_KEY`.
5. **Order Service** calls **Catalog Service** (`http://catalog-service:8002/products/{product_id}`) to verify the product exists and check stock availability.
6. **Order Service** calls **Catalog Service** (`POST /products/{product_id}/deduct-stock`) with the `X-Service-Secret` header to atomically reserve inventory.
7. **Order Service** calculates line-item subtotals and `total_amount` from Catalog Service unit prices, persists the order in `orders.db`, and returns `201 Created`.
8. If an item fails mid-order or a customer cancels an order (`DELETE /orders/{order_id}`), **Order Service** calls `POST /products/{product_id}/restore-stock` to compensate and restore stock.

---

## 5. Technology Stack

| Layer | Technology |
| :--- | :--- |
| Language | Python 3.12+ |
| Web Framework | FastAPI |
| ASGI Server | Uvicorn |
| ORM & Database | SQLAlchemy 2.0 + SQLite |
| Validation | Pydantic v2 |
| Authentication | PyJWT (`HS256` Bearer Tokens) |
| Password Hashing | `bcrypt` |
| Inter-Service HTTP | `HTTPX` (`AsyncClient`) |
| Testing | `Pytest` + `HTTPX` |
| Containerization | Docker & Docker Compose |
| API Documentation | OpenAPI 3 / Swagger UI |

---

## 6. Folder Structure & Module Descriptions

```text
project/
├── auth-service/
│   ├── app/
│   │   ├── config.py          # Environment config & JWT settings validation
│   │   └── main.py            # FastAPI app, lifespan DB init, /health endpoint
│   ├── database/
│   │   └── db.py              # SQLAlchemy engine, SessionLocal, Base
│   ├── models/
│   │   └── user.py            # User ORM model (id, username, email, role, hash)
│   ├── schemas/
│   │   └── user.py            # Pydantic request/response schemas & validation
│   ├── routes/
│   │   └── auth.py            # /auth/register, /auth/login, /auth/me
│   ├── security/
│   │   ├── jwt_handler.py     # JWT creation & verification
│   │   └── password.py        # bcrypt hashing & verification
│   ├── requirements.txt
│   └── Dockerfile
│
├── catalog-service/
│   ├── app/
│   │   ├── config.py          # Catalog environment settings
│   │   ├── main.py            # FastAPI app, lifespan DB init, /health endpoint
│   │   └── security.py        # JWT Admin guard & X-Service-Secret verification
│   ├── database/
│   │   └── db.py              # Isolated SQLAlchemy setup for catalog.db
│   ├── models/
│   │   └── product.py         # Product ORM model
│   ├── schemas/
│   │   └── product.py         # Product & stock adjustment Pydantic schemas
│   ├── routes/
│   │   └── products.py        # /products CRUD, search, deduct-stock, restore-stock
│   ├── requirements.txt
│   └── Dockerfile
│
├── order-service/
│   ├── app/
│   │   ├── config.py          # Order & Catalog URL environment settings
│   │   ├── main.py            # FastAPI app, lifespan DB init, /health endpoint
│   │   └── security.py        # JWT verification & role dependencies
│   ├── database/
│   │   └── db.py              # Isolated SQLAlchemy setup for orders.db
│   ├── models/
│   │   └── order.py           # Order & OrderItem ORM models
│   ├── schemas/
│   │   └── order.py           # Order creation, status, cancellation schemas
│   ├── routes/
│   │   └── orders.py          # /orders CRUD, cancellation, status updates
│   ├── services/
│   │   └── catalog_client.py  # HTTPX client with timeouts & error handling
│   ├── requirements.txt
│   └── Dockerfile
│
├── tests/
│   ├── conftest.py                  # Live multi-service Pytest fixtures
│   ├── test_auth_service.py         # Registration, login, JWT & invalid token tests
│   ├── test_catalog_service.py      # Product CRUD, search & Admin RBAC tests
│   ├── test_order_service.py        # Order flow, stock, rollback, auth & 503 tests
│   ├── test_frontend_integration.py # Frontend asset, CORS & browser E2E flow tests
│   └── test_dummyjson_integration.py# DummyJSON HTTPX integration, INR & deduplication tests
│
├── frontend/
│   ├── index.html                   # Amazon-inspired Home page
│   ├── products.html                # Catalog search, category filter & price sorting
│   ├── product-details.html         # Product details, Add to Cart & Buy Now
│   ├── cart.html                    # Shopping cart, quantities & quick checkout
│   ├── checkout.html                # Full checkout page
│   ├── login.html                   # User login & JWT storage
│   ├── register.html                # User registration (Customer or Admin)
│   ├── orders.html                  # My Orders & 5-step order status tracking
│   ├── admin.html                   # Admin Dashboard (Product CRUD & Order Status)
│   ├── css/style.css                # Bootstrap 5 + Amazon-inspired dark navy/yellow styling
│   ├── js/api.js                    # Fetch API wrapper, microservice URLs & navbar shell
│   ├── js/auth.js                   # JWT session handling, login & registration
│   ├── js/products.js               # Catalog CRUD, search, filter, sort & Home/Details UI
│   ├── js/cart.js                   # Shopping cart persistence & Checkout flow
│   ├── js/orders.js                 # Order placement, tracking, cancellation & Admin orders
│   ├── nginx.conf                   # Nginx config for containerized frontend
│   └── Dockerfile                   # Frontend Nginx container image
│
├── docker-compose.yml         # Multi-container orchestration, volumes, healthchecks
├── .env.example               # Template environment configuration
├── .gitignore
├── pytest.ini
├── requirements-dev.txt
└── README.md
```

---

## 7. Database Design

Each microservice owns an independent SQLite database file:

### Auth Service (`auth.db`)
**Table: `users`**
- `id` (INTEGER, PK)
- `username` (VARCHAR(50), UNIQUE, NOT NULL)
- `email` (VARCHAR(255), UNIQUE, NOT NULL)
- `full_name` (VARCHAR(120), NOT NULL)
- `hashed_password` (VARCHAR(255), NOT NULL)
- `role` (VARCHAR(20), DEFAULT `'customer'`)
- `is_active` (BOOLEAN, DEFAULT `true`)
- `created_at`, `updated_at` (DATETIME)

### Catalog Service (`catalog.db`)
**Table: `products`**
- `id` (INTEGER, PK)
- `name` (VARCHAR(150), NOT NULL)
- `description` (TEXT)
- `price` (FLOAT, NOT NULL)
- `stock` (INTEGER, NOT NULL)
- `category` (VARCHAR(80), NOT NULL)
- `created_at`, `updated_at` (DATETIME)

### Order Service (`orders.db`)
**Table: `orders`**
- `id` (INTEGER, PK)
- `user_id` (INTEGER, NOT NULL)
- `username` (VARCHAR(50), NOT NULL)
- `user_email` (VARCHAR(255), NOT NULL)
- `status` (VARCHAR(30), DEFAULT `'pending'`)
- `total_amount` (FLOAT, NOT NULL)
- `shipping_address` (VARCHAR(500), NOT NULL)
- `notes` (TEXT)
- `created_at`, `updated_at` (DATETIME)

**Table: `order_items`**
- `id` (INTEGER, PK)
- `order_id` (INTEGER, FK -> `orders.id` ON DELETE CASCADE)
- `product_id` (INTEGER, NOT NULL)
- `product_name` (VARCHAR(150), NOT NULL)
- `unit_price` (FLOAT, NOT NULL)
- `quantity` (INTEGER, NOT NULL)
- `subtotal` (FLOAT, NOT NULL)

---

## 8. API Endpoints

### Auth Service (`http://localhost:8001`)
| Method | Endpoint | Auth Required | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/auth/register` | Public | Register a new `customer` or `admin` user |
| `POST` | `/auth/login` | Public | Authenticate user and receive JWT token |
| `GET` | `/auth/me` | JWT Bearer | Get currently authenticated user profile |
| `GET` | `/health` | Public | Health check endpoint |

### Catalog Service (`http://localhost:8002`)
| Method | Endpoint | Auth Required | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/products` | JWT (`admin`) | Add a new product |
| `GET` | `/products` | Public | List products (`?search=...&category=...&skip=0&limit=50`) |
| `GET` | `/products/{product_id}` | Public | View product details by ID |
| `PUT` | `/products/{product_id}` | JWT (`admin`) | Update product details |
| `DELETE` | `/products/{product_id}` | JWT (`admin`) | Delete a product |
| `GET` | `/products/external/config` | Public | Get USD-to-INR conversion rate & DummyJSON sample-data notice |
| `GET` | `/products/external/categories` | Public | Fetch all categories from DummyJSON `/products/category-list` |
| `GET` | `/products/external` | JWT (`admin`) | Browse/search/filter DummyJSON sample products prior to import |
| `POST` | `/products/external/import` | JWT (`admin`) | Import selected DummyJSON products into SQLite (prevents duplicates via `external_id`) |
| `POST` | `/products/{product_id}/deduct-stock` | `X-Service-Secret` | Internal API for Order Service stock reservation |
| `POST` | `/products/{product_id}/restore-stock` | `X-Service-Secret` | Internal API for restoring stock on cancellation |
| `GET` | `/health` | Public | Health check endpoint |

### Order Service (`http://localhost:8003`)
| Method | Endpoint | Auth Required | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/orders` | JWT (`customer`/`admin`) | Create order (validates & reserves stock via Catalog Service) |
| `GET` | `/orders` | JWT (`customer`/`admin`) | List own orders (Customer) or all orders (Admin) |
| `GET` | `/orders/{order_id}` | JWT (Owner or `admin`) | View order details by ID |
| `PUT` | `/orders/{order_id}/status` | JWT (`admin`) | Update order status (`pending`, `confirmed`, `processing`, `shipped`, `delivered`, `cancelled`) |
| `DELETE` | `/orders/{order_id}` | JWT (Owner or `admin`) | Cancel an order and restore stock in Catalog Service |
| `GET` | `/health` | Public | Health check endpoint |

---

## 9. Installation & Environment Setup (Windows / VS Code)

### Prerequisites
- **Docker Desktop** (for containerized execution)
- **Python 3.11+** (for local execution and running Pytest)
- **VS Code** (recommended IDE)

### Step 1: Configure Environment Variables
Copy `.env.example` to `.env` in the project root:

**PowerShell:**
```powershell
Copy-Item .env.example .env
```

Open `.env` and replace `JWT_SECRET_KEY` and `INTERNAL_SERVICE_SECRET` with strong random strings before deploying.

---

## 10. Running with Docker Compose (Recommended)

Make sure **Docker Desktop** is running, then run from the project root:

```powershell
docker compose up --build -d
```

*(If using legacy Compose v1, run `docker-compose up --build -d`.)*

Check running containers and health status:
```powershell
docker compose ps
```

View logs:
```powershell
docker compose logs -f
```

Stop containers (while keeping persistent database volumes):
```powershell
docker compose down
```

### Frontend & Swagger UI URLs (When Running)
- **PrimeCart Web Storefront (Frontend):** http://localhost:3000
- **Auth Service Docs:** http://localhost:8001/docs
- **Catalog Service Docs:** http://localhost:8002/docs
- **Order Service Docs:** http://localhost:8003/docs

---

## 11. Running Locally Without Docker (Development Mode)

1. Create and activate a virtual environment:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

2. Install dependencies for all services and testing:
```powershell
pip install -r auth-service/requirements.txt
pip install -r catalog-service/requirements.txt
pip install -r order-service/requirements.txt
pip install -r requirements-dev.txt
```

3. Ensure `.env` exists (`Copy-Item .env.example .env`) and set local overrides in your terminal or separate shells (on Windows with Smart App Control, set `$env:DISABLE_SQLALCHEMY_CEXT="1"` if SQLAlchemy C-extension DLLs are blocked):

**Terminal 1 — Auth Service:**
```powershell
cd auth-service
$env:AUTH_DATABASE_URL="sqlite:///./data/auth.db"
uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

**Terminal 2 — Catalog Service:**
```powershell
cd catalog-service
$env:CATALOG_DATABASE_URL="sqlite:///./data/catalog.db"
uvicorn app.main:app --host 127.0.0.1 --port 8002 --reload
```

**Terminal 3 — Order Service:**
```powershell
cd order-service
$env:ORDER_DATABASE_URL="sqlite:///./data/orders.db"
$env:CATALOG_SERVICE_URL="http://127.0.0.1:8002"
$env:AUTH_SERVICE_URL="http://127.0.0.1:8001"
uvicorn app.main:app --host 127.0.0.1 --port 8003 --reload
```

**Terminal 4 — Frontend Web Server:**
```powershell
cd frontend
python -m http.server 3000
```
Then open **http://localhost:3000** in your browser.

---

## 12. Automated Testing (Pytest)

The `tests/` suite spins up all three microservices on ephemeral localhost ports with isolated temporary SQLite databases and verifies authentication, RBAC, CRUD, service-to-service stock deduction/restoration, error handling, and service unavailability (`503`).

Run all tests from the project root:
```powershell
.\.venv\Scripts\python.exe -m pytest
```

---

## 13. DummyJSON Product API & INR Conversion

- **External Sample API:** Catalog Service integrates `https://dummyjson.com` via `HTTPX` ([catalog-service/services/dummyjson_client.py](catalog-service/services/dummyjson_client.py)).
- **Automatic Startup Sync:** Catalog Service requests `/products?limit=0` at startup and adds every product not already present by `external_id`. Existing manual products and previously imported records are preserved; set `DUMMYJSON_AUTO_IMPORT=false` to disable the sync.
- **Admin Import Workflow:** Sign in as an **Admin**, open **Admin Dashboard** (`admin.html`), and click **Import Products (DummyJSON)** to search, filter by category (`/products/category-list`), and import sample products into `catalog.db`. Duplicate imports are prevented automatically using `external_id`.
- **Imported Fields:** Categories, names, descriptions, USD prices, stock, ratings, discount percentages, thumbnails, and image lists are stored in the Catalog database.
- **Sample Data Notice:** Automatically imported and manually imported products are clearly labeled **Sample API Product** because DummyJSON supplies demonstration data, not a live Amazon/Meesho marketplace, genuine supplier inventory, or real wholesale prices.
- **INR Currency Conversion:** Base product prices are stored in USD and converted to **INR (`₹`)** for display using the `USD_TO_INR_RATE` environment variable (default `83.50` in `.env.example`), exposed publicly via `GET /products/external/config`.

---

## 14. Manual API Testing Workflow (Swagger UI & Postman)

### Swagger UI Walkthrough
1. Open **Auth Service** (`http://localhost:8001/docs`):
   - Call `POST /auth/register` twice: once with `"role": "admin"` and once with `"role": "customer"`.
   - Call `POST /auth/login` with the Admin credentials and copy the `access_token`.
2. Open **Catalog Service** (`http://localhost:8002/docs`):
   - Click the **Authorize** button (top-right), paste the Admin `access_token`, and click **Authorize**.
   - Call `POST /products` to create a product.
   - Call `GET /products` to verify it is listed.
3. Open **Auth Service** (`http://localhost:8001/docs`):
   - Call `POST /auth/login` with the Customer credentials and copy the Customer `access_token`.
4. Open **Order Service** (`http://localhost:8003/docs`):
   - Click **Authorize** and paste the Customer `access_token`.
   - Call `POST /orders` referencing the `product_id` you created.
   - Verify the order total is calculated automatically and check `GET /products/{product_id}` in Catalog Service to confirm stock decreased!

---

## 14. Example API Requests & Responses

### 1. Register Admin User (`POST http://localhost:8001/auth/register`)
**Request:**
```json
{
  "username": "store_admin",
  "email": "admin@shopdemo.com",
  "full_name": "Store Admin",
  "password": "AdminPassword123!",
  "role": "admin"
}
```
**Response (`201 Created`):**
```json
{
  "id": 1,
  "username": "store_admin",
  "email": "admin@shopdemo.com",
  "full_name": "Store Admin",
  "role": "admin",
  "is_active": true,
  "created_at": "2026-12-17T10:30:00Z"
}
```

### 2. Login (`POST http://localhost:8001/auth/login`)
**Request:**
```json
{
  "email": "admin@shopdemo.com",
  "password": "AdminPassword123!"
}
```
**Response (`200 OK`):**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "expires_in": 3600,
  "user": {
    "id": 1,
    "username": "store_admin",
    "email": "admin@shopdemo.com",
    "full_name": "Store Admin",
    "role": "admin",
    "is_active": true,
    "created_at": "2026-12-17T10:30:00Z"
  }
}
```

### 3. Create Product (`POST http://localhost:8002/products`)
**Header:** `Authorization: Bearer <ADMIN_JWT_TOKEN>`
**Request:**
```json
{
  "name": "Wireless Mechanical Keyboard",
  "description": "Compact 75% mechanical keyboard with hot-swappable switches.",
  "price": 89.99,
  "stock": 25,
  "category": "Electronics"
}
```
**Response (`201 Created`):**
```json
{
  "id": 1,
  "name": "Wireless Mechanical Keyboard",
  "description": "Compact 75% mechanical keyboard with hot-swappable switches.",
  "price": 89.99,
  "stock": 25,
  "category": "Electronics",
  "created_at": "2026-12-17T10:35:00Z",
  "updated_at": "2026-12-17T10:35:00Z"
}
```

### 4. Create Order (`POST http://localhost:8003/orders`)
**Header:** `Authorization: Bearer <CUSTOMER_JWT_TOKEN>`
**Request:**
```json
{
  "items": [
    {
      "product_id": 1,
      "quantity": 2
    }
  ],
  "shipping_address": "221B Baker Street, Apt 4, New York, NY 10001",
  "notes": "Leave at front desk"
}
```
**Response (`201 Created`):**
```json
{
  "id": 1,
  "user_id": 2,
  "username": "alice_buyer",
  "user_email": "alice@shopdemo.com",
  "status": "pending",
  "total_amount": 179.98,
  "shipping_address": "221B Baker Street, Apt 4, New York, NY 10001",
  "notes": "Leave at front desk",
  "items": [
    {
      "id": 1,
      "product_id": 1,
      "product_name": "Wireless Mechanical Keyboard",
      "unit_price": 89.99,
      "quantity": 2,
      "subtotal": 179.98
    }
  ],
  "created_at": "2026-12-17T10:40:00Z",
  "updated_at": "2026-12-17T10:40:00Z"
}
```

### 5. Error Response Example — Insufficient Stock (`409 Conflict`)
```json
{
  "detail": "Insufficient stock for product 'Wireless Mechanical Keyboard' (ID 1): requested 500, available 23."
}
```
