# CNC Shop Copilot — Architecture

## System flow

```
WhatsApp -> n8n -> FastAPI -> PostgreSQL (Supabase)
```

Employees interact with the assistant entirely through WhatsApp, sending one
fixed-format message per action (see "WhatsApp command syntax" below) --
**there is no AI/LLM anywhere in this flow**. n8n parses the message
deterministically (plain string/regex logic in a Code node) and calls the
FastAPI backend, which persists data and runs every calculation. This is a
deliberate redesign: an earlier version used a Gemini AI Agent to hold a
free-form conversation, but per the user's explicit requirement, all AI/LLM
involvement (Gemini, OpenAI, Claude, OCR, ML) has been removed -- pricing is
100% formula-based (see "Pricing formula" below) and message parsing is 100%
deterministic.

## Overall architecture diagram

```
                         Meta WhatsApp Cloud API
                                   |
                        (webhook: one per Meta App)
                                   v
+----------------------------------------------------------------+
|                        n8n (Cloud)                              |
|                                                                  |
|  assistant.ts (published, holds the WhatsApp webhook)           |
|    WhatsApp Trigger                                             |
|      -> Is Incoming Message? (filter delivery-status pings)     |
|      -> Parse Command (Code node, plain JS -- no AI/LLM)        |
|           extracts {command, args, parseError} from the         |
|           message text or image/document caption                |
|      -> Has Parse Error? (IF)                                   |
|           true  -> Format Error Reply -> Send WhatsApp Reply     |
|           false -> Route by Command (Switch, 10 cases)          |
|                      -> exactly one backend HTTP call            |
|                      -> Format Reply (Code node, plain JS)       |
|                      -> Send WhatsApp Reply                      |
|                                                                  |
|  monthly-admin-report.ts (schedule-only, no webhook)             |
|    Schedule Trigger (1st of month, 08:00)                        |
|      -> Fetch Monthly Admin Report -> Format -> Send WhatsApp    |
+----------------------------------------------------------------+
                    |  HTTP + X-API-Key + X-Employee-Phone
                    v
+----------------------------------------------------------------+
|                  FastAPI backend (Render)                       |
|  routers/ -> services/ -> repositories/ -> models/               |
|  /api/v1/{users,materials,laser-cutting-rates,quotations,        |
|            admin/reports}                                        |
+----------------------------------------------------------------+
                    |  SQLAlchemy / psycopg
                    v
+----------------------------------------------------------------+
|            PostgreSQL (Supabase)                                 |
|  users, materials, material_price_history,                       |
|  laser_cutting_rates, laser_cutting_rate_history,                 |
|  quotations (now holds both pricing_model shapes), designs        |
+----------------------------------------------------------------+

Supabase Storage:
  bucket "design-uploads" (legacy, employee-uploaded files pre-redesign)
  bucket "quotations" (current -- folder-per-quotation: Quotations/{number}/...)
    <- employee design files/images written by n8n's ATTACH command chain
    <- system-generated Excel workbook + PDFs written directly by the
       backend's storage_client.py (a new, separate integration point)
```

There is no traditional frontend: WhatsApp is the only user interface, and
n8n is the FastAPI backend's only client.

## Pricing formula (formula-only, no AI)

Every new quotation (`pricing_model == "flat_v2"`) derives its weight and
cost automatically from physical dimensions the employee types -- there is
no weight field to fill in or estimate. `app/services/quotation_calculations.py`:

```
length_m / width_m          = Length/Width converted to metres (feet x 0.3048, inches x 0.0254)
Calculated Area (m2)        = length_m x width_m
Calculated Volume (m3)      = Area x (Thickness_mm / 1000)
Weight Before Waste (kg)    = Volume(m3) x Material.density(g/cm3) x 1000
Waste Weight (kg)           = Weight Before Waste x (Waste% / 100)
Final Estimated Weight (kg) = Weight Before Waste - Waste Weight        (per sheet)

Original Sheet Cost         = Weight Before Waste x Material.purchase_rate
Break-even Cost Per Kg      = Original Sheet Cost / Final Estimated Weight

--- NEW QUOTATION creates the row here, unpriced (final_total = 0, no PDF yet) ---
--- employee sends: PRICE <number> <selling_price_per_kg> ---

Final Quotation Amount = Selling Price Per Kg x Final Estimated Weight x Quantity
Profit Amount           = Final Quotation Amount - (Original Sheet Cost x Quantity)
```

