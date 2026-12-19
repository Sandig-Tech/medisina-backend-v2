import contextlib
import psycopg2
import psycopg2.extras
import config


class NotConfigured(Exception):
    pass


def get_conn():
    if not config.DB_CONFIGURED:
        raise NotConfigured("DATABASE_URL is not set (see .env.example).")
    return psycopg2.connect(config.DATABASE_URL, connect_timeout=5)


@contextlib.contextmanager
def cursor():
    """One connection per request, one transaction per `with` block.

    Commits when the block finishes, rolls back if it raises, and always
    closes the connection (so a failed request can't leak it).
    """
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
