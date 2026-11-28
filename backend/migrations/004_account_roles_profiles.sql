ALTER TABLE accounts
    DROP CONSTRAINT accounts_role_check,
    ADD CONSTRAINT accounts_role_check CHECK (role IN ('person', 'specialist', 'sponsor', 'admin')),
    ADD COLUMN status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'pending', 'disabled'));

CREATE TABLE account_profiles (
    account_id BIGINT PRIMARY KEY REFERENCES accounts (id) ON DELETE CASCADE,
    city TEXT NOT NULL DEFAULT '',
    office_address TEXT NOT NULL DEFAULT '',
    latitude NUMERIC(8, 5) CHECK (latitude BETWEEN -90 AND 90),
    longitude NUMERIC(8, 5) CHECK (longitude BETWEEN -180 AND 180),
    qualification TEXT NOT NULL DEFAULT '',
    CHECK ((latitude IS NULL) = (longitude IS NULL))
);
