CREATE TABLE users (
    id uuid PRIMARY KEY,
    email text UNIQUE,
    password_hash text,
    address text,
    city text NOT NULL CHECK (city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune')),
    diet text NOT NULL CHECK (diet IN ('veg', 'jain', 'eggetarian', 'nonveg')),
    allergens text[] NOT NULL,
    budget numeric(10, 2) NOT NULL CHECK (budget >= 0),
    CHECK ((email IS NULL) = (password_hash IS NULL))
);

CREATE TABLE sessions (
    token_hash bytea PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);

CREATE TABLE restaurants (
    id text PRIMARY KEY,
    name text NOT NULL,
    city text NOT NULL,
    cuisine text NOT NULL,
    description text NOT NULL,
    lat double precision NOT NULL,
    lng double precision NOT NULL,
    rating numeric(2, 1) NOT NULL,
    open_hours text NOT NULL,
    is_open boolean NOT NULL,
    price_band integer NOT NULL CHECK (price_band BETWEEN 1 AND 4)
);

CREATE INDEX restaurants_city ON restaurants (city);

CREATE TABLE dishes (
    id text PRIMARY KEY,
    restaurant_id text NOT NULL REFERENCES restaurants(id),
    name text NOT NULL,
    veg_type text NOT NULL CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
    jain_friendly boolean NOT NULL,
    spice_level integer NOT NULL CHECK (spice_level BETWEEN 0 AND 5),
    allergens text[] NOT NULL,
    price integer NOT NULL CHECK (price >= 0),
    prep_minutes integer NOT NULL CHECK (prep_minutes >= 0),
    rating numeric(2, 1) NOT NULL
);

CREATE INDEX dishes_restaurant ON dishes (restaurant_id);
