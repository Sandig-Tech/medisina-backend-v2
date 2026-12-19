# Medisina API — REST Specification (as implemented)

Describes exactly what `medisina-api` (Python/Bottle) serves today: 6 endpoints.
The larger target contract in the monorepo's `docs/pharmacist-api-spec.md`
(`/api/v1/pharmacist/...`, response envelope) is **not** implemented here.

- [Conventions](#1-conventions)
- [Endpoints](#2-endpoints): [health](#21-get-apihealth) · [list stock](#22-get-apistock) · [publish stock](#23-post-apistock) · [ping](#24-post-apistockping) · [create order](#25-post-apiorders) · [verify order](#26-post-apiordersidverify)
- [Objects](#3-objects) · [Errors](#4-errors) · [Audit](#5-audit-logging) · [Known gaps](#6-known-gaps)

---

## 1. Conventions

| | |
| :-- | :-- |
| **Base path** | `/api` (e.g. `https://<host>/api/stock`). A trailing slash is accepted. |
| **Format** | JSON in, JSON out (`Content-Type: application/json`). Keys are `snake_case`. |
| **Authentication** | `Authorization: Bearer <Supabase access token>` on every route except `/api/health`. |
| **Identity** | Derived from the token only. Never send a user id in a body. |
| **Roles** | `customer` (default for every new account), `pharmacist`, `driver`, `admin`. Set by an admin in the database; never by the client. |
| **Timestamps** | ISO-8601 UTC with `Z`, e.g. `2026-12-19T00:34:20.212865Z`. |
| **IDs** | UUIDs. |
| **Money** | JSON numbers in PHP (`unit_price: 8.5`, `total_price: 25.5`). |
| **CORS** | Only origins listed in `ALLOWED_ORIGINS`. Preflight (`OPTIONS`) is answered with `204`. Allowed headers: `Authorization`, `Content-Type`. |
| **Body limit** | About 100 KB. Larger bodies get `413`. |

Every error has the same shape (full list in [§4](#4-errors)):

```json
{ "error": "Human-readable message", "code": "MACHINE_CODE" }
```

Auth check order on protected routes: token present (401) → auth configured (503) → token valid (401) → role allowed (403) → body valid (400) → work.

---

## 2. Endpoints

| Method | Path | Auth | Roles | Success |
| :-- | :-- | :-- | :-- | :-- |
| `GET` | `/api/health` | none | — | `200` |
| `GET` | `/api/stock` | bearer | any | `200` |
| `POST` | `/api/stock` | bearer | `pharmacist`, `admin` | `201` created / `200` updated |
| `POST` | `/api/stock/ping` | bearer | any | `201` |
| `POST` | `/api/orders` | bearer | any | `201` |
| `POST` | `/api/orders/{order_id}/verify` | bearer | `pharmacist`, `admin` | `200` |

### 2.1 `GET /api/health`

Liveness and readiness. Distinguishes "the process is up" from "the backend is wired". Never exposes secrets or their lengths.

**Response `200`**

```json
{
  "status": "ok",
  "service": "medisina-api",
  "supabase": "configured",
  "database": "ok",
  "time": "2026-12-19T00:34:20.212865Z"
}
```

| Field | Values |
| :-- | :-- |
| `status` | always `"ok"` while the process is serving |
| `supabase` | `"configured"` when `DATABASE_URL`, `SUPABASE_URL` and `SUPABASE_ANON_KEY` are all set, else `"not_configured"` |
| `database` | `"ok"` (a `SELECT 1` worked), `"unreachable"`, or `"not_configured"` |

---

### 2.2 `GET /api/stock`

Patient medicine search across all boticas, newest confirmation first (this ordering drives the "Confirmed X min ago" label).

**Query parameters**

| Name | Type | Required | Description |
| :-- | :-- | :-: | :-- |
| `medicine` | string | no | Case-insensitive substring match on the medicine's generic name. `%` and `_` are matched literally. Omit to list everything. |

**Response `200`**

```json
{
  "items": [
    {
      "id": "e61e26f2-b6ce-45c2-974f-a910ccdbbc1f",
      "pharmacy_id": "11111111-1111-4111-8111-111111111111",
      "medicine_id": "49c15131-e4ec-4e58-b94b-0d3f7a1c2e10",
      "photo_url": null,
      "stock_count": 12,
      "unit_price": 8.5,
      "recommended_dosage": "1 tab daily",
      "expires_at": null,
      "confirmed_at": "2026-12-19T00:34:21.004112Z",
      "pharmacies": {
        "name": "Botica San Jose",
        "address": "Sayre Hwy, Maramag",
        "lat": 7.7625,
        "lng": 125.0073,
        "is_verified": true
      },
      "medicines": {
        "id": "49c15131-e4ec-4e58-b94b-0d3f7a1c2e10",
        "generic_name": "Amlodipine 5mg",
        "brand_name": null,
        "dosage_strength": null,
        "form": null,
        "is_rx_required": true
      }
    }
  ]
}
```

`pharmacies.lat` / `lng` are `null` when the pharmacy has no stored location. An empty result is `{"items": []}`.

**Errors:** `401`, `503` (auth/database unavailable).

```bash
curl -H "Authorization: Bearer $TOKEN" "$API/api/stock?medicine=amlodipine"
```

---

### 2.3 `POST /api/stock`

Pharmacist publishes the Picture-to-Stock form into the live inventory. The medicine is resolved by name (case-insensitive): an existing catalog row is reused, otherwise a new one is created (Rx-required by default). Publishing the same medicine at the same botica again **updates** that row and refreshes `confirmed_at`.

**Roles:** `pharmacist`, `admin`.

**Request body**

| Field | Type | Required | Rules |
| :-- | :-- | :-: | :-- |
| `pharmacy_id` | string (uuid) | yes | must exist |
| `med_name` | string | yes | 1–200 chars; matched to `medicines.generic_name` |
| `stock_count` | integer | yes | 0 – 1,000,000 |
| `unit_price` | number | yes | 0 – 100,000 (PHP) |
| `dosage` | string | yes | 1–500 chars; stored as `recommended_dosage` |
| `photo_url` | string (http/https URL) | no | ≤ 2048 chars. On update, omitting it keeps the existing photo |
| `attach_to_reminders` | boolean | yes | accepted for contract compatibility; **not acted on yet** |

```json
{
  "pharmacy_id": "11111111-1111-4111-8111-111111111111",
  "med_name": "Amlodipine 5mg",
  "stock_count": 40,
  "unit_price": 8.5,
  "dosage": "1 tab daily",
  "attach_to_reminders": false
}
```

**Response `201`** (new inventory row) or **`200`** (existing row updated)

```json
{
  "item": {
    "id": "e61e26f2-b6ce-45c2-974f-a910ccdbbc1f",
    "pharmacy_id": "11111111-1111-4111-8111-111111111111",
    "medicine_id": "49c15131-e4ec-4e58-b94b-0d3f7a1c2e10",
    "photo_url": null,
    "stock_count": 40,
    "unit_price": 8.5,
    "recommended_dosage": "1 tab daily",
    "expires_at": null,
    "confirmed_at": "2026-12-19T00:34:21.004112Z"
  }
}
```

**Errors:** `400 VALIDATION` · `401` · `403 FORBIDDEN` · `404 NOT_FOUND` (unknown pharmacy) · `503`.

**Audit:** `POST /api/stock`, `record_id` = inventory row id.

---

### 2.4 `POST /api/stock/ping`

A patient asks a botica to confirm live stock (target reply time under 5 minutes). Creates a `pending` ping.

**Roles:** any authenticated user.

**Request body**

| Field | Type | Required | Rules |
| :-- | :-- | :-: | :-- |
| `inventory_id` | string (uuid) | yes | must exist |

**Response `201`**

```json
{
  "ping": {
    "id": "28df1bda-89fa-424b-a7d4-ac240f26a9a8",
    "inventory_id": "e61e26f2-b6ce-45c2-974f-a910ccdbbc1f",
    "status": "pending",
    "created_at": "2026-12-19T00:34:22.100000Z",
    "answered_at": null
  }
}
```

**Errors:** `400 VALIDATION` · `401` · `404 NOT_FOUND` (unknown inventory item) · `503`.

**Audit:** `POST /api/stock/ping`, `record_id` = ping id.

---

### 2.5 `POST /api/orders`

A customer places a pre-order, optionally with a *reseta* (prescription) image URL. The order starts as `pending_verification`; a pharmacist must verify it before dispatch (FDA Advisory 2019-154: online ordering is an extension of a licensed botica).

**Roles:** any authenticated user. The order belongs to the caller (`user_id` comes from the token).

**Request body**

| Field | Type | Required | Rules |
| :-- | :-- | :-: | :-- |
| `inventory_id` | string (uuid) | yes | must exist and belong to `pharmacy_id` |
| `pharmacy_id` | string (uuid) | yes | |
| `quantity` | integer | yes | 1 – 999 |
| `rx_image_url` | string (http/https URL) | no | ≤ 2048 chars |
| `senior_discount` | boolean | yes | accepted but **not applied**: eligibility must be verified by pharmacy staff |

```json
{
  "inventory_id": "e61e26f2-b6ce-45c2-974f-a910ccdbbc1f",
  "pharmacy_id": "11111111-1111-4111-8111-111111111111",
  "quantity": 3,
  "senior_discount": true
}
```

**Server-set fields:** `order_number` (`#MDS-` + 6 digits), `status = pending_verification`, `delivery_step = 1`, `pickup_pin` (random 4 digits), `total_price = unit_price × quantity` using the **database** price.

**Response `201`**

```json
{
  "order": {
    "id": "05c3b708-5098-4a95-8ba5-ec8acfa0ea6e",
    "order_number": "#MDS-222229",
    "user_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    "pharmacy_id": "11111111-1111-4111-8111-111111111111",
    "driver_id": null,
    "rx_image_url": null,
    "status": "pending_verification",
    "delivery_step": 1,
    "pickup_pin": "8353",
    "total_price": 25.5,
    "created_at": "2026-12-19T00:34:23.000000Z"
  }
}
```

**Errors:** `400 VALIDATION` (incl. item not from that pharmacy) · `401` · `404 NOT_FOUND` (unknown inventory item) · `503`.

**Audit:** `POST /api/orders`, `record_id` = order id.

---

### 2.6 `POST /api/orders/{order_id}/verify`

Pharmacist reviews the *reseta*: `verified: true` moves the order to `verified` (unlocks dispatch), `verified: false` moves it to `cancelled`. Only an order that is still `pending_verification` can be reviewed.

**Roles:** `pharmacist`, `admin`.

**Path:** `order_id` — uuid.

**Request body**

| Field | Type | Required |
| :-- | :-- | :-: |
| `verified` | boolean | yes |

```json
{ "verified": true }
```

**Response `200`**: `{ "order": { ...same shape as 2.5, with the new status } }`

**Errors:** `400 VALIDATION` (bad id or body) · `401` · `403 FORBIDDEN` · `404 NOT_FOUND` · `409 CONFLICT` (`"Order is already verified"`, also `cancelled`, `dispatched`, `delivered`) · `503`.

**Audit:** `POST /api/orders/{id}/verify`, `record_id` = order id (also recorded for a `409`).

---

## 3. Objects

**Inventory item** (`store_inventory`): `id`, `pharmacy_id`, `medicine_id`, `photo_url` (string|null), `stock_count` (int ≥ 0), `unit_price` (number), `recommended_dosage` (string|null), `expires_at` (timestamp|null), `confirmed_at` (timestamp). `GET /api/stock` additionally nests `pharmacies` and `medicines`.

**Order** (`orders_reservations`): `id`, `order_number`, `user_id`, `pharmacy_id`, `driver_id` (uuid|null), `rx_image_url` (string|null), `status`, `delivery_step` (1–4), `pickup_pin` (4-char string), `total_price`, `created_at`.

| Enum | Values |
| :-- | :-- |
| order `status` | `draft`, `pending_verification`, `verified`, `dispatched`, `delivered`, `cancelled` |
| ping `status` | `pending`, `confirmed`, `passed` |
| `delivery_step` | `1` Screening · `2` En route · `3` Transit · `4` Delivered |
| user `role` | `customer`, `pharmacist`, `driver`, `admin` |

---

## 4. Errors

| HTTP | `code` | When |
| :-: | :-- | :-- |
| 400 | `VALIDATION` | Malformed JSON, wrong/missing field, bad UUID, item not from that pharmacy. `error` names the first problem. |
| 400 | `BAD_REQUEST` | Other malformed request |
| 401 | `UNAUTHENTICATED` | No bearer token, or token rejected by Supabase Auth |
| 403 | `FORBIDDEN` | Role not allowed on this route |
| 404 | `NOT_FOUND` | Unknown route, pharmacy, inventory item or order |
| 405 | `METHOD_NOT_ALLOWED` | Path exists, method doesn't |
| 409 | `CONFLICT` | Order is no longer `pending_verification` |
| 413 | `PAYLOAD_TOO_LARGE` | Body over ~100 KB |
| 500 | `INTERNAL` | Unexpected failure. The message is generic; details are in the server log only |
| 503 | `AUTH_UNAVAILABLE` | Supabase not configured, or Supabase Auth unreachable |
| 503 | `DB_UNAVAILABLE` | Database unreachable while loading the caller's profile |

---

## 5. Audit logging

RA 10173 (Data Privacy Act). After **every non-`GET` request by an authenticated user**, one row goes to `audit_logs`: `user_id`, `action` (`"<METHOD> <path>"`), `record_id` (affected row, or `-` if none), `timestamp`. This includes refused attempts (403/400/409), by design: who tried what. Requests with no valid token are not recorded (there is no user to attribute them to).

If the audit insert fails, the request still succeeds and the failure is written to the server log at `ERROR` level.

---

## 6. Known gaps

Behavior inherited from the TypeScript API, or limits of the current schema:

1. **No pharmacist ↔ pharmacy link.** Any `pharmacist`/`admin` can publish stock for *any* `pharmacy_id` and verify *any* order. Needs a staff-membership table before real pharmacies go live.
2. **Orders carry no line items.** `inventory_id`, `quantity` and `senior_discount` only influence `total_price`; they are not stored, so a pharmacist can't see what was ordered. Needs an `order_items` table.
3. **Medicines are keyed by generic name only**, so "Amlodipine 5mg" and "Amlodipine 10mg" published as the same string collapse into one catalog row.
4. **`attach_to_reminders` is a no-op.** It is validated and ignored.
5. **Images are URLs only.** There is no upload endpoint; `photo_url` / `rx_image_url` must already point somewhere (Storage is not wired).
6. **No rate limiting** on any route.
7. **No endpoints yet** to list orders, answer pings, or advance `delivery_step` (the pharmacist/driver screens need these).
