CREATE TABLE accounts (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email TEXT NOT NULL UNIQUE CHECK (email = lower(email)),
    display_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('person', 'specialist', 'sponsor')),
    password_hash TEXT NOT NULL
);

CREATE TABLE slots (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    specialist_id BIGINT NOT NULL REFERENCES accounts (id),
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NOT NULL CHECK (ends_at > starts_at),
    kind TEXT NOT NULL CHECK (kind IN ('standard', 'reduced', 'sponsored', 'specialist_donated'))
);

CREATE TABLE bookings (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slot_id BIGINT NOT NULL UNIQUE REFERENCES slots (id),
    person_id BIGINT NOT NULL REFERENCES accounts (id),
    person_charge_cents INTEGER NOT NULL CHECK (person_charge_cents >= 0),
    specialist_payment_cents INTEGER NOT NULL CHECK (specialist_payment_cents >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE sponsor_funds (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sponsor_id BIGINT NOT NULL UNIQUE REFERENCES accounts (id),
    balance_cents INTEGER NOT NULL CHECK (balance_cents >= 0)
);

CREATE TABLE funding_entries (
    booking_id BIGINT PRIMARY KEY REFERENCES bookings (id),
    fund_id BIGINT NOT NULL REFERENCES sponsor_funds (id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0)
);
