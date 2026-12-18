# HTTP API

The machine-readable contract is [openapi.yaml](openapi.yaml) (OpenAPI 3.1). A test checks it
against the running API, so it cannot drift from the code. This page is the readable version.

Base path `/api/v1`. A future breaking change would be released as `/api/v2` next to it.
Bodies are JSON. All money is an **integer number of cents**.

## Authentication

Authentication is switched by the server setting `AUTH_ENABLED`. It is **off by default**.

**Off:** no token is needed or checked. The caller is an administrator acting as the user in
the optional `X-User-Id` header (default 1). Carts and orders still belong to that user.
The 401 and 403 errors below do not occur.

**On (`AUTH_ENABLED=true`, which also requires `JWT_SECRET`):** every endpoint needs `Authorization: Bearer <JWT>`, an HS256 JWT with:

| Claim  | Meaning                                              |
|--------|------------------------------------------------------|
| `sub`  | The user id, as a string                             |
| `role` | `customer` or `admin`                                |
| `exp`  | Expiry, required                                     |

- The caller is the token's `sub`. No request carries a user id.
- Customers reach only their own carts and orders; someone else's is reported as 404.
- Everything under `/admin/` also needs `role: admin` in the token.
- There is no login endpoint. The demo tokens are in `frontend/src/tokens.js`, and
  `make token ID=5` prints one.

## Errors

Every error has the same shape. Branch on `code`; `message` is for people.

```json
{"error": {"code": "insufficient_stock", "message": "Not enough inventory.",
           "details": {"items": [{"product_id": 5, "requested": 2, "available": 1}]}}}
```

| Status | `code`                      | Meaning                                                  |
|--------|-----------------------------|----------------------------------------------------------|
| 400    | `validation_error`          | Body is not an object, has missing or unknown fields, or a bad value |
| 401    | `unauthorized`              | Token missing, malformed, wrongly signed, expired or lacking a claim; has `WWW-Authenticate: Bearer` |
| 403    | `forbidden`                 | An admin endpoint was called with a customer token (authentication on) |
| 404    | `user_not_found`, `product_not_found`, `cart_not_found`, `order_not_found` | No such resource |
| 404    | `not_found`                 | No such route (including a malformed UUID, or a path without `/v1`) |
| 405    | `method_not_allowed`        |                                                          |
| 409    | `insufficient_stock`        | `details.items` lists requested and available            |
| 409    | `cart_checked_out`          | Tried to change a checked-out cart                       |
| 409    | `cart_empty`                | Checkout of an empty cart                                |
| 409    | `price_changed`             | `details` has expected and current subtotal              |
| 409    | `coupon_already_redeemed`   |                                                          |
| 409    | `cart_already_checked_out`  | Retry with different parameters; `details.order_id`      |
| 409    | `no_eligible_milestone`     | No milestone reached yet: `details.orders_placed`, `details.next_milestone` |
| 422    | `coupon_invalid`            | Code does not exist                                      |
| 413    | `request_entity_too_large`  | Body over 16 KiB                                         |
| 500    | `internal_error`            | Bug or unexpected failure; the transaction rolled back   |
| 503    | `service_busy`              | No connection within `DB_POOL_TIMEOUT` (10 s), or a lock wait / statement over `DB_LOCK_TIMEOUT_MS` / `DB_STATEMENT_TIMEOUT_MS`; nothing was changed, retry |

## Catalog

### `GET /products` → 200
`{"products": [{"product_id": 1, "name": "Mechanical Keyboard", "unit_price_cents": 8999, "available_quantity": 50}]}`

### `GET /coupons` → 200
Every unused coupon, largest discount first. Anyone may use any of them, once. Listing one
does not reserve it.
`{"coupons": [{"code": "SAVE-9F2C1A7B3D", "percent": 10}]}`

## Carts

All cart endpoints return this **cart** object:

```json
{
  "id": "0b8f…", "user_id": 1, "status": "open", "order_id": null,
  "items": [{"product_id": 2, "name": "Wireless Mouse", "unit_price_cents": 2499,
             "quantity": 2, "line_total_cents": 4998,
             "available_quantity": 100, "sufficient_stock": true}],
  "subtotal_cents": 4998
}
```

A cart is visible only to its owner. Prices are **current** prices. For a checked-out cart, read `order_id` to see what was
actually charged.

