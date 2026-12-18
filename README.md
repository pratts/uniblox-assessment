# Checkout and Rewards Service

## Purpose

The checkout backend for a small ecommerce store, with a minimal demo UI.

Customers create carts and check out. Every *n*th successful order makes the next *x*% coupon
eligible, and an administrator generates it. Anyone can use a coupon, once. The service is
built so that retries, concurrent checkouts, inventory changes and competition for a coupon
have predictable outcomes.

| Layer    | Choice                                                   |
|----------|----------------------------------------------------------|
| Backend  | Python, Flask, psycopg 3 with `psycopg_pool`, gunicorn   |
| Database | PostgreSQL                                               |
| Frontend | React + Vite                                             |
| Auth     | JWT bearer tokens (PyJWT), roles `customer` and `admin`; a switch, off by default |
| API      | Versioned under `/api/v1`                                |
| Cache    | None (see [TRADEOFFS.md](TRADEOFFS.md))                  |

- [REQUIREMENTS.MD](REQUIREMENTS.MD): the original problem statement
- [API.md](API.md): versioned endpoints, authentication, status codes and errors
- [openapi.yaml](openapi.yaml): the same contract as an OpenAPI 3.1 document, checked by a test
- [DECISIONS.md](DECISIONS.md): invariants, semantics, concurrency strategy, decisions
- [TRADEOFFS.md](TRADEOFFS.md): what was given up and why, known limitations

## Prerequisites

- Python 3.10 or newer (developed on 3.12)
- Node 20.19+ or 22.12+, only for the UI (developed on 24)
- Docker with Compose, or your own PostgreSQL (see below)
- `make`

## Deployment scripts

Each component is one command, run from the repository root.

| Command         | What it does                                                             |
|-----------------|--------------------------------------------------------------------------|
| `make db`       | Starts PostgreSQL on `127.0.0.1:5433`                                    |
| `make backend`  | Installs dependencies, starts the database, creates and seeds it, serves the API on `http://127.0.0.1:8000` |
| `make frontend` | Installs, builds and serves the UI on `http://127.0.0.1:5173`            |
| `make seed`     | Creates missing tables and loads the seed data **only into an empty database**; never changes existing rows |
| `make tokens`   | Regenerates the demo tokens hardcoded in the UI                          |
| `make token ID=5` | Prints one user's token, for curl                                      |
| `make reset`    | **Deletes all store data** and seeds again (`flask reset-db`, which asks first) |
| `make test`     | Runs the backend tests against a separate `store_test` database          |
| `make test-ui`  | Runs the five UI tests (vitest)                                          |
| `make lint`     | Checks style and common mistakes with ruff (settings in `backend/pyproject.toml`) |
| `make stop`     | Stops the database container, keeping its data                           |

Run `make backend` and `make frontend` in two terminals.

| Page  | URL                             |
|-------|---------------------------------|
| Shop  | `http://127.0.0.1:5173/`: products, cart, coupon box with **View coupons** |
| Admin | `http://127.0.0.1:5173/admin`: generate coupons; sales, order, coupon and inventory tables |

### Authentication switch

Authentication is **off by default** (`AUTH_ENABLED=false`), so the API can be called with no
token. Every caller is then an administrator, acting as the user named in an optional
`X-User-Id` header (default user 1). Carts and orders still belong to that user.

To turn it on, run the backend with the switch:

```sh
AUTH_ENABLED=true make backend
```

Every request then needs a JWT, customers can reach only their own carts and orders, and admin
endpoints need the `admin` role. `make token ID=5` prints a token. `make` supplies a public demo
`JWT_SECRET`; running the server some other way with authentication on requires you to set one.

Both pages have a **Signed in as** menu with the five seeded users, remembered across the
pages. The UI always sends that user's hardcoded token (`frontend/src/tokens.js`) and
`X-User-Id`; there is no login screen.

| Mode | On `/admin` as a customer | On `/admin` as **Elif Kaya** (administrator) |
|------|---------------------------|----------------------------------------------|
| `AUTH_ENABLED=true` | *No access* (the API returned 403) | *Access granted* |
| off (default) | *Access granted*: nothing is checked | *Access granted* |

The pages do not decide access themselves; they show what the API answers.

After pulling changes, restart both commands; `make backend` updates the tables in place.

These commands run everything on one machine. The UI is served by `vite preview`, which is
for demonstration, not production hosting.

### Using your own PostgreSQL instead of Docker

```sh
createdb store
export DATABASE_URL=postgresql://localhost/store
make backend

# Tests DROP all tables, so the database name must end in _test.
# It is created if missing (the role needs CREATEDB).
TEST_DATABASE_URL=postgresql://localhost/store_test make test
```

