ALTER TABLE volunteer_applications
    ALTER COLUMN university DROP NOT NULL,
    ALTER COLUMN study_year DROP NOT NULL,
    ADD COLUMN full_name TEXT CHECK (char_length(full_name) BETWEEN 1 AND 100),
    ADD COLUMN expertise TEXT CHECK (char_length(expertise) BETWEEN 2 AND 120),
    ADD COLUMN background TEXT CHECK (char_length(background) BETWEEN 2 AND 300),
    ADD COLUMN availability TEXT CHECK (availability IN ('weekdays', 'evenings', 'weekends', 'flexible')),
    ADD CONSTRAINT volunteer_application_details CHECK (
        (university IS NOT NULL AND study_year IS NOT NULL
            AND full_name IS NULL AND expertise IS NULL AND background IS NULL AND availability IS NULL)
        OR (full_name IS NOT NULL AND expertise IS NOT NULL AND background IS NOT NULL AND availability IS NOT NULL)
    );
