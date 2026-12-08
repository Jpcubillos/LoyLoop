"""Aligned, bounded rate windows shared by all PostgreSQL API workers."""


def rate_window(now, duration):
    start = (now // duration) * duration
    return start, start + duration - now


def take_slot(connection, key, start, expires, limit):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO public.api_rate_windows (bucket, window_start, expires_at, hits)
            VALUES (%s, %s, %s, 1)
            ON CONFLICT (bucket, window_start) DO UPDATE
            SET hits = api_rate_windows.hits + 1
            WHERE api_rate_windows.hits < %s
            RETURNING hits
            """,
            [key, start, expires, limit],
        )
        return cursor.fetchone() is not None
