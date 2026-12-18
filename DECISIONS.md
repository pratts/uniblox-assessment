# Decisions

## System invariants

| # | Invariant | Enforced by |
|---|-----------|-------------|
| 1 | Inventory never goes below zero or is sold twice | Product row locks in `carts.lines`; `CHECK (inventory >= 0)` |
| 2 | A cart produces at most one order | Cart row lock in `checkout.checkout`; `UNIQUE (orders.cart_id)` |
| 3 | A coupon is redeemed at most once | Coupon row lock in `coupons.lock_redeemable`; `UNIQUE (orders.coupon_id)` |
| 4 | A failed checkout consumes nothing | One transaction; redemption *is* the order row |
| 5 | At most one coupon per milestone, only after it is reached, and only an administrator generates it | Advisory lock in `coupons.generate`; `UNIQUE (coupons.milestone)`; admin blueprint |
| 6 | `total = subtotal - discount >= 0` | Integer arithmetic; `CHECK` constraints |
| 7 | An order explains itself forever | Name, price, coupon code and percent copied onto the order |
| 8 | A checked-out cart never changes | Every cart write locks the cart and checks its status |
| 9 | The customer is never charged a subtotal they did not see | `expected_subtotal_cents` |
| 10 | With authentication on, only a holder of a valid token acts; only an admin token reaches admin APIs; a user reaches only their own carts and orders | `auth.authenticate`, `auth.require_admin` as blueprint hooks; owner filter in `carts.find`, `orders.get_owned` |

## Transaction, concurrency and idempotency strategy

- **One request, one transaction, one pooled connection.** `with transaction() as conn`
  commits on success, rolls back on any exception and returns the connection either way.
- **Isolation:** `READ COMMITTED` with explicit row locks. Each statement after a lock is
  granted sees what the previous holder committed.
- **Lock order:** cart → products by ascending id → coupon. A consistent order prevents
  deadlocks between checkouts that share products.
- **Idempotency:** the cart id is the key. A repeat with the same subtotal and coupon
  returns the stored order with 200; a different request gets 409 with the order id.
- **Concurrent retries:** later ones wait on the cart lock, then take the replay path.
- **Failures are not remembered.** A retry after a 409 is evaluated afresh.
- **Coupon generation:** a transaction-scoped advisory lock lets one generator run at a time, so
  two administrator requests cannot pick the same milestone. Checkout does not touch it.

## Ambiguities and chosen semantics

| Question | Choice |
|----------|--------|
| Does adding to a cart reserve stock? | No. Stock is only checked, and is taken at checkout. |
| Stock drops after an item was added | The cart shows `sufficient_stock: false`; checkout fails as a whole. No partial orders. |
| Price changes after an item was added | The cart shows the current price; checkout fails with `price_changed` if it differs from what the client confirmed. |
| Is "add item" an increment? | No, it sets the quantity, so a retried request cannot double it. |
| "5 users" in the seed requirement | Carts belong to the user in the token. Four are customers and one (Elif Kaya) is an administrator. |
| "Existing coupons" in the seed requirement | None are seeded. Earlier versions seeded two promotions (`WELCOME10`, `FESTIVE25`); they were removed so that every coupon traces to a milestone and the report's `generated` figure reconciles with the order count. |
| What does "generated" mean in the report? | The coupons an administrator generated, each with the milestone (order count) that earned it. `generated = available + redeemed`, and `generated` can never exceed the orders placed divided by *n*. |
| Who can use a coupon? | Anyone, once. No expiry, one per order, applied to the whole subtotal. |
| Do discounted orders count toward *n*? | Yes, every successful order counts. |
| If *n* is changed after coupons exist, which milestone is next? | The smallest multiple of the current *n*, up to the orders placed, that has no coupon, so nothing already reached is skipped. A coupon from an earlier *n* keeps its milestone. |
| Who generates a coupon? | Only an administrator. Placing orders makes a milestone eligible; it does not create anything (see Decision 8). |
| Milestones reached without a coupon | None are lost: each administrator request generates the oldest missing one. |
| An administrator asks again after the milestone's coupon exists | The existing coupon is returned with a message and status 200; nothing new is made. If no milestone has been reached there is nothing to return, so 409. |
| *n* or *x* changes | Issued coupons keep their percent. The next milestone is the first multiple of the new *n* above the highest one already rewarded. |
| What does starting the server do to existing data? | It creates missing tables and, only in an empty database, loads the seed data. It never changes existing rows, so a restart cannot undo a role change, restore stock or bring back anything removed. |
| Payment | A successful checkout counts as paid. No fake gateway: see Decision 6. |

