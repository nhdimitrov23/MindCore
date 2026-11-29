ALTER TABLE sponsor_contributions
    ADD COLUMN browser_digest BYTEA CHECK (browser_digest IS NULL OR octet_length(browser_digest) = 32);
