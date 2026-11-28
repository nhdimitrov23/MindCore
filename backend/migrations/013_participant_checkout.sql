CREATE TABLE session_courses (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    specialist_id BIGINT NOT NULL REFERENCES accounts (id),
    title TEXT NOT NULL CHECK (char_length(btrim(title)) BETWEEN 1 AND 100),
    session_count INTEGER NOT NULL CHECK (session_count BETWEEN 2 AND 24),
    discount_percent INTEGER NOT NULL CHECK (discount_percent BETWEEN 1 AND 99),
    UNIQUE (specialist_id, title)
);

CREATE TABLE checkout_promotions (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code TEXT NOT NULL UNIQUE CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{3,31}$'),
    person_id BIGINT NOT NULL REFERENCES accounts (id),
    kind TEXT NOT NULL CHECK (kind IN ('voucher', 'discount')),
    scope TEXT NOT NULL CHECK (scope IN ('session', 'course', 'both')),
    discount_percent INTEGER NOT NULL CHECK (discount_percent BETWEEN 1 AND 100),
    payer TEXT NOT NULL CHECK (payer IN ('sponsor', 'specialist')),
    specialist_id BIGINT REFERENCES accounts (id),
    active_until TIMESTAMPTZ NOT NULL,
    CHECK (payer <> 'specialist' OR specialist_id IS NOT NULL),
    CHECK ((kind = 'voucher' AND scope = 'session' AND discount_percent = 100 AND payer = 'sponsor')
        OR (kind = 'discount' AND discount_percent < 100))
);

CREATE INDEX checkout_promotions_person_idx ON checkout_promotions (person_id);

CREATE TABLE participant_orders (
    id UUID PRIMARY KEY,
    person_id BIGINT NOT NULL REFERENCES accounts (id),
    slot_id BIGINT REFERENCES slots (id),
    course_id BIGINT REFERENCES session_courses (id),
    credit_order_id UUID REFERENCES participant_orders (id),
    promotion_id BIGINT REFERENCES checkout_promotions (id),
    booking_id BIGINT UNIQUE REFERENCES bookings (id),
    status TEXT NOT NULL CHECK (status IN ('credited', 'declined', 'cancelled')),
    charge_cents INTEGER NOT NULL CHECK (charge_cents >= 0),
    specialist_cents INTEGER NOT NULL CHECK (specialist_cents >= 0),
    session_count INTEGER CHECK (session_count BETWEEN 2 AND 24),
    released_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((slot_id IS NULL) <> (course_id IS NULL)),
    CHECK ((session_count IS NULL) = (course_id IS NULL)),
    CHECK (credit_order_id IS NULL OR (slot_id IS NOT NULL AND promotion_id IS NULL AND charge_cents = 0)),
    CHECK ((booking_id IS NOT NULL) = (slot_id IS NOT NULL AND status = 'credited')),
    CHECK (released_at IS NULL OR booking_id IS NOT NULL)
);

CREATE INDEX participant_orders_person_idx ON participant_orders (person_id, created_at DESC);
CREATE INDEX participant_orders_credit_idx ON participant_orders (credit_order_id);
CREATE UNIQUE INDEX participant_orders_active_promotion_idx
    ON participant_orders (promotion_id)
    WHERE status = 'credited' AND released_at IS NULL;

CREATE TABLE course_funding_entries (
    order_id UUID NOT NULL REFERENCES participant_orders (id),
    fund_id BIGINT NOT NULL REFERENCES sponsor_funds (id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    PRIMARY KEY (order_id, fund_id)
);

CREATE INDEX course_funding_entries_fund_idx ON course_funding_entries (fund_id);
