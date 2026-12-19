-- Medisina initial schema — 8 core tables + RLS.
-- Mirrors Medisina concept note §7.3. SQL-now / cloud-later: apply with
-- `supabase db push` or paste into the SQL editor once a project exists.

create extension if not exists postgis;
create extension if not exists "uuid-ossp";

-- ── Roles ─────────────────────────────────────────────────────────────
create type user_role as enum ('customer', 'pharmacist', 'driver', 'admin');
create type order_status as enum ('draft','pending_verification','verified','dispatched','delivered','cancelled');
create type chat_channel as enum ('pharmacist_to_customer','driver_to_customer');
create type ping_status as enum ('pending','confirmed','passed');
create type reminder_status as enum ('pending','taken','snoozed');

-- ── users ─────────────────────────────────────────────────────────────
create table users (
  id uuid primary key default uuid_generate_v4(),
  name text not null,
  email text not null unique,
  role user_role not null default 'customer',
  created_at timestamptz not null default now()
);

-- ── pharmacies (boticas) ──────────────────────────────────────────────
create table pharmacies (
  id uuid primary key default uuid_generate_v4(),
  name text not null,
  address text not null,
  location geography(point, 4326),
  fda_lto_number text not null,
  pharmacist_prc_id text not null,
  is_verified boolean not null default false,
  created_at timestamptz not null default now()
);
create index pharmacies_location_idx on pharmacies using gist (location);

-- ── medicines ─────────────────────────────────────────────────────────
create table medicines (
  id uuid primary key default uuid_generate_v4(),
  generic_name text not null,
  brand_name text,
  dosage_strength text not null,
  form text not null,
  is_rx_required boolean not null default false
);

-- ── store_inventory ───────────────────────────────────────────────────
create table store_inventory (
  id uuid primary key default uuid_generate_v4(),
  pharmacy_id uuid not null references pharmacies(id) on delete cascade,
  medicine_id uuid not null references medicines(id) on delete cascade,
  photo_url text,
  stock_count int not null default 0 check (stock_count >= 0),
  unit_price numeric(10,2) not null check (unit_price >= 0),
  recommended_dosage text,
  expires_at timestamptz,
  confirmed_at timestamptz not null default now(),
  unique (pharmacy_id, medicine_id)
);

-- ── stock_pings ───────────────────────────────────────────────────────
create table stock_pings (
  id uuid primary key default uuid_generate_v4(),
  inventory_id uuid not null references store_inventory(id) on delete cascade,
  status ping_status not null default 'pending',
  created_at timestamptz not null default now(),
  answered_at timestamptz
);

-- ── orders_reservations ───────────────────────────────────────────────
create table orders_reservations (
  id uuid primary key default uuid_generate_v4(),
  order_number text not null unique,
  user_id uuid not null references users(id),
  pharmacy_id uuid not null references pharmacies(id),
  driver_id uuid references users(id),
  rx_image_url text,
  status order_status not null default 'draft',
  delivery_step int not null default 1 check (delivery_step between 1 and 4),
  pickup_pin char(4) not null,
  total_price numeric(10,2) not null default 0,
  created_at timestamptz not null default now()
);

-- ── chat_messages ─────────────────────────────────────────────────────
create table chat_messages (
  id uuid primary key default uuid_generate_v4(),
  order_id uuid not null references orders_reservations(id) on delete cascade,
  sender_id uuid not null references users(id),
  channel chat_channel not null,
  message text not null,
  sent_at timestamptz not null default now()
);

-- ── medication_schedules (pill reminders) ─────────────────────────────
create table medication_schedules (
  id uuid primary key default uuid_generate_v4(),
  user_id uuid not null references users(id) on delete cascade,
  medicine_name text not null,
  dosage text not null,
  interval_hours numeric not null check (interval_hours > 0),
  start_time timestamptz not null default now(),
  end_date timestamptz,
  is_active boolean not null default true,
  verified_by text
);

-- ── audit_logs (RA 10173) ─────────────────────────────────────────────
create table audit_logs (
  id uuid primary key default uuid_generate_v4(),
  user_id uuid not null references users(id),
  action text not null,
  record_id text not null,
  timestamp timestamptz not null default now()
);

-- ── Row-Level Security ────────────────────────────────────────────────
alter table users enable row level security;
alter table pharmacies enable row level security;
alter table medicines enable row level security;
alter table store_inventory enable row level security;
alter table stock_pings enable row level security;
alter table orders_reservations enable row level security;
alter table chat_messages enable row level security;
alter table medication_schedules enable row level security;
alter table audit_logs enable row level security;

-- Public catalog reads (stock visibility is the product), writes via API only.
create policy "public read medicines"   on medicines       for select using (true);
create policy "public read pharmacies"  on pharmacies      for select using (true);
create policy "public read inventory"   on store_inventory  for select using (true);

-- Customers see only their own orders/reminders/messages.
create policy "own orders"      on orders_reservations   for select using (auth.uid() = user_id);
create policy "own reminders"   on medication_schedules  for select using (auth.uid() = user_id);
create policy "own messages"    on chat_messages         for select using (auth.uid() = sender_id);

-- Audit logs are append-only from the API (service role bypasses RLS);
-- users may read only their own rows.
create policy "read own audit"  on audit_logs for select using (auth.uid() = user_id);
