"""Request validation — the Python twin of packages/shared/src/schemas.ts.

Each parse_* function returns (data, None) on success or (None, message) on
the first problem, so routes can do:

    data, err = parse_publish_stock(body)
    if err: return fail(400, err, "VALIDATION")
"""
import math
import uuid
from urllib.parse import urlparse


class _Invalid(Exception):
    pass


def _object(body):
    if not isinstance(body, dict):
        raise _Invalid("Invalid body")
    return body


def _uuid(body, key):
    v = body.get(key)
    if not isinstance(v, str):
        raise _Invalid(f"{key} is required")
    try:
        return str(uuid.UUID(v))
    except ValueError:
        raise _Invalid(f"{key} must be a valid UUID")


def _text(body, key, max_len):
    v = body.get(key)
    if not isinstance(v, str) or not v.strip():
        raise _Invalid(f"{key} is required")
    v = v.strip()
    if len(v) > max_len:
        raise _Invalid(f"{key} must be at most {max_len} characters")
    return v


def _bool(body, key):
    v = body.get(key)
    if not isinstance(v, bool):
        raise _Invalid(f"{key} must be true or false")
    return v


def _int(body, key, minimum, maximum):
    v = body.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise _Invalid(f"{key} must be an integer")
    if isinstance(v, float) and not (math.isfinite(v) and v.is_integer()):
        raise _Invalid(f"{key} must be an integer")
    v = int(v)
    if v < minimum or v > maximum:
        raise _Invalid(f"{key} must be between {minimum} and {maximum}")
    return v


def _number(body, key, minimum, maximum):
    v = body.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise _Invalid(f"{key} must be a number")
    if v < minimum or v > maximum:
        raise _Invalid(f"{key} must be between {minimum} and {maximum}")
    return v


def _optional_url(body, key):
    v = body.get(key)
    if v is None:
        return None
    if not isinstance(v, str) or len(v) > 2048:
        raise _Invalid(f"{key} must be a valid URL")
    u = urlparse(v)
    if u.scheme not in ("http", "https") or not u.netloc:
        raise _Invalid(f"{key} must be a valid URL")
    return v


def _run(fn, body):
    try:
        return fn(_object(body)), None
    except _Invalid as e:
        return None, str(e)


# POST /api/stock — PublishStockRequest
def parse_publish_stock(body):
    return _run(lambda b: {
        "pharmacy_id": _uuid(b, "pharmacy_id"),
        "med_name": _text(b, "med_name", 200),
        "stock_count": _int(b, "stock_count", 0, 1_000_000),
        "unit_price": _number(b, "unit_price", 0, 100_000),
        "dosage": _text(b, "dosage", 500),
        "photo_url": _optional_url(b, "photo_url"),
        "attach_to_reminders": _bool(b, "attach_to_reminders"),
    }, body)


# POST /api/stock/ping — PingRequest
def parse_ping(body):
    return _run(lambda b: {"inventory_id": _uuid(b, "inventory_id")}, body)


# POST /api/orders — CreateOrderRequest
def parse_create_order(body):
    return _run(lambda b: {
        "inventory_id": _uuid(b, "inventory_id"),
        "pharmacy_id": _uuid(b, "pharmacy_id"),
        "quantity": _int(b, "quantity", 1, 999),
        "rx_image_url": _optional_url(b, "rx_image_url"),
        "senior_discount": _bool(b, "senior_discount"),
    }, body)


# POST /api/orders/<id>/verify — VerifyOrderRequest
def parse_verify_order(body):
    return _run(lambda b: {"verified": _bool(b, "verified")}, body)


def is_uuid(value):
    try:
        uuid.UUID(value)
        return True
    except (ValueError, AttributeError, TypeError):
        return False
