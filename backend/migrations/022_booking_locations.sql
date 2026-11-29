ALTER TABLE bookings
    ADD COLUMN office_city TEXT,
    ADD COLUMN office_address TEXT,
    ADD COLUMN office_directions TEXT;

-- A recorded approval before the booking is evidence of its office at that time.
-- Leave older bookings without an evidenced office unset.
WITH snapshots AS (
    SELECT b.id, r.details
    FROM bookings AS b JOIN slots AS s ON s.id = b.slot_id
    CROSS JOIN LATERAL (
        SELECT details FROM specialist_profile_reviews
        WHERE account_id = s.specialist_id AND status = 'approved' AND reviewed_at <= b.created_at
        ORDER BY reviewed_at DESC, id DESC
        LIMIT 1
    ) AS r
    WHERE s.delivery = 'in_person' AND NULLIF(r.details->>'office_address', '') IS NOT NULL
)
UPDATE bookings AS b SET
    office_city = COALESCE(NULLIF(snapshots.details->>'city', ''), 'Бургас'),
    office_address = snapshots.details->>'office_address',
    office_directions = COALESCE(snapshots.details->>'office_directions', '')
FROM snapshots WHERE snapshots.id = b.id;

CREATE INDEX bookings_person_id_idx ON bookings (person_id);
