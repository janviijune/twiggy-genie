ALTER TABLE users
    ADD COLUMN delivery_lat double precision,
    ADD COLUMN delivery_lng double precision,
    ADD COLUMN cart_version bigint NOT NULL DEFAULT 0,
    ADD CONSTRAINT valid_delivery_coordinates CHECK (
        (delivery_lat IS NULL AND delivery_lng IS NULL) OR
        (delivery_lat IS NOT NULL AND delivery_lng IS NOT NULL AND
         delivery_lat BETWEEN -90 AND 90 AND delivery_lng BETWEEN -180 AND 180)
    );

CREATE TABLE cart_lines (
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dish_id text NOT NULL REFERENCES dishes(id),
    quantity integer NOT NULL CHECK (quantity BETWEEN 1 AND 99),
    PRIMARY KEY (user_id, dish_id)
);

CREATE TABLE order_previews (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cart_version bigint NOT NULL,
    snapshot jsonb NOT NULL,
    expires_at timestamptz NOT NULL,
    used_at timestamptz
);

CREATE TABLE orders (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    snapshot jsonb NOT NULL,
    placed_at timestamptz NOT NULL,
    cancelled_at timestamptz
);
