CREATE TABLE sponsor_budget_adjustments (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fund_id BIGINT NOT NULL REFERENCES sponsor_funds (id),
    admin_id BIGINT NOT NULL REFERENCES accounts (id),
    delta_cents INTEGER NOT NULL CHECK (delta_cents <> 0),
    balance_after_cents INTEGER NOT NULL CHECK (balance_after_cents >= 0),
    reason TEXT NOT NULL CHECK (char_length(btrim(reason)) BETWEEN 1 AND 300),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX sponsor_budget_adjustments_fund_idx ON sponsor_budget_adjustments (fund_id);
