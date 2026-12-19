import datetime
import config
import db
from app import app
from responses import ok


# GET /api/health — liveness/readiness. Separates "process is up" from
# "backend is wired" so an uptime check can tell provisioning state at a glance.
# Never reveals secret values (or their lengths).
@app.route(["/api/health", "/api/health/"], method="GET")
def health_check():
    database = "not_configured"
    if config.DB_CONFIGURED:
        try:
            with db.cursor() as cur:
                cur.execute("SELECT 1")
            database = "ok"
        except Exception:
            database = "unreachable"

    return ok({
        "status": "ok",
        "service": "medisina-api",
        "supabase": "configured" if (config.DB_CONFIGURED and config.AUTH_CONFIGURED) else "not_configured",
        "database": database,
        "time": datetime.datetime.now(datetime.timezone.utc),
    })
