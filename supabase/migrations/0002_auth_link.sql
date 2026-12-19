-- 0002 — link Supabase Auth to public.users, and let the API create catalog
-- rows from Picture-to-Stock (which only knows a name, not strength/form yet).
-- Apply after 0001_init.sql.

-- 1. Picture-to-Stock publishes a medicine by name only; strength and form are
--    filled in later by the pharmacist.
alter table medicines alter column dosage_strength drop not null;
alter table medicines alter column form drop not null;

-- 2. Every Supabase Auth account gets a matching profile row (same id), always
--    as 'customer'. Pharmacists / riders are promoted by hand:
--      update users set role = 'pharmacist' where email = 'someone@example.com';
create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  insert into public.users (id, name, email)
  values (
    new.id,
    coalesce(new.raw_user_meta_data->>'name', new.raw_user_meta_data->>'full_name', split_part(new.email, '@', 1)),
    new.email
  )
  on conflict (id) do nothing;
  return new;
end $$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();
