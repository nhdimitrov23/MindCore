CREATE TABLE auth_attempt_limits (
    bucket BYTEA PRIMARY KEY CHECK (octet_length(bucket) = 32),
    attempts INTEGER NOT NULL CHECK (attempts > 0),
    expires_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX auth_attempt_limits_expires_at_idx ON auth_attempt_limits (expires_at);