## Money and rounding

- Integer cents in the database, the code and the API. No floats in backend money arithmetic.
  The UI divides by 100 only to display.
- Discount = `(subtotal * percent + 50) // 100`: round half up, once, on the order subtotal
  rather than per line, so there is no accumulated rounding drift.
- `percent` is 1–100, so the discount cannot exceed the subtotal.
- A single currency is assumed.

## Error model

- One JSON envelope with a stable `code`, a readable `message` and structured `details`,
  including for framework errors such as 404 and 405.
- 400 malformed request; 401 no valid token; 403 wrong role; 404 unknown resource; 409 valid
  request that conflicts with current state; 422 unknown coupon code; 503 retry later.
- A cart or order that belongs to another user is reported as not found (404).
- A repeated administrator request is not an error: it returns the existing coupon with 200.
- Unknown request fields are rejected, so a misspelt `coupon_code` cannot silently lose a discount.

---

## Decision 1: Pessimistic row locks for checkout

**Context:** Concurrent checkouts must not oversell or double-spend a coupon.

**Options considered:** (a) `SELECT … FOR UPDATE` row locks; (b) `SERIALIZABLE` with retries;
(c) optimistic conditional updates (`UPDATE … WHERE inventory >= q`); (d) in-process locks.

**Choice:** (a).

**Why:** Behaviour is explicit and testable, and needs no retry loop. (d) breaks with a
second process. (c) is good for stock alone, but checkout also has to validate price and
coupon, and report which lines are short.

**Consequences:** Checkouts of the same product queue behind each other. Order lines and stock
updates are each one set-based statement, so the locks are held for a fixed number of
queries whatever the cart size. Lock order is now a
rule every new write path must follow.

## Decision 2: The cart is the idempotency key

**Context:** A client that times out must be able to retry safely.

**Options considered:** (a) An `Idempotency-Key` header with a table of stored responses;
(b) use the cart, which by the business rules can be checked out only once.

**Choice:** (b).

**Why:** `UNIQUE (orders.cart_id)` already gives the guarantee. The two request parameters
are recoverable from the order, so a mismatched retry is detectable with no extra storage.

**Consequences:** Nothing to expire or clean up. Other non-idempotent operations would need
(a). Retrying `POST /carts` creates an extra empty cart, which is harmless.

## Decision 3: Coupon redemption is derived from orders

**Context:** A coupon must not be lost by a failed checkout or used twice.

**Options considered:** (a) A `status` or `redeemed_at` column on the coupon; (b) a separate
redemption table; (c) a unique `coupon_id` on the order.

**Choice:** (c).

**Why:** One fact in one place. A coupon cannot be marked used without an order, so there is
no compensation logic and the report cannot disagree with the orders.

**Consequences:** Multi-use coupons would need (b).

## Decision 4: Confirm the price with `expected_subtotal_cents`

**Context:** Prices and cart contents can change between viewing and checking out.

**Options considered:** (a) Charge the current price silently; (b) honour the price at the
time of adding; (c) snapshot prices and require an explicit "accept" step; (d) the client
sends the subtotal it saw.

**Choice:** (d).

**Why:** It covers price changes and edits from another tab with one field and no new state.
(b) lets old carts hold old prices indefinitely.

**Consequences:** Clients must send the field. It compares totals, not lines: two price
changes that exactly cancel out would pass.

## Decision 5: Plain SQL, no ORM or repository layer

**Context:** Correctness depends on exactly which rows are locked, in which order.

**Options considered:** SQLAlchemy ORM; SQLAlchemy Core; psycopg with SQL in small
domain modules.

**Choice:** psycopg 3 and `psycopg_pool`.

**Why:** The locks are visible where they matter, and the schema is seven tables. A repository
layer would only forward calls.

**Consequences:** No automatic migrations or mapping. SQL and rules share modules, so
swapping databases means editing them.

