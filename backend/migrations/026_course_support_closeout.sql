ALTER TABLE participant_support_requests
    ADD COLUMN course_unavailable_at TIMESTAMPTZ
        CHECK (course_unavailable_at IS NULL OR course_id IS NOT NULL);

UPDATE participant_support_requests AS r
SET course_unavailable_at = statement_timestamp()
FROM session_courses AS c JOIN accounts AS a ON a.id = c.specialist_id
LEFT JOIN account_profiles AS p ON p.account_id = a.id
WHERE r.course_id = c.id AND r.status IN ('pending', 'approved')
  AND (
      a.role <> 'specialist' OR a.status <> 'active'
      OR regexp_replace(lower(btrim(coalesce(p.city, ''))), '^(гр[.]|град)[[:space:]]*', '')
         NOT IN ('', 'бургас', 'burgas', 'bourgas')
  );

DROP INDEX participant_support_requests_pending_person_idx;
CREATE UNIQUE INDEX participant_support_requests_pending_person_idx
    ON participant_support_requests (person_id)
    WHERE status = 'pending' AND course_unavailable_at IS NULL;

CREATE OR REPLACE VIEW unused_course_orders AS
SELECT o.id, c.specialist_id, o.charge_cents, o.session_count,
       o.session_count - count(used.id)::integer AS unused_visits,
       o.person_id, COALESCE(sum(used.specialist_cents), 0) AS paid_to_specialist
FROM participant_orders AS o
JOIN session_courses AS c ON c.id = o.course_id
LEFT JOIN participant_orders AS used ON used.credit_order_id = o.id
    AND used.status = 'credited' AND used.released_at IS NULL
WHERE o.status = 'credited' AND NOT EXISTS (SELECT 1 FROM course_refunds WHERE order_id = o.id)
GROUP BY o.id, c.specialist_id
HAVING count(used.id) < o.session_count;
