import psycopg2
import requests
from functools import wraps
from bottle import request
import config
import db
from log import log
from responses import fail

ROLES = ("customer", "pharmacist", "driver", "admin")


def _supabase_user(token):
    """Ask Supabase Auth who owns this access token (works for any JWT signing setup)."""
    r = requests.get(
        f"{config.SUPABASE_URL}/auth/v1/user",
        headers={"Authorization": f"Bearer {token}", "apikey": config.SUPABASE_ANON_KEY},
        timeout=5,
    )
    if r.status_code == 200:
        return r.json()
    if r.status_code >= 500:
        raise RuntimeError(f"Supabase Auth answered {r.status_code}")
    return None


def _display_name(user):
    meta = user.get("user_metadata") or {}
    email = user.get("email") or ""
    return meta.get("name") or meta.get("full_name") or email.split("@")[0] or "User"


def _load_role(user):
    """Role from public.users, creating the profile row (as 'customer') on first sight.

    Roles are never taken from the token or the request — promote pharmacists
    and riders by hand: UPDATE users SET role = 'pharmacist' WHERE email = '...'.
    """
    try:
        with db.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (id, name, email) VALUES (%s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET id = users.id
                RETURNING role
                """,
                (user["id"], _display_name(user), user.get("email") or f"{user['id']}@no-email.invalid"),
            )
            return cur.fetchone()["role"]
    except psycopg2.errors.UniqueViolation:
        # Same email already belongs to a different profile row; fall back to a plain lookup.
        with db.cursor() as cur:
            cur.execute("SELECT role FROM users WHERE id = %s", (user["id"],))
            row = cur.fetchone()
            return row["role"] if row else "customer"


def require_auth(fn):
    """Verifies the Supabase bearer token and sets request.identity = {user_id, role}.

    This is the ONLY place identity is established. Handlers read
    request.identity, never a user id sent in the request body.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization") or ""
        token = header[7:].strip() if header.startswith("Bearer ") else ""
        if not token:
            return fail(401, "Missing bearer token", "UNAUTHENTICATED")

        if not (config.AUTH_CONFIGURED and config.DB_CONFIGURED):
            return fail(503, "Auth unavailable — Supabase not configured", "AUTH_UNAVAILABLE")

        try:
            user = _supabase_user(token)
        except Exception as e:
            log.error(f"[auth] Supabase Auth unreachable: {e}")
            return fail(503, "Auth unavailable — try again shortly", "AUTH_UNAVAILABLE")
        if not user or not user.get("id"):
            return fail(401, "Invalid token", "UNAUTHENTICATED")

        try:
            role = _load_role(user)
        except Exception as e:
            log.error(f"[auth] could not load profile: {e}")
            return fail(503, "Database unavailable — try again shortly", "DB_UNAVAILABLE")

        request.identity = {"user_id": user["id"], "role": role}
        return fn(*args, **kwargs)
    return wrapper


def require_role(*roles):
    """Role gate, stacked under require_auth: @require_role("pharmacist", "admin")."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            identity = getattr(request, "identity", None)
            if not identity or identity["role"] not in roles:
                return fail(403, "Forbidden", "FORBIDDEN")
            return fn(*args, **kwargs)
        return wrapper
    return decorator
