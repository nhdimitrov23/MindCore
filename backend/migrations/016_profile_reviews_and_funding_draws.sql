ALTER TABLE account_profiles
    ADD COLUMN delivery TEXT NOT NULL DEFAULT 'in_person'
        CHECK (delivery IN ('in_person', 'online', 'both')),
    ADD COLUMN office_directions TEXT NOT NULL DEFAULT '';

ALTER TABLE slots
    ADD COLUMN delivery TEXT NOT NULL DEFAULT 'in_person' CHECK (delivery IN ('in_person', 'online'));

CREATE TABLE specialist_profile_reviews (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id BIGINT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
    details JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'superseded')),
    submitted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_at TIMESTAMPTZ,
    reviewer_id BIGINT REFERENCES accounts (id) ON DELETE SET NULL
);

CREATE INDEX specialist_profile_reviews_account_idx ON specialist_profile_reviews (account_id, id DESC);
CREATE UNIQUE INDEX specialist_profile_reviews_pending_idx
    ON specialist_profile_reviews (account_id) WHERE status = 'pending';

INSERT INTO specialist_profile_reviews (account_id, details)
SELECT a.id, jsonb_build_object(
    'display_name', a.display_name, 'city', p.city, 'office_address', p.office_address,
    'office_directions', '', 'qualification', p.qualification, 'delivery', 'in_person',
    'latitude', p.latitude::text, 'longitude', p.longitude::text)
FROM accounts AS a JOIN account_profiles AS p ON p.account_id = a.id
WHERE a.role = 'specialist' AND a.status = 'pending' AND p.qualification <> '';

ALTER TABLE volunteer_applications ADD COLUMN listed BOOLEAN NOT NULL DEFAULT false;

CREATE TABLE funding_draws (
    week_start DATE PRIMARY KEY CHECK (extract(isodow FROM week_start) = 1),
    completed_at TIMESTAMPTZ
);

CREATE TABLE funding_draw_entries (
    week_start DATE NOT NULL REFERENCES funding_draws (week_start),
    person_id BIGINT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
    PRIMARY KEY (week_start, person_id)
);

ALTER TABLE checkout_promotions
    ADD COLUMN draw_week DATE REFERENCES funding_draws (week_start),
    ADD COLUMN draw_budget_cents INTEGER CHECK (draw_budget_cents > 0),
    ADD CHECK ((draw_week IS NULL) = (draw_budget_cents IS NULL));

CREATE UNIQUE INDEX checkout_promotions_draw_kind_idx
    ON checkout_promotions (draw_week, kind) WHERE draw_week IS NOT NULL;
