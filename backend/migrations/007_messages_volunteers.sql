CREATE TABLE booking_messages (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id BIGINT NOT NULL REFERENCES bookings (id) ON DELETE CASCADE,
    sender_id BIGINT NOT NULL REFERENCES accounts (id),
    body TEXT NOT NULL CHECK (char_length(body) BETWEEN 1 AND 2000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX booking_messages_booking_id_idx ON booking_messages (booking_id, id);

CREATE TABLE volunteer_applications (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id BIGINT NOT NULL UNIQUE REFERENCES accounts (id) ON DELETE CASCADE,
    university TEXT NOT NULL CHECK (char_length(university) BETWEEN 2 AND 120),
    study_year SMALLINT NOT NULL CHECK (study_year BETWEEN 1 AND 6),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
