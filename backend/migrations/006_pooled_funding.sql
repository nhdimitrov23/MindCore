ALTER TABLE funding_entries
    DROP CONSTRAINT funding_entries_pkey,
    ADD PRIMARY KEY (booking_id, fund_id);

CREATE INDEX funding_entries_fund_id_idx ON funding_entries (fund_id);
