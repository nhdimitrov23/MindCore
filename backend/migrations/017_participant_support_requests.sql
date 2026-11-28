ALTER TABLE checkout_promotions
    ADD COLUMN support_budget_cents INTEGER
        CHECK (support_budget_cents IS NULL OR (support_budget_cents > 0 AND draw_week IS NULL));

CREATE TABLE participant_support_requests (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    person_id BIGINT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
    course_id BIGINT REFERENCES session_courses (id),
    budget_cents INTEGER NOT NULL CHECK (budget_cents >= 0),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'declined')),
    submitted_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    reviewed_at TIMESTAMPTZ,
    reviewed_by BIGINT REFERENCES accounts (id),
    promotion_id BIGINT UNIQUE REFERENCES checkout_promotions (id),
    CHECK ((status = 'pending') = (reviewed_at IS NULL)),
    CHECK ((reviewed_at IS NULL) = (reviewed_by IS NULL)),
    CHECK ((status = 'approved') = (promotion_id IS NOT NULL))
);

CREATE UNIQUE INDEX participant_support_requests_pending_person_idx
    ON participant_support_requests (person_id) WHERE status = 'pending';
CREATE INDEX participant_support_requests_person_idx ON participant_support_requests (person_id, id DESC);
