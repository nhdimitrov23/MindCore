UPDATE accounts AS account
SET email = demo.current_email
FROM (VALUES
    ('person@dead-air.example', 'person@mind-core.example', 'person'),
    ('specialist@dead-air.example', 'specialist@mind-core.example', 'specialist'),
    ('sponsor@dead-air.example', 'sponsor@mind-core.example', 'sponsor')
) AS demo(previous_email, current_email, role)
WHERE account.email = demo.previous_email
  AND account.role = demo.role;