## Decision 6: No payment abstraction

**Context:** The brief allows treating checkout as payment success, or faking a gateway.

**Options considered:** A `PaymentGateway` interface with an always-succeeds fake; none.

**Choice:** None.

**Why:** A real gateway cannot be called inside this transaction: it is slow, it holds row
locks, and a charge cannot be rolled back. It needs pending orders, stock reservations and
reconciliation. A fake would hide that and suggest the design is ready for it.

**Consequences:** Adding payments changes the order state machine (see below).

## Decision 7: Compute the report on demand

**Context:** The report must reconcile with orders and not mutate state.

**Options considered:** Counters updated at checkout; a Redis cache; aggregate queries in a
`REPEATABLE READ, READ ONLY` transaction.

**Choice:** Aggregate queries.

**Why:** It cannot drift, all figures come from one snapshot, and Postgres rejects writes.

**Consequences:** Cost grows with order history. `GET /admin/orders` lists every order, and a
test pages through it and checks that the report's orders, gross, discounts, net and quantities
per product equal the sums over those orders, and that each redeemed coupon matches the order
that used it. Every `GET` route runs in a snapshot transaction (`transaction(snapshot=True)`), so a
response never mixes states, and the database rejects any write made by a read.

---

## Decision 8: Coupons are generated only by an administrator, and repeating is safe

**Context:** The brief says an administrator can request generation, and that a coupon is
generated only if the milestone has been reached and none exists for it. It does not say that
placing an order creates one.

**Options considered:** (a) An order that reaches the milestone issues the coupon inside its
own checkout; (b) only the administrator request generates, and a repeat is an error; (c) only
the administrator request generates, and a repeat returns the existing coupon.

**Choice:** (c). Version (a) was built first, then removed.

**Why:** (a) is an extension the brief does not ask for. It made the administrator endpoint
nearly useless, forced every checkout through one lock to count orders, and led to coupons
tied to whoever placed the order. (c) follows the brief: the order count only makes a milestone
eligible. Returning the existing coupon, not an error, lets an administrator retry after a
timeout without harm.

**Consequences:** A customer is not shown a reward at checkout; an administrator generates it
and it can be used by anyone. Checkouts no longer queue on a counter. The cost is that a client
cannot tell a repeat from a first call except by the status (200 versus 201) and the message.
A hard failure on repeat would be easy to add if a caller needs it.

## Decision 9: Authentication is a switch, off by default

**Context:** Authentication and roles are not required by the brief, but a restricted admin
area is worth demonstrating. A grader's script will probably send no token.

**Options considered:** (a) Always on; (b) remove authentication; (c) a setting,
`AUTH_ENABLED`, with the default off.

**Choice:** (c). When off, every caller is an administrator acting as the user in an optional
`X-User-Id` header (default 1). When on, JWTs are required and roles are checked (Decision 10).

**Why:** (a) makes every call without a token fail with 401. (b) would also remove owner-only
carts and orders, which need to know the caller. The switch is one branch in
`auth.authenticate`, and the same ownership code serves both modes because the identity is
produced in one place.

**Consequences:** In the default mode there is no security at all, and the server logs a warning
at start. Turning it on requires `JWT_SECRET` (at least 32 characters): the application has no
built-in secret and refuses to start without one, so authentication cannot be on with a key
anyone could guess. The Makefile supplies a public demo value for local use only. Both modes are
tested, and the OpenAPI document describes the token mode and notes the switch.

## Decision 10: Stateless JWT with the role inside it

**Context:** Admin operations must be restricted, and customers must not reach each other's
data. The brief does not require authentication; this adds the smallest real version.

**Options considered:** (a) Trust a `user_id` in the request; (b) server-side sessions with a
login endpoint; (c) signed JWTs carrying the user id and role, validated on every request.

**Choice:** (c), HS256, checked by a library (PyJWT) with the algorithm fixed in code. Demo
tokens are generated for the seeded users and hardcoded in the UI; there is no login endpoint.

**Why:** The caller is identified from the token, so no endpoint takes a user id. The role
claim is read from the token alone: the admin check needs no database call, and every
instance validates the same way. Fixing the algorithm rules out `alg: none` and algorithm
confusion. A library is used because signature handling is the one thing not to write by hand.

