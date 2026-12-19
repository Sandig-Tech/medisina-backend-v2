import json
import uuid
import decimal
import datetime
from bottle import HTTPError, request, response


def _default(o):
    if isinstance(o, datetime.datetime):
        # Always UTC with a "Z" suffix, which is what the shared zod `.datetime()` accepts.
        if o.tzinfo is not None:
            o = o.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return o.isoformat().replace("+00:00", "") + "Z"
    if isinstance(o, datetime.date):
        return o.isoformat()
    if isinstance(o, decimal.Decimal):
        return float(o)  # numeric(10,2) -> JSON number, matching the shared contract
    if isinstance(o, uuid.UUID):
        return str(o)
    raise TypeError(f"Cannot serialize {type(o).__name__}")


def ok(data, status=200):
    response.status = status
    response.content_type = "application/json"
    return json.dumps(data, default=_default)


def fail(status, message, code):
    response.status = status
    response.content_type = "application/json"
    return json.dumps({"error": message, "code": code})


def get_json_body():
    """Parsed JSON body, or None if it is missing/malformed."""
    try:
        return request.json
    except HTTPError as e:
        if e.status_code == 413:
            raise  # body larger than Bottle's limit -> JSON 413 from the error handler
        return None
    except Exception:
        return None