| Endpoint | Body | Success | Errors |
|----------|------|---------|--------|
| `POST /carts` | none; the cart belongs to the caller | 201 | 404 `user_not_found` (token for a user that no longer exists) |
| `GET /carts/{cart_id}` | | 200 | 404 |
| `PUT /carts/{cart_id}/items/{product_id}` | `{"quantity": 2}` | 200 | 400, 404 cart or product, 409 `insufficient_stock` / `cart_checked_out` |
| `DELETE /carts/{cart_id}/items/{product_id}` | | 200 | 404 cart, 409 `cart_checked_out` |

`PUT` both adds and updates: it **sets** the quantity, so repeating it is harmless.
`quantity` must be a JSON integer ≥ 1. `DELETE` of an item that is not in the cart succeeds.

## Checkout

### `POST /carts/{cart_id}/checkout`

```json
{"expected_subtotal_cents": 4998, "coupon_code": "SAVE-9F2C1A7B3D"}
```

- `expected_subtotal_cents` (required): the `subtotal_cents` the customer saw, before discount.
- `coupon_code` (optional or `null`): case-insensitive.

| Status | Meaning |
|--------|---------|
| 201 | Order created |
| 200 | This cart was already checked out with the same subtotal and coupon; the original order is returned |
| 400 | `validation_error` |
| 401 | `unauthorized` |
| 404 | `cart_not_found`, also for another user's cart |
| 409 | `cart_empty`, `insufficient_stock`, `price_changed`, `coupon_already_redeemed`, `cart_already_checked_out` |
| 422 | `coupon_invalid` |

A failed checkout changes nothing: no stock is taken, the coupon stays available and the
cart stays open.

**Client retry rule:** on a timeout or 5xx, send the identical request again.

## Orders

### `GET /orders/{order_id}` → 200 | 404

Only the customer who placed the order can read it.

Checkout returns the same object. A customer can read only their own orders.

```json
{
  "id": "5882…", "cart_id": "0b8f…", "user_id": 1, "created_at": "2026-12-16T10:00:00+00:00",
  "coupon_code": "SAVE-9F2C1A7B3D", "coupon_percent": 10,
  "subtotal_cents": 4998, "discount_cents": 500, "total_cents": 4498,
  "items": [{"product_id": 2, "name": "Wireless Mouse", "unit_price_cents": 2499,
             "quantity": 2, "line_total_cents": 4998}]
}
```

## Administration

### `POST /admin/coupons` → 201 | 200 | 403 | 409 `no_eligible_milestone`

Admin role required. No body. Orders never create coupons; only this request does.

- A milestone (every *n*th placed order) has been reached and has no coupon: **201**, a new coupon.
  If several milestones are unrewarded, each call generates the next one.
- Every reached milestone already has its coupon: **200**, the most recent one, with a message.
  Nothing new is made, so repeating the request is safe.
- No milestone has been reached: **409** `no_eligible_milestone`.

```json
{"code": "SAVE-9F2C1A7B3D", "percent": 10, "milestone": 5,
 "message": "Coupon generated for milestone 5."}
```

The coupon is usable once, by anyone.

### `GET /admin/orders` → 200 | 400 | 403

Admin role required. Every placed order, oldest first, each in the same shape as
`GET /orders/{id}`. The figures add up to `/admin/report`. Page with `limit` (1–500, default
100) and `offset` until `offset` reaches `total`.

```json
{"orders": [{"id": "5882…", "user_id": 1, "total_cents": 4498, "…": "…"}],
 "total": 1, "limit": 100, "offset": 0}
```

### `GET /admin/report` → 200 | 403

Admin role required. Read-only; computed from one database snapshot.

```json
{
  "total_orders": 1,
  "gross_revenue_cents": 4998,
  "total_discount_cents": 500,
  "net_revenue_cents": 4498,
  "purchased_by_product": [{"product_id": 2, "name": "Wireless Mouse", "quantity": 2}],
  "inventory": [{"product_id": 2, "name": "Wireless Mouse", "unit_price_cents": 2499, "available_quantity": 98}],
  "coupons": {
    "generated": 2, "available": 1, "redeemed": 1,
    "items": [
      {"code": "SAVE-9F2C1A7B3D", "percent": 10, "milestone": 5, "redeemed_order_id": "5882…", "redeemed_user_id": 1, "redeemed_user_name": "Asha Rao"},
      {"code": "SAVE-3D41B8E7A0", "percent": 10, "milestone": 10, "redeemed_order_id": null, "redeemed_user_id": null, "redeemed_user_name": null}
    ]
  }
}
```

`generated` counts the coupons an administrator generated; each has the `milestone` (order count) that earned it, and `generated = available + redeemed`.
`redeemed_*` identify the order and user that used a coupon.