`Material.density` is stored in g/cm^3 (the unit shop employees recognise,
e.g. mild steel ~7.85) and converted to kg/m^3 internally (x 1000).
`Selling Price Per Kg` is **always a manual entry** -- there is no
auto-computed profit margin anymore; the system shows the break-even cost
and the employee types their own business-judgment selling price via a
follow-up `PRICE` command (the system has no conversational memory, so
this is a two-step, quotation-number-linked flow, the same pattern
`ATTACH`/`CHARGED` already use). This replaces both the original
geometry-based approach (`length x width x thickness x density`, see
`weight_estimation.py`) and an interim typed-Net-Weight-plus-margin
formula; the 3 pre-existing production rows created under the original
design are tagged `pricing_model == "legacy_v1"` and keep using that
older calculation path (see "Two pricing models" below).

`CHARGED <number> [amount]` records what was actually invoiced once a job
is done, for estimated-vs-actual tracking: omitting the amount means
"charged exactly the Final Quotation Amount" (zero difference); rejected
(422) until the quotation has been priced.

## WhatsApp command syntax

One message per action: first line is a command keyword, remaining lines
are `Label: value` pairs, parsed deterministically in n8n's "Parse
Command" Code node (see `n8n/workflows/assistant.ts` and
[`N8N_WORKFLOWS.md`](N8N_WORKFLOWS.md) for the exact parsing logic).

| Command | Purpose |
|---|---|
| `NEW QUOTATION` | Create a quotation (Customer, Phone, Material, Length, Width, Thickness, Quantity, Waste%, optional Original Sheet Weight, Remarks). Weight/cost are derived automatically; the quotation is created **unpriced**. |
| `ATTACH <number>` | Sent as an image/document's caption -- uploads the design file to `Quotations/{number}/...` and attaches it. Always a separate, follow-up message (never combined with `NEW QUOTATION`). |
| `UPDATE RATE` | Update a material's stored density, purchase rate, and/or profit margin by name. |
| `SEARCH` | Filter by customer name/phone, quotation number, material, and/or date range. |
| `GET PDF` / `GET DXF` / `GET IMAGE <number>` | Fetch a quotation's PDF link (generating it on demand if missing), design file, or image. |
| `EDIT <number>` | Partially update a quotation's fields; recomputes weight/cost (and the final amount too, if already priced). `flat_v2` only. |
| `PRICE <number> <selling price per kg>` | The manual pricing step -- sets the one number that's always business judgment, computes the Final Quotation Amount/Profit, and generates the first PDF. |
| `CHARGED <number> [amount]` | Records the actual amount invoiced (defaults to the Final Quotation Amount if omitted) and the difference. Rejected until priced. |
| `DUPLICATE <number>` | Clone a quotation's commercial fields into a new quotation number. `flat_v2` only. |
| `DASHBOARD` | Admin-only: total/today's quotation counts, this month's revenue, most-used material, recent quotations. |

## Two pricing models (`Quotation.pricing_model`)

The `quotations` table holds two shapes side by side, distinguished by a
`pricing_model` column (`server_default="legacy_v1"`, so the pre-existing
rows classify correctly with no backfill needed):

- **`legacy_v1`** (3 pre-existing rows): the original geometry-based
  design -- a quotation bundles multiple `Design` children, each priced
  from `length x width x thickness x density`, combined with a
  method-based laser charge (`laser_cutting_rates`). Read/search/PDF
  generation still work for these; `EDIT`/`DUPLICATE` reject them with a
  clear error instead of a lossy field mapping.
- **`flat_v2`** (current, everything new): one flat quotation per
  WhatsApp message, priced directly via the formula above, no `Design`
  children -- all fields live directly on `Quotation`.

## Backend clean-architecture layers (`backend/app/`)

