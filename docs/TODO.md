# TODO / Recommended Next Steps

Derived from [`PROJECT_STATE.md`](PROJECT_STATE.md)'s "what hasn't been
verified yet" and "known issues" sections. Roughly in priority order --
reprioritize as needed.

## 1. Deploy and configure (blocking everything else)
- [ ] Deploy the updated backend code to Render.
- [ ] Create the new Supabase Storage bucket `quotations` (public).
- [ ] Add `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`,
      `SUPABASE_QUOTATIONS_BUCKET` to Render's environment variables (the
      same Supabase secret key already used in n8n's "Supabase Storage"
      credential can be reused -- no new secret needed).
- [ ] Run the new Alembic migration
      (`2c7bf120c97f_add_flat_pricing_v2_fields`) against the live
      Supabase database -- confirm the 3 existing rows land as
      `pricing_model='legacy_v1'` with all new columns `NULL`.
- [ ] Fill in the blank `apikey` header value on `assistant.ts`'s "Upload
      to Supabase Storage" node inside n8n (paste the Supabase secret key).

## 2. Live-test the redesigned WhatsApp flow (nothing tested yet)
- [ ] `NEW QUOTATION` (plain text) -- confirm calculation matches the
      formula and a `Q0001`-style number is returned.
- [ ] A deliberately incomplete `NEW QUOTATION` -- confirm a clean,
      specific error reply, not a stack trace.
- [ ] `ATTACH <number>` with an image, confirm it lands at
      `Quotations/Q000X/image.jpg` in the new bucket and the quotation's
      `image_url` updates.
- [ ] `UPDATE RATE` for an existing material.
- [ ] `SEARCH` matching both a new `Q000X` row and a legacy `Q-2026-####`
      row.
- [ ] `GET PDF` for both a new and a legacy quotation (confirm the
      layout branches correctly).
- [ ] `EDIT` -- confirm `final_total`, the PDF at the same URL, and the
      Excel workbook row all update rather than duplicate.
- [ ] `DUPLICATE`.
- [ ] `DASHBOARD` from the admin number and from a non-admin number
      (confirm a clean rejection, not a crash).
- [ ] Confirm `monthly-admin-report.ts`'s existing schedule still runs
      correctly (its service-layer dependency, `admin_report_service.py`,
      was refactored as part of this redesign).

## 3. Doc / housekeeping cleanup
- [ ] Confirm in n8n Cloud whether "Header Auth account"
      (`assistant.ts`) and "CNC Backend API Key" (`monthly-admin-report.ts`)
      are the same credential object or accidental duplicates; document
      whichever is true.
- [ ] Decide whether to clean up the now-unused `design-uploads` Supabase
      Storage bucket (nothing writes to it anymore after the redesign).
- [ ] `backend/app/config/settings.py`'s `secret_key` is declared but
      unused -- either wire it up for something or remove it if confirmed
      dead.

## 4. Phase 8 -- Testing & CI
- [ ] Add a CI pipeline (none exists yet -- no `.github/workflows/` or
      equivalent) that at minimum runs `pytest` and `ruff check` on push.
- [ ] Consider a fixture-seeded local Postgres (docker-compose) test lane
      in addition to the current SQLite-based unit tests, to catch
      Postgres-specific issues (e.g. the new migration) before they reach
      the live database.
