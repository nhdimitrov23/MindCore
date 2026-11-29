"""Keep pending and approved support tied to the availability of its course."""

OFFER_COURSE_AVAILABLE = """
    NOT EXISTS (
        SELECT 1 FROM participant_support_requests AS unavailable
        WHERE unavailable.promotion_id = p.id AND unavailable.course_unavailable_at IS NOT NULL
    )
"""


def retire_specialist_requests(connection, specialist_id):
    """The caller holds the specialist lock while closing the account."""
    connection.execute(
        """
        UPDATE participant_support_requests AS r SET course_unavailable_at = statement_timestamp()
        FROM session_courses AS c
        WHERE c.id = r.course_id AND c.specialist_id = %s
          AND r.status IN ('pending', 'approved') AND r.course_unavailable_at IS NULL
        """,
        (specialist_id,),
    )