### Configuration

| Variable                | Default                                      | Meaning                           |
|-------------------------|----------------------------------------------|-----------------------------------|
| `DATABASE_URL`          | `postgresql://store:store@127.0.0.1:5433/store` | Database connection            |
| `COUPON_EVERY_N_ORDERS` | `5`                                          | *n*: orders per coupon            |
| `COUPON_PERCENT`        | `10`                                         | *x*: discount of generated coupons |
| `AUTH_ENABLED`          | `false`                                      | `true` requires a JWT on every call and checks roles |
| `JWT_SECRET`            | none                                         | HS256 key, at least 32 characters. **Required when `AUTH_ENABLED=true`**: the server refuses to start without it. `make` supplies a public demo value, which the UI's tokens are signed with; after setting your own, run `make tokens` |
| `DB_POOL_MAX`           | `10`                                         | Connections per gunicorn worker   |
| `DB_POOL_TIMEOUT`       | `10`                                         | Seconds a request waits for a free connection before getting 503 |
| `DB_LOCK_TIMEOUT_MS`    | `5000`                                       | Longest a statement waits for a row lock; then the request rolls back and gets 503 (safe to retry) |
| `DB_STATEMENT_TIMEOUT_MS` | `15000`                                    | Longest any statement may run; then the same 503 |

## Seed data

- **Users:** Asha Rao, Ben Carter, Chen Wei, Dana Silva (customers) and Elif Kaya (administrator), ids 1–5 on a fresh database
- **Products:** five, including *Limited Edition Desk Mat* with only **3** in stock
- **Coupons:** none. Every coupon is earned: after every *n*th order (default 5) an administrator
  can generate one (10% off, usable once by anyone). So the report's `generated` figure
  counts only milestone coupons.

## How to use

With `make backend` running (authentication off, the default):

```sh
API=http://127.0.0.1:8000/api/v1
JSON='Content-Type: application/json'
ASHA='X-User-Id: 1'           # which user is acting; the default user is 1

CART=$(curl -s -X POST $API/carts -H "$ASHA" |
       python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')

# Two mice: the response shows subtotal_cents = 4998
curl -s -X PUT $API/carts/$CART/items/2 -H "$ASHA" -H "$JSON" -d '{"quantity": 2}'

# Run this twice: 201 the first time, then 200 with the same order
curl -i -X POST $API/carts/$CART/checkout -H "$ASHA" -H "$JSON" \
     -d '{"expected_subtotal_cents": 4998}'

# Repeat the cart and checkout steps for four more orders (new carts). After the 5th order,
# generate the milestone coupon (201), then repeat the call (200, the same coupon)
curl -s -X POST $API/admin/coupons
curl -s -X POST $API/admin/coupons
# Use the "code" it returned in a later checkout: ... -d '{"expected_subtotal_cents": 2499,
#   "coupon_code": "SAVE-..."}'

curl -s "$API/admin/orders?limit=10"   # every order, to check against the report
curl -s $API/admin/report
```

With `AUTH_ENABLED=true`, send `-H "Authorization: Bearer $(make -s token ID=1)"` instead of
`X-User-Id`, and an admin token (`ID=5`) for the `/admin` calls; a customer token gets 403.

## Layout

```
backend/app/
  routes.py      HTTP parsing; one transaction per request (a decorator); /api/v1 routes
  auth.py        JWT validation, roles, the AUTH_ENABLED switch
  cli.py         flask commands: init-db, dev-tokens, dev-token
  dev_tokens.py  builds demo tokens and writes the tokens file
  checkout.py    the checkout transaction
  carts.py       cart rules and the shared cart-line query
  coupons.py     discount arithmetic, redemption, admin coupon generation
  orders.py, reports.py, catalog.py
  validation.py, db.py, config.py
  errors.py      ApiError and the ErrorCode enum (every error code in one place)
backend/sql/     schema.sql, seed.sql
backend/tests/   test_carts.py, test_checkout.py, test_coupons.py, test_milestones.py, test_admin.py,
                 test_concurrency.py, test_multiprocess.py (shoppers in separate OS processes),
                 test_auth.py, test_pool.py, test_timeouts.py, test_openapi.py, test_error_codes.py,
                 test_config.py, test_startup.py, test_cli.py
openapi.yaml     the API contract
.github/workflows/ci.yml  lint, tests (with Postgres) and the UI build on every push
frontend/src/    App.jsx, Cart.jsx, CouponPicker.jsx, Admin.jsx, UserSelect.jsx,
                 session.js, api.js, tokens.js (generated), ui.test.jsx
```
