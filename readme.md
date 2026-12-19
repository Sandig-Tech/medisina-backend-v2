# medisina-api

Python (Bottle) port of the Medisina thin API (`apps/api`, Hono/TypeScript).
Same routes, same JSON, same rules — validation, JWT → role, audit logging —
laid out like `shuna-backend`: shared `app.py`, one module per concern,
`routes/` for endpoints, `Dockerfile` for deploys.

REST reference: [`docs/rest-api-spec.md`](./docs/rest-api-spec.md)

## Layout

| File | What |
| :-- | :-- |
| `app.py` | the shared `bottle.Bottle()` |
| `main.py` | hooks (audit, CORS), JSON error handler, starts the server |
| `routes/` | `health.py`, `stock.py`, `orders.py` |
| `auth.py` | `@require_auth` (Supabase token → `request.identity`), `@require_role(...)` |
| `audit.py` | RA 10173 audit row after every mutating request |
| `schemas.py` | request validation (Python twin of `packages/shared`) |
| `db.py` | psycopg2 connection per request, commit/rollback handled |
| `responses.py` | `ok()` / `fail()` JSON helpers |
| `config.py`, `log.py` | env settings, logging |
| `medisina_server.py` | threaded WSGI server that logs the real client IP |
| `supabase/migrations/` | `0001_init.sql` (unchanged) + `0002_auth_link.sql` (new) |

## Run locally

```bash
pip install -r requirements.txt
cp .env.example .env      # fill in DATABASE_URL, SUPABASE_URL, SUPABASE_ANON_KEY
set -a; . ./.env; set +a
python3 main.py           # -> http://localhost:8787/api/health
```

Docker: `docker build -t medisina-api . && docker run --env-file .env -p 8787:8787 medisina-api`

Behind gunicorn/waitress instead: `gunicorn main:app` (all routes register on import).

## Before the first request

1. Create the Supabase project and run `supabase/migrations/0001_init.sql`, then `0002_auth_link.sql`.
2. Insert at least one row in `pharmacies` (stock is published against a pharmacy).
3. Promote staff by hand — nobody can pick their own role:
   `update users set role = 'pharmacist' where email = '...';`
4. Check `GET /api/health` → `"supabase": "configured", "database": "ok"`.

## Changes from the TypeScript version

Same contract; these are deliberate hardening changes, all listed in the spec:

- Reads and writes go straight to Postgres (`DATABASE_URL`), so `SUPABASE_SERVICE_ROLE_KEY` is no longer needed; Supabase is used only to verify tokens.
- `GET /api/stock` returns real `lat`/`lng` (the old select asked for columns that don't exist).
- `POST /api/stock` upserts per (pharmacy, medicine) instead of failing on the second publish; medicine names match case-insensitively without LIKE wildcards.
- `POST /api/orders` checks the item belongs to the pharmacy and computes `total_price` from the database price. Order numbers and PINs use `secrets`.
- `POST /api/orders/{id}/verify` only acts on `pending_verification` orders (else 409) and answers 404 for unknown ids.
- `POST /api/stock/ping` answers 404 for unknown inventory instead of 500.
- A profile row is created (as `customer`) the first time an authenticated user is seen.
- CORS uses the `ALLOWED_ORIGINS` allowlist instead of reflecting any origin.
- `/api/health` never reveals secret values or lengths.
