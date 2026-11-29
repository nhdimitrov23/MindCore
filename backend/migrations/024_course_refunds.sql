CREATE TABLE course_refunds (
    order_id UUID PRIMARY KEY REFERENCES participant_orders (id),
    admin_id BIGINT NOT NULL REFERENCES accounts (id),
    unused_visits INTEGER NOT NULL CHECK (unused_visits BETWEEN 1 AND 24),
    participant_cents INTEGER NOT NULL CHECK (participant_cents >= 0),
    refunded_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE course_funding_refunds (
    order_id UUID NOT NULL REFERENCES course_refunds (order_id),
    fund_id BIGINT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    PRIMARY KEY (order_id, fund_id),
    FOREIGN KEY (order_id, fund_id) REFERENCES course_funding_entries (order_id, fund_id)
);

CREATE VIEW unused_course_orders AS
SELECT o.id, c.specialist_id, o.charge_cents, o.session_count,
       o.session_count - count(used.id)::integer AS unused_visits
FROM participant_orders AS o
JOIN session_courses AS c ON c.id = o.course_id
LEFT JOIN participant_orders AS used ON used.credit_order_id = o.id
    AND used.status = 'credited' AND used.released_at IS NULL
WHERE o.status = 'credited' AND NOT EXISTS (SELECT 1 FROM course_refunds WHERE order_id = o.id)
GROUP BY o.id, c.specialist_id
HAVING count(used.id) < o.session_count;

CREATE VIEW net_course_funding_entries AS
SELECT e.order_id, e.fund_id, e.amount_cents - COALESCE(r.amount_cents, 0) AS amount_cents
FROM course_funding_entries AS e
LEFT JOIN course_funding_refunds AS r USING (order_id, fund_id);