**Consequences:** These checks apply when `AUTH_ENABLED=true`. A role change takes effect only when the token expires, and tokens cannot
be revoked. The demo tokens last ten years and are public, which is acceptable only because
this is a demo. Admin routes live in their own blueprint whose hooks check the role, so a
new admin route is protected without anyone remembering to add a check. A real deployment
needs a login and refresh flow, short expiry and a secret from a secrets manager.

## Decision 11: Version the API in the path

**Context:** The contract will change; existing clients should not break when it does.

**Options considered:** A `/api/v1` path prefix; an `Accept` header version; no version.

**Choice:** `/api/v1`, defined in one constant (`routes.API_PREFIX`).

**Why:** It is visible in logs and curl, and testable without header handling.

**Consequences:** A breaking change adds a new blueprint under `/api/v2` and the old one
remains until clients move. Unversioned `/api/...` paths return 404.

## Implemented and deferred

**Implemented:** all endpoints in the brief under `/api/v1`, JWT authentication with customer
and admin roles behind a switch, owner-only carts and orders, admin-generated coupons, an
admin order list, seed data, tests for concurrency (threads, and separate processes with their own
pools), the connection pool, failures, authorization and the OpenAPI contract, lint and CI, and a
small UI with a shop page and an admin page.

**Deferred:** a login endpoint, token refresh and revocation, key rotation, and a real
user-management flow (tokens are generated for the seeded users); real payments; cart expiry; order
cancellation and refunds; coupon expiry; product administration; pagination of the
report's coupon list; schema migrations; rate limiting; metrics, request ids and structured
logs; production hosting (TLS, secrets, containers for the app); broader UI tests (five exist).

## Multiple instances and production scale

Several instances against one Postgres are already correct, because all coordination is in
the database. Token checks are stateless, so instances only need the same `JWT_SECRET`. The default run uses two worker processes. To go further:

1. Size `DB_POOL_MAX × workers × instances` below `max_connections`, or add PgBouncer.
2. `lock_timeout` and `statement_timeout` are set on every connection (`DB_LOCK_TIMEOUT_MS`, `DB_STATEMENT_TIMEOUT_MS`); a timeout rolls back and answers 503. Tune them to the slowest legitimate checkout.
3. Add migrations (Alembic or similar). Schema changes so far are repeatable `ALTER`s in `schema.sql`.
4. With payments: create a `pending` order and reserve stock in one short transaction, call
   the gateway outside it with its own idempotency key, then confirm or release. Use an
   outbox and a reconciliation job.
5. For hot products, reserve with conditional updates or split stock into buckets.
6. Move reporting to a read replica or incrementally maintained summaries.
7. Cache the product list (this is where Redis might earn its place), never the stock check.

## Use of AI

I used Claude (Claude Code) as an agent: it wrote the code, tests and documents, and I planned,
reviewed, tested and redirected it over a series of sessions. I did not keep transcripts in the
repo. Below, "I" is me and "the AI" is Claude, so it is clear which corrections came from my
review and which findings the AI made on its own.

### Where I corrected, rejected or redirected the AI's output

1. **Coupon semantics: I rejected output the AI had built faithfully.** The AI's first version
   had only administrator-generated coupons. I then asked for the coupon to be generated
   during the *n*th checkout and shown to the customer, and then for earned coupons to be
   private to their owner. The AI implemented both without objecting, but neither matches the
   brief ("an administrator can request coupon generation"). I asked it to validate the build
   against the brief, saw the divergence in its report, and decided to go back: coupons are
   generated only by an administrator, usable by anyone once, and a repeat request returns the
   existing coupon with a message. All the issuing and ownership code was removed (Decision 8).
   The AI follows each instruction; weighing it against the brief was my job.
2. **A suspected leak that was not one.** I saw what looked like Ben viewing Asha's coupon. The
   AI could not reproduce it, and when I checked the coupon I had seen it was Ben's own. I had
   been running an older build. Per-user coupons were removed later anyway.
