# Tradeoffs

What each choice costs. The reasoning is in [DECISIONS.md](DECISIONS.md).

| We chose | We gained | We gave up | Revisit when |
|----------|-----------|------------|--------------|
| Row locks held for the whole checkout | Simple, predictable correctness | Throughput on popular products: those checkouts run one at a time | Lock waits show up in latency |
| Coupons generated only by an administrator | Exactly what the brief describes; checkout never waits on coupon logic | Customers are not shown a reward at checkout; an admin must act | The store wants instant rewards |
| Repeat generation returns the existing coupon | Safe retries; no duplicate coupon | A client cannot tell "already done" from "done now" except by the 200 versus 201 | A client needs a hard error |
| Coupons usable by anyone | One simple rule | A coupon cannot be reserved for one customer | Coupons need an owner |
| No stock reservation | No expiry jobs; abandoned carts block nothing | A shopper can lose the last item between cart and checkout | Sell-outs become common, or payment takes time |
| All-or-nothing checkout | The customer gets what they confirmed | One short line fails the whole cart | Partial shipment is a business option |
| Cart as idempotency key | No key storage or expiry | Only checkout is covered this way | Other non-repeatable operations appear |
| Derived redemption | Cannot disagree with orders | Single-use coupons only | Coupons need multiple uses |
| Authentication switchable, off by default | The API can be exercised with no token; security is there when wanted | A deployment that forgets `AUTH_ENABLED=true` is open to everyone (a warning is logged at start); turning it on needs a real secret | Before any real use |
| Stateless JWT with the role inside | No lookup per request; works across instances | No revocation, and role changes wait for expiry | Real users sign in, or tokens must be revocable |
| Demo tokens hardcoded in the UI | The pages need no login flow to show roles | Anyone with the UI has those tokens | Never in production |
| Path versioning (`/api/v1`) | Old clients keep working through a change | A second route set to maintain during a migration | The first breaking change |
| PostgreSQL | Transactions, row locks and constraints | A server to run, unlike SQLite or memory | Not expected |
| No Redis | One source of truth; no invalidation | Every read hits Postgres | Catalog reads dominate load |
| No ORM | Visible locking, few dependencies | Hand-written SQL | The schema grows considerably |
| Seed only into an empty database | A restart can never overwrite data | The seed cannot repair or top up a database that already has rows; use `make reset` | Demo data must be refreshed often |
| `schema.sql` with `IF NOT EXISTS` | No migration tool | Every later change to a table needs a hand-written, repeatable `ALTER` | Before the schema changes often |
| Multi-process test uses `spawn` and a barrier | Real separate pools, like gunicorn workers | Slower to start, and timing is not controlled | A race that needs a precise interleaving |
| Lock and statement timeouts (5 s, 15 s) | A stuck transaction cannot queue checkouts forever | A legitimately slow statement is cancelled; the client sees 503 and retries | Bulk jobs or large reports run on the same connections |
| Threaded gunicorn workers | Ordinary blocking code | Concurrency bounded by workers × threads | Many slow connections |
| React without router or state library | Small and readable | State is lost on reload, including the cart id | The UI becomes a product |
| Real Postgres in tests | Tests exercise real locking | Tests need a running database | Not expected |

## Why no Redis

Nothing here needs it. Stock, coupons and idempotency must be decided inside the database
transaction, and a Redis lock or cache would add a second source of truth that can disagree
with it. The read load of this application does not justify caching.

## Known limitations

- Reads (`GET` routes) run in a read-only snapshot, so each response is one consistent view. A
  view can still be stale a moment later, so checkout revalidates stock and price under locks.
- A checked-out cart is shown at current prices. The order holds the charged prices.
- With authentication off (the default), everyone is an administrator and can read every
  order. With it on, the demo tokens are public (they are in the UI source), last ten years,
  and the Makefile signs them with a public demo secret, so anyone can act as any seeded user.
  The application itself has no built-in secret and will not start with authentication on
  unless `JWT_SECRET` is set. Set your own and issue real tokens before any real use.
- With authentication on, a user who is not the owner gets 404 for carts and orders, so the API
  does not confirm they exist. Administrators can list every order but cannot change one.
- Every unused coupon is visible to every caller through `GET /coupons`.
- `GET /admin/orders` reads the whole table in pages; a report over millions of orders would
  need summaries instead.
- No lock or statement timeout: a stalled transaction would make others wait.
