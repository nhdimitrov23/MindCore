CREATE TABLE matching_requests (
    id UUID PRIMARY KEY,
    owner_id BIGINT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
    topic TEXT NOT NULL CHECK (topic IN ('affordable', 'booking', 'options')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    closed_at TIMESTAMPTZ
);

CREATE INDEX matching_requests_owner_idx ON matching_requests (owner_id);
CREATE UNIQUE INDEX matching_requests_one_open_idx
    ON matching_requests (owner_id) WHERE closed_at IS NULL;

CREATE TABLE matching_offers (
    id UUID PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES matching_requests (id) ON DELETE CASCADE,
    provider_id BIGINT NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
    provider_kind TEXT NOT NULL CHECK (provider_kind IN ('specialist', 'volunteer')),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'declined')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (request_id, provider_id)
);

CREATE INDEX matching_offers_provider_idx ON matching_offers (provider_id);
