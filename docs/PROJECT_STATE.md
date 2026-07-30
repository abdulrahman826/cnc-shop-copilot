# Project State

Snapshot as of 2026-07-31. See [`architecture.md`](architecture.md) for
system design and [`N8N_WORKFLOWS.md`](N8N_WORKFLOWS.md) for workflow
detail.

## What this project is

**CNC Shop Copilot** -- an internal WhatsApp assistant for a CNC laser
cutting shop. Employees send a fixed-format WhatsApp message per action
(new quotation, price it, attach a design file, update a rate, search
history, get a PDF, edit, record the actual amount charged, duplicate)
and the backend calculates and stores everything deterministically;
admins get a dashboard and monthly analytics. **There is no AI/LLM
anywhere in this system** -- an earlier version used a Gemini AI Agent to
hold a free-form WhatsApp conversation, but per the user's explicit
requirement it has been fully replaced with deterministic message parsing
(plain string/regex logic in n8n) and formula-based pricing. Weight is
now derived automatically from typed physical dimensions (Length, Width,
Thickness) and the material's density -- the employee never types or
estimates a weight -- and the selling price per kg is always a manual,
business-judgment entry rather than an auto-computed margin. There is no
traditional frontend -- WhatsApp is the interface.

## Phase status

| Phase | Status | Summary |
|---|---|---|
| 1 -- Project structure | Done | FastAPI scaffold, clean-architecture layout, health check, DB/Alembic plumbing, Docker Compose (local dev), test harness. |
| 2 -- Database | Done | `User`, `Material`, `MaterialPriceHistory`, `Quotation`, `Design` models, first Alembic revision, repository layer. |
| 3 -- FastAPI APIs | Done | All routers/schemas/services; API-key + employee-phone auth; employee/admin role split. |
| 4 -- n8n workflows | Done (rebuilt twice) | Originally 5 employee-facing workflows; consolidated into an AI-Agent-based `assistant.ts`; **since rebuilt again** to remove the AI Agent entirely in favor of deterministic command parsing (see "Formula-only redesign" below). |
| 5 -- WhatsApp integration | Done | Real WhatsApp Trigger/Send nodes live; media download + Supabase Storage upload for design files. |
| 6 -- AI vision integration | **Superseded, not planned** | Weight estimation now comes from typed physical dimensions (Length/Width/Thickness) and the material's density (see "Dimension-based weight estimation redesign" below), never geometry/vision/OCR. `metal_area_ratio`/vision env vars remain unused, kept only for the 3 `legacy_v1` historical rows. |
| 7 -- PDF generation | **Done** | `POST /api/v1/quotations/{quotation_number}/pdf` implemented with ReportLab (`app/services/pdf_service.py`), branching layout by `pricing_model`. Now deferred until a quotation is priced (`PRICE` command) for `flat_v2` rows. |
| 8 -- Testing | Partial | pytest suite extended for both redesigns (calculation/service/API tests), but still no CI (`.github/workflows/`) and coverage isn't comprehensive per the original roadmap. |

## Dimension-based weight estimation redesign (most recent major change, uncommitted)

The user requested removing the last manual guess from the flow: instead
of typing a pre-known Net Weight, employees now type physical dimensions
(Length/Width in feet-or-inches, Thickness in mm) plus Material/Quantity/
Waste%, and the system derives weight and cost automatically from the
material's density and purchase rate. This also removes automatic
profit-margin application entirely -- the employee now sees the
break-even cost and types their own **Selling Price Per Kg** via a
separate `PRICE` command, since that number must always stay a manual
business decision (the system has no conversational memory, so this
follows the same two-step, quotation-number-linked pattern `ATTACH`
already uses):

- **Formula** (`app/services/quotation_calculations.py`, replacing the
  interim Net-Weight-plus-Waste%-plus-margin formula): Area = Length x
  Width (converted to metres); Volume = Area x Thickness; Weight Before
  Waste = Volume x Material.density (g/cm3, x1000 for the kg/m3
  conversion); Waste Weight = Weight Before Waste x Waste%; Final
  Estimated Weight = Weight Before Waste - Waste Weight; Original Sheet
  Cost = Weight Before Waste x Material.purchase_rate; Break-even Cost
  Per Kg = Original Sheet Cost / Final Estimated Weight. Then, once
  `PRICE <number> <selling_price_per_kg>` is sent: Final Quotation Amount
  = Selling Price Per Kg x Final Estimated Weight x Quantity; Profit
  Amount = Final Quotation Amount - (Original Sheet Cost x Quantity).
