-- Money is stored as integer cents everywhere. The CHECK and UNIQUE constraints
-- are the last line of defence behind the application-level locking.

CREATE TABLE IF NOT EXISTS users (
    id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name  text NOT NULL,
    email text NOT NULL UNIQUE
);

-- Added with ALTER so that databases created before roles existed upgrade in place.
ALTER TABLE users ADD COLUMN IF NOT EXISTS role text NOT NULL DEFAULT 'customer'
    CHECK (role IN ('customer', 'admin'));

CREATE TABLE IF NOT EXISTS products (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        text   NOT NULL UNIQUE,
    price_cents bigint NOT NULL CHECK (price_cents >= 0),
    inventory   integer NOT NULL CHECK (inventory >= 0)
);

CREATE TABLE IF NOT EXISTS carts (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id    bigint NOT NULL REFERENCES users,
    status     text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'checked_out')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS cart_items (
    cart_id    uuid    NOT NULL REFERENCES carts,
    product_id bigint  NOT NULL REFERENCES products,
    quantity   integer NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (cart_id, product_id)
);

-- milestone is the order count that earned the coupon (always set by the API).
CREATE TABLE IF NOT EXISTS coupons (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code       text    NOT NULL UNIQUE,
    percent    integer NOT NULL CHECK (percent BETWEEN 1 AND 100),
    milestone  integer UNIQUE CHECK (milestone > 0),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- A coupon is redeemed if and only if an order references it.
CREATE TABLE IF NOT EXISTS orders (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    cart_id        uuid   NOT NULL UNIQUE REFERENCES carts,
    user_id        bigint NOT NULL REFERENCES users,
    coupon_id      bigint UNIQUE REFERENCES coupons,
    coupon_code    text,
    coupon_percent integer,
    subtotal_cents bigint NOT NULL CHECK (subtotal_cents >= 0),
    discount_cents bigint NOT NULL CHECK (discount_cents >= 0),
    total_cents    bigint NOT NULL CHECK (total_cents >= 0),
    created_at     timestamptz NOT NULL DEFAULT now(),
    CHECK (total_cents = subtotal_cents - discount_cents)
);

-- Serves the admin order list, which pages in this order.
CREATE INDEX IF NOT EXISTS orders_created_at_id_idx ON orders (created_at, id);

-- product_name and unit_price_cents are copies taken at purchase time.
CREATE TABLE IF NOT EXISTS order_items (
    order_id         uuid    NOT NULL REFERENCES orders,
    product_id       bigint  NOT NULL REFERENCES products,
    product_name     text    NOT NULL,
    unit_price_cents bigint  NOT NULL,
    quantity         integer NOT NULL CHECK (quantity > 0),
    line_total_cents bigint  NOT NULL,
    PRIMARY KEY (order_id, product_id),
    CHECK (line_total_cents = unit_price_cents * quantity)
);
