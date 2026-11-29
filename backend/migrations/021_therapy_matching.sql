ALTER TABLE matching_requests
    DROP CONSTRAINT matching_requests_topic_check,
    ADD COLUMN description TEXT,
    ADD CONSTRAINT matching_requests_topic_description_check CHECK (
        (topic IN ('affordable', 'booking', 'options') AND description IS NULL)
        OR (
            topic IN (
                'depression', 'anxiety', 'stress', 'trauma', 'abuse', 'addiction', 'grief',
                'relationships', 'self_esteem', 'eating', 'sleep', 'life_changes', 'other'
            )
            AND (
                (closed_at IS NOT NULL AND description IS NULL)
                OR (description IS NOT NULL AND char_length(btrim(description)) BETWEEN 1 AND 1000)
            )
        )
    );
