-- The common fund participates in the existing ledger without a synthetic login.
ALTER TABLE sponsor_funds ALTER COLUMN sponsor_id DROP NOT NULL;
CREATE UNIQUE INDEX sponsor_funds_common_idx ON sponsor_funds ((sponsor_id IS NULL))
    WHERE sponsor_id IS NULL;
INSERT INTO sponsor_funds (sponsor_id, balance_cents) VALUES (NULL, 0);

CREATE TABLE partnership_inquiries (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL CHECK (char_length(name) BETWEEN 1 AND 100),
    email TEXT NOT NULL CHECK (char_length(email) BETWEEN 3 AND 254),
    organization TEXT NOT NULL CHECK (char_length(organization) <= 100),
    interest TEXT NOT NULL CHECK (interest IN ('contribution', 'partnership', 'other')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    handled_at TIMESTAMPTZ
);
