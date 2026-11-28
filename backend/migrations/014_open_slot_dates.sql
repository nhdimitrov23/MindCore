CREATE INDEX slots_open_start_idx ON slots (starts_at) WHERE cancelled_at IS NULL;