| Layer          | Responsibility                                                                 |
|----------------|---------------------------------------------------------------------------------|
| `routers/`     | HTTP request/response handling only. Delegates to `services/`.                  |
| `services/`    | Business logic and orchestration. Calls one or more `repositories/`.            |
| `repositories/`| The only layer that talks to the SQLAlchemy session/ORM directly.              |
| `models/`      | SQLAlchemy ORM models (under `db/models/`), one file per entity.                |
| `schemas/`     | Pydantic request/response models, one file per entity.                         |
| `utils/`       | Generic, entity-agnostic helpers. No business logic.                           |
| `config/`      | Environment-driven settings (`pydantic-settings`).                             |
| `core/`        | Cross-cutting concerns: logging, the exception hierarchy, exception handlers.  |

Each layer only depends on the layer(s) below it (routers -> services ->
repositories -> models), which keeps business logic testable independent of
FastAPI and the database.

## Database schema (Phases 2-3)

| Table                       | Purpose                                                                 |
|------------------------------|--------------------------------------------------------------------------|
| `users`                      | Employees and admins. A single table with a `role` column (`employee`/`admin`) -- "employee" and "admin" are roles, not separate entities. Identity is the WhatsApp `phone_number`; there's no password since authentication flows through WhatsApp/n8n. |
| `materials`                  | Current rate card: density (g/cm^3), purchase rate, selling rate, profit margin, and who last updated it. |
| `material_price_history`     | A full snapshot row written every time a material's density/rates/margin change -- the audit trail the spec requires. |
| `laser_cutting_rates`        | One current rate row per `LaserChargeMethod` (`flat_per_design`, `flat_per_job`, `per_kg`, `per_sheet`), editable by any employee. |
| `laser_cutting_rate_history` | A snapshot row per rate change, mirroring `material_price_history`. |
| `quotations`                 | One customer request. `pricing_model` (`legacy_v1`/`flat_v2`) discriminates the two shapes described above. `legacy_v1` fields: `laser_charge_method`/`laser_rate_value` (now nullable) plus a `designs` collection. `flat_v2` fields live directly on the row: `customer_phone`, `material_id`, `length_value`/`length_unit`, `width_value`/`width_unit`, `thickness`, `area_m2`, `volume_m3`, `net_weight` (weight before waste), `waste_percent`, `waste_weight`, `effective_weight` (final estimated weight), `original_sheet_weight_manual` (reference only), `material_rate` (purchase rate snapshot), `material_cost` (original sheet cost), `other_charges`, `subtotal` (break-even cost/kg), `selling_price_per_kg`, `profit_margin` (unused by `flat_v2`), `profit_amount`, `quantity`, `actual_amount_charged`, `amount_difference`, `remarks`, `design_file_url`, `image_url`, `excel_synced_at`. Shared: `laser_charge_total` (hardcoded `0` for `flat_v2`, computed total for `legacy_v1`), `final_total` (Final Quotation Amount; `0` sentinel until `PRICE` is set), `pdf_url` (`NULL` until priced). |
| `designs`                    | One uploaded file within a **`legacy_v1`** quotation only -- `flat_v2` quotations don't create these. Own material/thickness/length/width/quantity and cost breakdown (`estimated_weight`, `material_rate`, `material_purchase_rate`, `material_cost`), snapshotted at quotation time so historical reports stay accurate after rates change. |