- **Quotations are created unpriced**: `NEW QUOTATION` computes and
  stores the full weight/cost breakdown but leaves `selling_price_per_kg`
  `NULL` and `final_total` at a `0` sentinel; no PDF is generated until
  `PRICE` is set.
- **New command**: `PRICE <number> <selling_price_per_kg>`. `CHARGED
  <number> [amount]` (estimated-vs-actual tracking) is unchanged in
  shape but now rejects unpriced quotations (422).
- **11 new nullable columns** on `quotations` (migration
  `7a4d9e2f6c31_add_dimension_based_weight_fields`, additive only --
  `materials` needs no changes since `density`/`purchase_rate` already
  existed and are exactly what the new formula reads).
- **Excel export**: new 26-column header: the existing-row scan moved
  from column 1 to column 2 since Quotation Number is no longer the
  first column (Date & Time now is) -- this was a real bug class caught
  and fixed during this redesign, with a dedicated regression test.
- **n8n**: `assistant.ts`'s `new_quotation`/`edit` Parse Command branches
  reworked for the new fields (plus a `parseLengthField` unit parser and
  a `trailingTokens` helper for `PRICE`'s two inline tokens); Route by
  Command grew from 8 to 10 cases (`price`, `charged` added);
  `Update Material Rate By Name` now writes `purchase_rate` instead of
  `selling_rate`. **Pushed live** to `tByLqeM4r0toaea9` via
  `update_workflow` (atomic node/connection/parameter operations, since
  the live workflow holds the WhatsApp webhook and can't be replaced
  wholesale) + `publish_workflow`; the two new HTTP nodes needed a
  follow-up `setNodeCredential` call since `addNode`'s inline
  `credentials` field was silently skipped during auto-assignment.
- **Status**: code-complete, unit-tested (58 backend tests, one
  pre-existing unrelated flaky test -- see "Known issues"), **deployed to
  Render, migration run against live Supabase, and the updated
  `assistant.ts` is live and published in n8n**. Verified live via direct
  API calls (`NEW QUOTATION` -> `PRICE` -> `CHARGED`, plus `CHARGED`
  correctly rejected before `PRICE`) -- **not yet tried over real
  WhatsApp**.

## Formula-only redesign (earlier major change, committed as `6a1ddc0`)

Before the above, the user had already converted the WhatsApp assistant
into a strictly formula-based system with **zero AI/LLM involvement** (no
Gemini, OpenAI, Claude, OCR, or ML anywhere) -- removing an earlier
Gemini AI Agent entirely in favor of deterministic command parsing, and
introducing an interim typed-Net-Weight-plus-Waste%-plus-margin pricing
formula, permanent folder-per-quotation file storage, a persistent Excel
workbook export, real PDF generation, and WhatsApp-driven
history/settings/dashboard features. **This was fully deployed and
live-tested**: Render redeploy, the `quotations` Supabase Storage bucket
created, the migration (`2c7bf120c97f_add_flat_pricing_v2_fields`) run
against live Supabase, and `NEW QUOTATION` confirmed end-to-end with a
real delivered WhatsApp reply. Its interim pricing formula (Effective
Weight = Net Weight x (1 + Waste%/100), etc.) has since been fully
replaced by the dimension-based redesign above -- see that section and
[`N8N_WORKFLOWS.md`](N8N_WORKFLOWS.md) for the current formula and node
breakdown. The `Quotation.pricing_model` discriminator
(`"legacy_v1"`/`"flat_v2"`) introduced here is unchanged: it still lets
one table hold both the original geometry-based design (3 pre-existing
production rows, `Q-{year}-{seq:04d}` numbering) and every quotation
created since (`flat_v2`, `Q{seq:04d}` numbering) side by side.

## What's been verified

- **Backend**: full pytest suite (58 tests) passes -- 57 pass reliably;
  one (`test_dashboard_aggregates_totals_and_recent_quotations`) is
  flaky for a pre-existing, unrelated reason (see "Known issues") -- new
  calculation-correctness tests for the full dimension-based chain
  (hand-verified worked example), the two-step `PRICE` flow, `CHARGED`
  before/after pricing, Excel column-scan regression coverage, and PDF
  generation for both `pricing_model` branches (against a mocked Storage
  client). `ruff check` passes with zero warnings.
- **Migration**: the new revision
  (`7a4d9e2f6c31_add_dimension_based_weight_fields`) verified via
  `alembic upgrade head --sql` (offline, Postgres dialect), chained
  correctly after the already-live `2c7bf120c97f`.
- **Formula-only redesign** (prior layer): deployed to Render, migration
  run against live Supabase, `quotations` bucket created, `NEW QUOTATION`
  live-tested successfully over real WhatsApp.

## What hasn't been verified yet

- **Nothing in the dimension-based redesign has been tried over real
  WhatsApp yet** -- deployment (Render + migration + n8n) is done and
  the flow has been verified via direct API calls, but no actual
  WhatsApp message has exercised `NEW QUOTATION`'s new field set,
  `PRICE`, `CHARGED`, or the reworked `EDIT`/`UPDATE RATE` against the
  real Meta test number.

## Known issues

- **Pre-existing, unrelated test flakiness**: `count_for_date()` in
  `app/repositories/quotation_repository.py` compares a UTC-stored
  `created_at` against `date.today()` (local system time), so
  `today_quotations` on the dashboard (and its test) can misfire during
  the hours UTC and local calendar dates disagree. Not introduced by
  either redesign; flagged separately for a fix.
- **Supabase Storage `apikey` header**: `assistant.ts`'s "Upload to
  Supabase Storage" node has a manually-added `apikey` header left blank
  in source (by design, to avoid committing a secret). Already filled in
  by hand inside n8n Cloud for the live workflow.
- **Credential naming inconsistency**: `assistant.ts` uses credential name
  "Header Auth account" and `monthly-admin-report.ts` uses "CNC Backend
  API Key" for what's documented as the same shared secret / credential
  type (`httpHeaderAuth`). Worth confirming in n8n Cloud whether these are
  literally the same credential object or accidental duplicates.
- **Two Supabase Storage buckets now exist conceptually**: the old
  `design-uploads` (flat, no longer written to) and the new `quotations`
  (folder-per-quotation, current). Nothing reads from `design-uploads`
  anymore, but it hasn't been cleaned up.
- **Hardcoded config in n8n**: backend base URL, Supabase project URL,
  WhatsApp phone number ID, and admin phone number are all hardcoded into
  node parameters (n8n Cloud doesn't expose environment variables), so a
  backend redeploy or Meta App change requires manually editing every
  occurrence.

## Recent history (oldest -> newest)

1. `7540f09` Phase 1: project structure
2. `457b50b` Phase 2: database
3. `8d7d551` Phase 3: FastAPI APIs
4. `5812bce` Phase 4: n8n workflows
5. `9b69bfe` Phase 5: WhatsApp integration
6. `0388007` Hardcode deployed backend URL in n8n workflows
7. `970ca2b` Fill in WhatsApp phoneNumberId and admin phone number in n8n workflows
8. `b7e5bd0` Swap OpenAI for Google Gemini in n8n AI Agents
9. `d8fcc95` Document WhatsApp/Gemini credential attachment across all workflows
10. `a96c83b` Document whatsAppTriggerApi credential attachment
11. `18038bd` Consolidate 5 per-intent workflows into one WhatsApp Assistant workflow
12. `810cf42` Fix status-webhook crash, invalid Gemini model, and Supabase auth header
13. `6a1ddc0` Formula-only redesign: `pricing_model` discriminator, interim pricing formula, Excel export, PDF generation, extended history/settings/dashboard endpoints, and a rebuilt AI-free `assistant.ts` (workflow `tByLqeM4r0toaea9`) -- deployed and live-tested after this commit (not separately captured in git history)
14. *(uncommitted as of this writing)* Dimension-based weight estimation redesign: replaces the interim formula with automatic Length/Width/Thickness-derived weight and cost, adds the two-step `PRICE` command, reworks Excel export's header/column-scan, and updates `assistant.ts` accordingly

**Reading of current focus**: the dimension-based redesign is fully
deployed -- backend on Render, migration applied to live Supabase, and
`assistant.ts` published live in n8n -- and verified correct via direct
API calls end-to-end (`NEW QUOTATION` -> `PRICE` -> `CHARGED`, plus the
before-pricing `CHARGED` rejection). The only remaining gap is a live
WhatsApp test. See [`TODO.md`](TODO.md) for the concrete checklist.
