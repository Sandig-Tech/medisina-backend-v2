import time
from bottle import request
import config
import db
from log import log

# RA 10173 (Data Privacy Act) audit choke point. Registered in main.py as an
# after_request hook, so it covers EVERY route — do not remove it to "save a
# write". If the audit table is unreachable the request still succeeds but the
# failure is logged loudly; compliance data loss must never be silent.
#
# Handlers tag the affected row with:  request.audit_record_id = row["id"]

def start_timer():
    request.started_at = time.monotonic()


def write_audit_log():
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return

    identity = getattr(request, "identity", None)
    if not identity:
        return  # unauthenticated requests are rejected before this

    try:
        if config.DB_CONFIGURED:
            record_id = str(getattr(request, "audit_record_id", None) or "-")
            with db.cursor() as cur:
                cur.execute(
                    "INSERT INTO audit_logs (user_id, action, record_id) VALUES (%s, %s, %s)",
                    (identity["user_id"], f"{request.method} {request.path}", record_id),
                )
    except Exception as e:
        log.error(f"[audit] write failed: {e}")

    started = getattr(request, "started_at", None)
    if started is not None:
        ms = int((time.monotonic() - started) * 1000)
        if ms > 1000:
            log.warning(f"[audit] slow request {request.method} {request.path} {ms}ms")
