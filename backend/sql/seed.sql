-- Loaded only into an empty database (see db.init_db); never rewrites existing rows.
INSERT INTO users (name, email, role) VALUES
    ('Asha Rao',   'asha@example.com', 'customer'),
    ('Ben Carter', 'ben@example.com',  'customer'),
    ('Chen Wei',   'chen@example.com', 'customer'),
    ('Dana Silva', 'dana@example.com', 'customer'),
    ('Elif Kaya',  'elif@example.com', 'admin')
ON CONFLICT (email) DO NOTHING;

INSERT INTO products (name, price_cents, inventory) VALUES
    ('Mechanical Keyboard',     8999,  50),
    ('Wireless Mouse',          2499, 100),
    ('USB-C Cable',              999, 500),
    ('27" Monitor',            24999,  20),
    ('Limited Edition Desk Mat', 3495,  3)
ON CONFLICT (name) DO NOTHING;

-- No coupons are seeded: every coupon comes from an administrator's request after a milestone.
