CREATE TABLE sponsor_contributions (
    id UUID PRIMARY KEY,
    fund_id BIGINT NOT NULL REFERENCES sponsor_funds (id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'credited', 'declined', 'cancelled')
    ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at TIMESTAMPTZ,
    CHECK ((status = 'pending') = (resolved_at IS NULL))
);

CREATE INDEX sponsor_contributions_fund_created_idx
    ON sponsor_contributions (fund_id, created_at DESC, id DESC);
