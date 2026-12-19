# main.py
import http
from bottle import run, request, response, HTTPResponse
from app import app
import config
import audit
import medisina_server
from responses import fail
from log import log

log.setLevel(20) # Info

log.info("Server initializing.")

#
# routes
import routes.health
import routes.stock
import routes.orders

#

ERROR_CODES = {
    400: "BAD_REQUEST",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    413: "PAYLOAD_TOO_LARGE",
    500: "INTERNAL",
}


@app.hook("before_request")
def start_audit_timer():
    audit.start_timer()


@app.hook("after_request")
def audit_mutations():
    audit.write_audit_log()


def cors_headers():
    # Browsers may only call the API from origins listed in ALLOWED_ORIGINS.
    # Auth is a bearer token (no cookies), so credentials are not needed.
    origin = request.headers.get("Origin")
    if origin and origin.rstrip("/") in config.ALLOWED_ORIGINS:
        return {
            "Access-Control-Allow-Origin": origin,
            "Vary": "Origin",
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Allow-Headers": "Authorization, Content-Type",
            "Access-Control-Max-Age": "600",
        }
    return {}


@app.hook("before_request")
def cors_preflight():
    # Answer every OPTIONS preflight here, before routing, so unknown paths
    # still get a proper 404/405 for real requests.
    if request.method == "OPTIONS":
        raise HTTPResponse(body="", status=204, headers=cors_headers())


@app.hook("after_request")
def enable_cors():
    for name, value in cors_headers().items():
        response.headers[name] = value


def json_error(res):
    if res.status_code >= 500:
        log.error(f"[api] unhandled error on {request.method} {request.path}: {res.exception!r}\n{res.traceback or ''}")
        return fail(res.status_code, "Internal server error", "INTERNAL")
    message = "Not found" if res.status_code == 404 else http.HTTPStatus(res.status_code).phrase
    return fail(res.status_code, message, ERROR_CODES.get(res.status_code, "ERROR"))

app.default_error_handler = json_error


@app.route("/")
def root():
    return "Medisina API. See /api/health"


# Services that start the app through a WSGI server (gunicorn main:app) get the
# same routes, since everything above is registered at import time.

if __name__ == "__main__":
    config.check()
    run(app, host="0.0.0.0", port=config.PORT, server=medisina_server.MedisinaServer)
