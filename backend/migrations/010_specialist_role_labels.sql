-- Normalize legacy role aliases without modifying an account's approval state.
UPDATE accounts
SET role = 'specialist'
WHERE lower(btrim(role)) IN ('therapist', 'terapevt', 'терапевт');

-- Rename only the old generic display names. Keep specialists' own names.
UPDATE accounts
SET display_name = 'Специалист'
WHERE role = 'specialist'
  AND lower(btrim(display_name)) IN ('therapist', 'terapevt', 'терапевт');
