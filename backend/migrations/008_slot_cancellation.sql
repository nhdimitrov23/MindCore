ALTER TABLE slots ADD COLUMN cancelled_at TIMESTAMPTZ;

-- A cancellation may return funds after an administrator has topped up the balance.
ALTER TABLE sponsor_funds ALTER COLUMN balance_cents TYPE BIGINT;
