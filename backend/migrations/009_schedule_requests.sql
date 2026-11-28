CREATE TABLE schedule_requests (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    person_id BIGINT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
    specialist_id BIGINT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
    preferred_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'offered', 'declined', 'expired')),
    offered_slot_id BIGINT REFERENCES slots (id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (person_id <> specialist_id),
    CHECK (preferred_at > created_at),
    CHECK (status = 'offered' OR offered_slot_id IS NULL)
);

CREATE UNIQUE INDEX schedule_requests_pending_pair_idx
    ON schedule_requests (person_id, specialist_id) WHERE status = 'pending';
CREATE INDEX schedule_requests_person_idx ON schedule_requests (person_id, created_at DESC);
CREATE INDEX schedule_requests_specialist_idx ON schedule_requests (specialist_id, created_at DESC);
CREATE INDEX schedule_requests_slot_idx ON schedule_requests (offered_slot_id);
