import secrets
from bottle import request
import db
from app import app
from auth import require_auth, require_role
from responses import ok, fail, get_json_body
from schemas import parse_create_order, parse_verify_order, is_uuid


def _new_order_number():
    return f"#MDS-{secrets.randbelow(900000) + 100000}"


def _new_pickup_pin():
    return str(secrets.randbelow(9000) + 1000)


# POST /api/orders — customer places a pre-order (optionally with reseta photo).
@app.route(["/api/orders", "/api/orders/"], method="POST")
@require_auth
def create_order():
    data, err = parse_create_order(get_json_body())
    if err:
        return fail(400, err, "VALIDATION")

    with db.cursor() as cur:
        cur.execute(
            "SELECT pharmacy_id, unit_price FROM store_inventory WHERE id = %s",
            (data["inventory_id"],),
        )
        item = cur.fetchone()
        if not item:
            return fail(404, "Inventory item not found", "NOT_FOUND")
        if str(item["pharmacy_id"]) != data["pharmacy_id"]:
            return fail(400, "inventory_id does not belong to pharmacy_id", "VALIDATION")

        # Price comes from the database, never from the client. The senior/PWD
        # discount is NOT applied here: eligibility must be checked by pharmacy staff.
        total_price = item["unit_price"] * data["quantity"]

        order = None
        for _ in range(5):  # order_number is unique; retry on the (rare) collision
            cur.execute(
                """
                INSERT INTO orders_reservations
                    (order_number, user_id, pharmacy_id, rx_image_url, status,
                     delivery_step, pickup_pin, total_price)
                VALUES (%s, %s, %s, %s, 'pending_verification', 1, %s, %s)
                ON CONFLICT (order_number) DO NOTHING
                RETURNING *
                """,
                (_new_order_number(), request.identity["user_id"], data["pharmacy_id"],
                 data["rx_image_url"], _new_pickup_pin(), total_price),
            )
            order = cur.fetchone()
            if order:
                break
        if not order:
            raise RuntimeError("could not allocate a unique order number")

    request.audit_record_id = order["id"]
    return ok({"order": order}, 201)


# POST /api/orders/<order_id>/verify — pharmacist verifies reseta -> unlocks dispatch.
@app.route(["/api/orders/<order_id>/verify", "/api/orders/<order_id>/verify/"], method="POST")
@require_auth
@require_role("pharmacist", "admin")
def verify_order(order_id):
    if not is_uuid(order_id):
        return fail(400, "Invalid order id", "VALIDATION")
    data, err = parse_verify_order(get_json_body())
    if err:
        return fail(400, err, "VALIDATION")

    new_status = "verified" if data["verified"] else "cancelled"
    with db.cursor() as cur:
        # Only an order that is still waiting for review can be verified/cancelled,
        # so a dispatched or delivered order can never slide back to "verified".
        cur.execute(
            """
            UPDATE orders_reservations SET status = %s
            WHERE id = %s AND status = 'pending_verification'
            RETURNING *
            """,
            (new_status, order_id),
        )
        order = cur.fetchone()
        if not order:
            cur.execute("SELECT status FROM orders_reservations WHERE id = %s", (order_id,))
            current = cur.fetchone()
            if not current:
                return fail(404, "Order not found", "NOT_FOUND")
            request.audit_record_id = order_id
            return fail(409, f"Order is already {current['status']}", "CONFLICT")

    request.audit_record_id = order_id
    return ok({"order": order})
