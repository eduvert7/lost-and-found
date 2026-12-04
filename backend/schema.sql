-- Smart Campus Lost & Found - Supabase / PostgreSQL schema (report Tables 5.3 - 5.7)
-- Paste this whole file into Supabase > SQL Editor > New query > Run.

create table if not exists categories (
  category_id serial primary key,
  name text not null unique
);
create table if not exists locations (
  location_id serial primary key,
  name text not null unique
);

insert into categories(name) values
  ('Electronics'),('Accessories'),('Documents'),('Stationery'),('Bags'),('Clothing'),('Other')
on conflict do nothing;

insert into locations(name) values
  ('Central Library'),('CSE Lab 2'),('Computer Lab'),('Block A'),('Block B'),('Block C'),
  ('Block D'),('Cafeteria'),('Auditorium'),('Parking Area'),('Hostel'),('Sports Ground'),
  ('Classroom'),('Other')
on conflict do nothing;

create table if not exists profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  full_name text not null,
  email text not null unique,
  roll_number text,
  created_at timestamptz not null default now()
);

create table if not exists items (
  item_id uuid primary key default gen_random_uuid(),
  -- NULLABLE on purpose: the current frontend form has no login, so anonymous
  -- reports must be allowed. Make it NOT NULL once the login page exists.
  user_id uuid references profiles(user_id) on delete set null,
  report_type text not null check (report_type in ('lost','found')),
  name text not null,
  category_id integer not null references categories(category_id),
  location_id integer not null references locations(location_id),
  event_date timestamptz not null default now(),
  description text not null,
  colour text,
  brand text,
  identifying_details text,          -- private, never returned by the public API
  found_circumstances text,
  image_url text,
  status text not null check (status in ('lost','potential_match','claim_pending','reunited','unclaimed')),
  created_at timestamptz not null default now()
);
create index if not exists idx_items_type_status on items(report_type, status);
create index if not exists idx_items_category on items(category_id);
create index if not exists idx_items_location on items(location_id);
create index if not exists idx_items_event_date on items(event_date);

create table if not exists matches (
  match_id uuid primary key default gen_random_uuid(),
  lost_item_id uuid not null references items(item_id) on delete cascade,
  found_item_id uuid not null references items(item_id) on delete cascade,
  match_score smallint not null check (match_score between 0 and 100),
  created_at timestamptz not null default now(),
  unique (lost_item_id, found_item_id)       -- "a match is stored once for each pair" (3.4.2)
);

create table if not exists claims (
  claim_id uuid primary key default gen_random_uuid(),
  match_id uuid not null references matches(match_id) on delete cascade,
  claimant_id uuid not null references profiles(user_id) on delete cascade,
  identifying_details text,
  proof_url text,
  status text not null default 'pending' check (status in ('pending','info_requested','accepted','rejected')),
  finder_message text,
  created_at timestamptz not null default now()
);
create index if not exists idx_claims_match on claims(match_id);

-- Row Level Security as a second line of defence (3.4.1).
-- The Flask backend uses the service-role key (bypasses RLS); these lock out
-- anyone who tries to talk to the database directly with the public anon key.
alter table profiles   enable row level security;
alter table items      enable row level security;
alter table matches    enable row level security;
alter table claims     enable row level security;
alter table categories enable row level security;
alter table locations  enable row level security;
create policy "read categories" on categories for select using (true);
create policy "read locations"  on locations  for select using (true);
-- (no policies on the other tables => anon/authenticated keys get no direct access)

-- Storage buckets: public item photos, private proof files
insert into storage.buckets (id, name, public) values ('item-images','item-images', true)  on conflict do nothing;
insert into storage.buckets (id, name, public) values ('proofs','proofs', false)           on conflict do nothing;
