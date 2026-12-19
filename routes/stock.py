import psycopg2.errors
from bottle import request
import db
from app import app
from auth import require_auth, require_role
from responses import ok, fail, get_json_body
from schemas import parse_publish_stock, parse_ping


def _like(text):
    """Escape LIKE wildcards so "50%" searches for "50%", not "50<anything>"."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


# GET /api/stock?medicine=amlodipine — patient search with freshness labels.
@app.route(["/api/stock", "/api/stock/"], method="GET")
@require_auth
def list_stock():
    medicine = (request.query.getunicode("medicine") or "").strip()

    sql = """
        SELECT i.*,
               json_build_object(
                   'name', p.name,
                   'address', p.address,
                   'lat', ST_Y(p.location::geometry),
                   'lng', ST_X(p.location::geometry),
                   'is_verified', p.is_verified
               ) AS pharmacies,
               to_json(m) AS medicines
        FROM store_inventory i
        JOIN pharmacies p ON p.id = i.pharmacy_id
        JOIN medicines  m ON m.id = i.medicine_id
    """
    params = []
    if medicine:
        sql += " WHERE m.generic_name ILIKE %s"
        params.append(_like(medicine))
    sql += " ORDER BY i.confirmed_at DESC"

    with db.cursor() as cur:
        cur.execute(sql, params)
        items = cur.fetchall()
    return ok({"items": items})


# POST /api/stock — pharmacist publishes shelf photo -> editable inventory.
@app.route(["/api/stock", "/api/stock/"], method="POST")
@require_auth
@require_role("pharmacist", "admin")
def publish_stock():
    data, err = parse_publish_stock(get_json_body())
    if err:
        return fail(400, err, "VALIDATION")

    with db.cursor() as cur:
        cur.execute("SELECT 1 FROM pharmacies WHERE id = %s", (data["pharmacy_id"],))
        if not cur.fetchone():
            return fail(404, "Pharmacy not found", "NOT_FOUND")

        # Resolve the medicine name to a real row: look up by generic name,
        # create it if the catalog doesn't have it yet. store_inventory.medicine_id
        # is a UUID FK — never store the raw name there.
        cur.execute(
            "SELECT id FROM medicines WHERE lower(generic_name) = lower(%s) LIMIT 1",
            (data["med_name"],),
        )
        med = cur.fetchone()
        if med:
            medicine_id = med["id"]
        else:
            cur.execute(
                "INSERT INTO medicines (generic_name, is_rx_required) VALUES (%s, true) RETURNING id",
                (data["med_name"],),
            )
            medicine_id = cur.fetchone()["id"]

        # Publishing the same medicine again at the same botica refreshes the row
        # (store_inventory is unique on pharmacy_id + medicine_id).
        cur.execute(
            """
            INSERT INTO store_inventory
                (pharmacy_id, medicine_id, stock_count, unit_price, recommended_dosage, photo_url, confirmed_at)
            VALUES (%s, %s, %s, %s, %s, %s, now())
            ON CONFLICT (pharmacy_id, medicine_id) DO UPDATE SET
                stock_count        = EXCLUDED.stock_count,
                unit_price         = EXCLUDED.unit_price,
                recommended_dosage = EXCLUDED.recommended_dosage,
                photo_url          = COALESCE(EXCLUDED.photo_url, store_inventory.photo_url),
                confirmed_at       = now()
            RETURNING *, (xmax = 0) AS inserted
            """,
            (data["pharmacy_id"], medicine_id, data["stock_count"], data["unit_price"],
             data["dosage"], data["photo_url"]),
        )
        item = cur.fetchone()

    created = item.pop("inserted")
    request.audit_record_id = item["id"]
    return ok({"item": item}, 201 if created else 200)


# POST /api/stock/ping — patient pings a botica for live confirmation (<5 min SLA).
@app.route(["/api/stock/ping", "/api/stock/ping/"], method="POST")
@require_auth
def ping_stock():
    data, err = parse_ping(get_json_body())
    if err:
        return fail(400, err, "VALIDATION")

    try:
        with db.cursor() as cur:
            cur.execute(
                "INSERT INTO stock_pings (inventory_id, status) VALUES (%s, 'pending') RETURNING *",
                (data["inventory_id"],),
            )
            ping = cur.fetchone()
    except psycopg2.errors.ForeignKeyViolation:
        return fail(404, "Inventory item not found", "NOT_FOUND")

    request.audit_record_id = ping["id"]
    return ok({"ping": ping}, 201)
