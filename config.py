import os
from log import log
from sys import exit

# The API boots without the database/auth settings (GET /api/health reports
# "not_configured" and protected routes answer 503). In PROD_MODE that is
# treated as a deployment mistake and check() refuses to continue.

PORT = int(os.environ.get("PORT", 8787))

DATABASE_URL = os.environ.get("DATABASE_URL", "")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "")

DB_CONFIGURED = bool(DATABASE_URL)
AUTH_CONFIGURED = bool(SUPABASE_URL and SUPABASE_ANON_KEY)

try:
    os.environ["PROD_MODE"]
except KeyError:
    PROD_MODE = None
    log.info("Running locally. PROD_MODE is not set.")
else:
    PROD_MODE = os.environ["PROD_MODE"]
    log.info("Running on Production Mode.")

# Comma-separated list of web origins allowed to call the API from a browser.
_origins = os.environ.get("ALLOWED_ORIGINS")
if _origins is None and PROD_MODE is None:
    ALLOWED_ORIGINS = ["http://localhost:3000"]
else:
    ALLOWED_ORIGINS = [o.strip().rstrip("/") for o in (_origins or "").split(",") if o.strip()]


def check():
    # Only reports WHICH settings are present, never their values.
    log.info(f"DATABASE_URL set: {DB_CONFIGURED}")
    log.info(f"SUPABASE_URL + SUPABASE_ANON_KEY set: {AUTH_CONFIGURED}")
    log.info(f"ALLOWED_ORIGINS: {ALLOWED_ORIGINS or 'none (browsers will be blocked by CORS)'}")

    if PROD_MODE is not None and not (DB_CONFIGURED and AUTH_CONFIGURED):
        log.error("Production Mode needs DATABASE_URL, SUPABASE_URL and SUPABASE_ANON_KEY. Not continuing.")
        exit(1)