3. **Authentication: I asked for it, then limited it.** The first version had callers send a
   `user_id` and left admin endpoints open. I asked for `/api/v1` versioning, JWTs carrying the
   user and role, admin checks in the API, hardcoded demo tokens in the UI, and one administrator
   with "access / no access" shown in the UI (Decisions 10, 11). Then I asked for a switch,
   off by default, or removal if it made the code too complex. After the AI's analysis I chose
   the switch (Decision 9).
4. **UI gaps I pointed out.** The admin section was part of the shop page, so I asked for a
   separate `/admin` URL. The coupon list appeared only when the cart had items, which left no
   place to see coupons with an empty cart, so it moved to a box that is always visible. I also
   asked for the user's name in the admin table beside each used coupon.
5. **Checkout wrote one query per cart line.** I asked for batching, and order lines and stock
   updates are now one statement each over arrays of values.
6. **The report could not be reconciled through the API.** Orders were owner-only and no list
   existed. After checking against the brief I asked for an administrator order list with a test
   that reconciles it with the report, and for a test of the connection pool's available count.
7. **Seeded promotions.** The AI had seeded two promotional coupons, which made the report's
   `generated` figure disagree with the order count. I asked for them to be removed, so every
   coupon now comes from a milestone. Its tests had relied on them, so the test fixture adds two
   coupons and a test asserts that the shipped seed has none.
8. **The brief itself.** The AI had not committed the assignment text. I asked for it.
9. **Choosing and limiting.** I asked the AI to review its own code and report fixes by
   severity. I chose which to do and in what order: no re-seeding on restart, no built-in JWT
   secret, one route decorator, then snapshot reads, one error-code list, the CLI move, lock
   timeouts, `product_id` naming, and a test for a NUL character in a coupon code. I capped the
   UI tests at five.
10. **History.** The first commit history followed the layers of the code. I asked for it to be
    rewritten as 17 GitHub issues with short commits, one set per issue.

### What the AI checked on its own

These were not requests from me; I reviewed the results.

- To check that tests can fail, it broke each guard in a copy of the code and reran them,
  repeating the concurrency ones five times: the cart, product and coupon locks, the lock
  order, the generation lock, the owner filters, the admin hook, the token, signature, expiry
  and algorithm checks, the authentication switch, a leaked database connection, and the order
  list's paging. One break was missed at first (an order list that dropped its last row,
  because the test paged two at a time), so it strengthened the test and reran the break. An
  earlier break made no difference because it used the wrong PyJWT option; it redid it rather
  than counting it as a pass.
- The error-code test (one `ErrorCode` enum, compared with `openapi.yaml` and the `API.md`
  table) found two codes the AI had added that nothing can return, and an apostrophe in a
  fallback code.
- Its own review found that the next milestone was computed as the highest generated plus *n*,
  which skips milestones if *n* is lowered later. It fixed that, with a test that lowers *n*
  from 5 to 3.
- Its UI tests passed on the first run, so it broke the UI nine ways in a copy to show the tests
  can fail; all nine were caught.
- One test first passed without the coupon lock because every cart held the same product, whose
  row lock serialised the checkouts. It changed the carts to use different products so only the
  coupon lock was tested.
- For the start-up and routing changes it broke the seed-once rule, the secret checks, the
  snapshot setting and the decorator in a copy. One break (making the seed file overwrite roles)
  changes nothing observable, because the seed now runs only in an empty database, so it was
  left as an equivalent change.
- It ran 200 concurrent shoppers against two gunicorn workers and checked stock, order and
  coupon totals, on the first version of checkout.
- It wrote the OpenAPI document and a contract test that validates the spec, compares it with
  the Flask routes, checks real responses against the schemas, and fails if a documented status
  is never returned. It then edited the spec in a copy (an extra field, a rename, a wrong
  status, an unlisted route, a changed type) and confirmed each edit fails the test.
- It tested each UI change in a headless browser against a copy of the app on other ports, with
  authentication both off and on.

## With another two hours

1. Request ids and structured logs for each checkout outcome.
2. Migrations (schema changes are currently edits to `schema.sql` plus `make reset`).
3. A login and token-refresh flow with short-lived tokens and a secret held outside the code, authentication on by default for real deployments, then audit logging of admin actions.

## Time spent

About 4 hours, worked in chunks: planning, reviewing and discussing the design with the AI,
and testing. This includes review time. The AI wrote the code and documents, so these hours are
my planning, review and testing.
