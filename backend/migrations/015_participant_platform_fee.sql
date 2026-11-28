ALTER TABLE participant_orders
    ADD COLUMN platform_fee_cents INTEGER NOT NULL DEFAULT 0
    CHECK (platform_fee_cents BETWEEN 0 AND charge_cents);

-- Voucher checkouts already included a one-euro fee before it had its own column.
UPDATE participant_orders AS o
SET platform_fee_cents = 100
FROM checkout_promotions AS p
WHERE p.id = o.promotion_id AND p.kind = 'voucher' AND o.charge_cents = 100;
