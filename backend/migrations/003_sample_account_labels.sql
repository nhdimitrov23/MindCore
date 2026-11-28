UPDATE accounts AS account
SET display_name = names.current_name
FROM (VALUES
    ('person@dead-air.example', 'Демо участник', 'Участник'),
    ('specialist@dead-air.example', 'Демо специалист', 'Специалист'),
    ('sponsor@dead-air.example', 'Демо спонсор', 'Спонсор')
) AS names(email, previous_name, current_name)
WHERE account.email = names.email
  AND account.display_name = names.previous_name;