Four Alembic revisions exist: `3b1191038466_add_core_tables.py` (Phase 2's
five core tables), `1900eb8ee65f_add_laser_cutting_rates_and_design_.py`
(Phase 3's laser cutting rate tables), `2c7bf120c97f_add_flat_pricing_v2_fields.py`
(the formula-only redesign: `pricing_model` + the original `flat_v2`
columns), and `7a4d9e2f6c31_add_dimension_based_weight_fields.py` (the
dimension-based weight estimation redesign: `length_value`/`length_unit`,
`width_value`/`width_unit`, `area_m2`, `volume_m3`, `waste_weight`,
`original_sheet_weight_manual`, `selling_price_per_kg`,
`actual_amount_charged`, `amount_difference` -- purely additive, no
changes to `materials`). All four were **hand-written rather than
autogenerated**: no live Postgres instance was available in the
environment they were authored in, and autogenerating against a different
SQL dialect can silently produce DDL that's subtly wrong for Postgres. All
four were verified with `alembic upgrade head --sql` (offline mode,
Postgres dialect) to confirm the generated DDL is correct, and with a full
pytest suite running the same models against SQLite -- **the newest
revision has not yet been run directly against the live Supabase
database**, unlike the first three.

## API layer (Phase 3)

All business endpoints live under `/api/v1` (see `backend/app/routers/`);
`/health` stays unversioned. There is no end-user login -- n8n is this
API's only client, and WhatsApp is where real identity verification
happens. Every request needs:

- `X-API-Key`: a shared secret proving the caller is our n8n instance.
- `X-Employee-Phone`: the WhatsApp phone number of the employee performing
  the action, resolved server-side to a `User` row (and its role) via
  `app/dependencies.py`.

| Endpoint(s)                                              | Access         | Notes |
|------------------------------------------------------------|----------------|-------|
| `POST/GET/PATCH /users`                                    | admin only     | Employee provisioning is a deliberate act, not self-registration on first WhatsApp contact. |
| `GET /materials`, `GET /materials/{id}`                    | any employee   | |
| `POST /materials`                                          | admin only     | Introducing a new material type is a bigger decision than adjusting an existing rate. |
| `PATCH /materials/{id}/rates`                              | any employee   | Partial update; always writes a `MaterialPriceHistory` snapshot. |
| `GET /materials/{id}/price-history`                        | admin only     | Listed under the spec's ADMIN REPORTS section. |
| `GET /laser-cutting-rates`, `PATCH /{method}`, `GET /{method}/history` | any employee | `PATCH` both creates (first use) and updates a method's rate. |
| `PATCH /materials/by-name/{name}/rates`                    | any employee   | Same as above, resolved by name (case-insensitive exact match) -- the shape the `UPDATE RATE` WhatsApp command naturally supplies. |
| `POST /quotations`                                         | any employee   | Creates an **unpriced** `flat_v2` quotation -- runs the weight/cost pipeline, see below. |
| `GET /quotations`, `GET /quotations/{quotation_number}`     | any employee   | Search by customer name/phone, quotation number, material, and/or date range. |
| `PATCH /quotations/{quotation_number}`                     | any employee   | Partial edit of a `flat_v2` quotation; recomputes weight/cost (and the final amount, if already priced). Rejects `legacy_v1` rows (422). |
| `PATCH /quotations/{quotation_number}/price`               | any employee   | The `PRICE` command -- sets `selling_price_per_kg`, computes `final_total`/`profit_amount`, generates the first PDF. Rejects `legacy_v1` rows (422). |
| `PATCH /quotations/{quotation_number}/charged`             | any employee   | The `CHARGED` command -- records `actual_amount_charged`/`amount_difference`. Rejects unpriced or `legacy_v1` quotations (422). |
| `PATCH /quotations/{quotation_number}/files`               | any employee   | Attaches `design_file_url`/`image_url` after an `ATTACH` command -- never clears the sibling field. |
| `POST /quotations/{quotation_number}/duplicate`            | any employee   | Snapshots a `flat_v2` quotation's commercial fields (including price, if set) into a new quotation number. Rejects `legacy_v1` rows (422). |
| `POST /quotations/{quotation_number}/pdf`                  | any employee   | Generates (or regenerates) the quotation PDF via ReportLab, uploads to Supabase Storage, sets `pdf_url`. |
| `GET /admin/reports/monthly?year=&month=`                  | admin only     | Revenue, estimated profit, total quotations/jobs, material usage, top customers. |
| `GET /admin/reports/dashboard`                             | admin only     | Total/today's quotation counts, this month's revenue, most-used material, 5 most recent quotations -- the `DASHBOARD` WhatsApp command. |

**Quotation creation** (`QuotationService.create_quotation_v2`) is plain
deterministic Python (see `app/services/quotation_calculations.py` for the
formula): resolve the material by name (404 if unknown), convert
Length/Width to metres, then run Area -> Volume -> Weight Before Waste ->
Waste Weight -> Final Estimated Weight -> Original Sheet Cost -> Break-even
Cost Per Kg. The quotation is persisted **unpriced** (`selling_price_per_kg
= NULL`, `final_total = 0`) -- Excel export runs best-effort immediately,
but PDF generation is deliberately skipped until `set_selling_price` (the
`PRICE` command) supplies the one manual number and computes the Final
Quotation Amount/Profit Amount. `EDIT` recomputes the same pipeline (plus
the final amount, if already priced); `DUPLICATE` copies every field
verbatim including price, if set.

The older geometry-based path (`estimate_weight_kg()`,
`calculate_laser_charge()`, `LaserCuttingRateRepository`) is untouched but
no longer called from anywhere -- it exists solely so the 3 pre-existing
`legacy_v1` rows keep reading/searching/PDF-printing correctly.

Admin's monthly report treats `legacy_v1` rows' `purchase_rate` (snapshotted
per design) as their cost basis (laser charges as pure margin), and
`flat_v2` rows' already-computed `profit_amount` as the actual quoted
profit -- more accurate than re-deriving an estimate, since the formula
already produced a real number.

## Authentication

There is no end-user login, JWT, or session -- identity flows through
WhatsApp, not this API. n8n is the API's only client, and every request
under `/api/v1` must carry two headers, checked in
`backend/app/dependencies.py`:

- `X-API-Key` -- a shared secret proving the caller is the trusted n8n
  instance (`verify_api_key()`, compared against the `INTERNAL_API_KEY`
  env var).
- `X-Employee-Phone` -- the WhatsApp phone number of the employee
  performing the action. `get_current_user()` resolves it to a `User` row
  via `UserRepository.get_by_phone_number()`, rejecting unknown or
  inactive numbers with 401.

`require_admin()` gates admin-only routes (`users`, material creation,
price history, admin reports) by checking `user.role == UserRole.ADMIN`.
The first admin has to be inserted directly via SQL (see
`backend/README.md`), since only admins can create other users.

WhatsApp and Supabase Storage credentials live **only in n8n**, never in
the backend -- `backend/app/config/settings.py` has no WhatsApp-specific
config at all. n8n authenticates to Meta and Supabase Storage with its own
credentials and only ever hands FastAPI a phone number and a file URL,
exactly like any other input field.

## Deployment

| Component | Where | Notes |
|---|---|---|
| FastAPI backend | Render (`https://cnc-shop-copilot.onrender.com`) | Confirmed live via `/health` and an authenticated `/api/v1/materials` call. Needs `SUPABASE_URL`/`SUPABASE_SERVICE_ROLE_KEY`/`SUPABASE_QUOTATIONS_BUCKET` env vars added for the new Excel/PDF integration -- not yet set on Render as of this writing. |
| Database | Supabase Postgres | First two Alembic revisions applied to the live database; the third (`2c7bf120c97f`, flat pricing v2) and fourth (`7a4d9e2f6c31`, dimension-based weight fields) have only been verified offline + against SQLite so far, not yet run against the live instance. |
| File storage | Supabase Storage, bucket `design-uploads` (public, legacy) | Employee-uploaded files under the old design. No longer written to going forward. |
| File storage (current) | Supabase Storage, bucket `quotations` (public, **not yet created**) | Folder-per-quotation (`Quotations/{number}/...`) for design files/images (via n8n's `ATTACH` flow) and system-generated Excel/PDFs (via the backend's `storage_client.py`). |
| Workflow automation | n8n Cloud (`abdulrahman08.app.n8n.cloud`) | See [`n8n/workflows/`](../n8n/workflows/) and [`N8N_WORKFLOWS.md`](N8N_WORKFLOWS.md). n8n Cloud doesn't expose OS environment variables, so every backend URL is hardcoded directly into the workflow `.ts` files rather than read from `$env`. |

There is no CI/CD pipeline and no production Docker deployment yet --
`backend/docker-compose.yml` is for local development only (Phase 8 tracks
adding CI).

## n8n workflows

Two workflows, built with the n8n Workflow SDK and created directly in
n8n; the TypeScript source for each lives in
[`n8n/workflows/`](../n8n/workflows/) (see that folder's README and
[`N8N_WORKFLOWS.md`](N8N_WORKFLOWS.md) for full details, setup steps, and
workflow URLs).

**`assistant.ts`** (current, workflow `tByLqeM4r0toaea9`) is the
formula-only redesign: one WhatsApp Trigger feeds a plain "Parse Command"
Code node (no AI/LLM) that extracts a command + fields from the message
text or an image/document caption, a "Route by Command" Switch sends it
to exactly one backend HTTP call, and a "Format Reply" Code node builds
the WhatsApp response text. This replaces an earlier version that used a
Gemini AI Agent to hold a free-form conversation -- per the user's
explicit requirement, that AI Agent, its Conversation Memory, and the
Gemini credential have all been removed; nothing in this workflow uses
any AI/LLM anymore. The AI Agent's original job (interpreting an
employee's WhatsApp message into fields) is now done by fixed message
templates the employee types directly (see "WhatsApp command syntax"
above).

It's still a single workflow with a single WhatsApp Trigger, preserving
the earlier consolidation's fix for **WhatsApp Cloud API's one-webhook-
per-App limit** (five separate per-intent workflows, and later one
AI-Agent-based workflow, both predate this version and are archived in
n8n, not deleted).

**`monthly-admin-report.ts`** is unaffected by this redesign and by the
one-webhook limit, since it has no trigger at all -- it's a plain
scheduled automation (Schedule Trigger -> HTTP Request -> Set -> Send
WhatsApp Message) with no AI involved, same as before.

**File uploads (two-step, per the current design)**: `NEW QUOTATION` is
always text-only and returns a `quotation_number`; a later `ATTACH
<number>` message, sent with the design file as its image/document
caption, downloads it via WhatsApp's Media API and re-uploads it to the
new **`quotations`** Supabase Storage bucket under
`Quotations/{quotation_number}/...`, then calls `PATCH
/quotations/{number}/files`. The backend still needs zero WhatsApp
credentials -- n8n owns that integration entirely, same as before.

**PDF generation is no longer a gap** -- `POST /quotations/{number}/pdf`
(Phase 7, described above) now exists and is called both automatically
(best-effort, after every create/edit/duplicate) and on demand via `GET
PDF <number>`. See [`N8N_WORKFLOWS.md`](N8N_WORKFLOWS.md) for the full
node-by-node breakdown and current live-testing status.

## Phase roadmap

- [x] **Phase 1 — Project structure**: this scaffold. Clean-architecture
      package layout, health-check endpoint, DB/Alembic plumbing (no models
      yet), Docker Compose for local dev, test harness.
- [x] **Phase 2 — Database**: `User`, `Material`, `MaterialPriceHistory`,
      `Quotation`, `Design` SQLAlchemy models, first Alembic revision
      (hand-written -- see note below), repository CRUD/query scaffolding.
- [x] **Phase 3 — FastAPI APIs**: routers/schemas/services for users,
      materials, laser cutting rates, quotations, and admin reports, with
      API-key + employee-phone auth and the employee/admin role split.
- [x] **Phase 4 — n8n workflows**: originally 5 per-intent workflows +
      Monthly Admin Report; since redesigned twice (AI-Agent consolidation,
      then the formula-only rebuild) -- see `n8n/workflows/`.
- [x] **Phase 5 — WhatsApp integration**: real WhatsApp Trigger/Send nodes,
      media download + Supabase Storage upload for design files. Backend
      needed zero changes -- n8n owns WhatsApp/storage credentials entirely.
- [ ] **Phase 6 — AI vision integration**: **superseded, not planned** --
      weight is now derived automatically from typed physical dimensions
      (Length/Width/Thickness) and the material's density, never from
      vision/OCR (see "Pricing formula" above). `metal_area_ratio`/vision
      fields remain only for the 3 `legacy_v1` historical rows.
- [x] **Phase 7 — PDF generation**: ReportLab-based quotation PDFs, done as
      part of the formula-only redesign (`app/services/pdf_service.py`),
      branching layout by `pricing_model` so both legacy and current
      quotations print correctly.
- [ ] **Phase 8 — Testing**: broader pytest coverage (new tests added for
      the redesign, but no CI pipeline exists yet), test DB fixtures.
