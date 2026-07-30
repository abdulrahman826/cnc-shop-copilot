# Project State

Snapshot as of 2026-07-30. See [`architecture.md`](architecture.md) for
system design and [`N8N_WORKFLOWS.md`](N8N_WORKFLOWS.md) for workflow
detail.

## What this project is

**CNC Shop Copilot** -- an internal WhatsApp assistant for a CNC laser
cutting shop. Employees send a fixed-format WhatsApp message per action
(new quotation, attach a design file, update a rate, search history, get
a PDF, edit, duplicate) and the backend calculates and stores everything
deterministically; admins get a dashboard and monthly analytics. **There
is no AI/LLM anywhere in this system** -- an earlier version used a
Gemini AI Agent to hold a free-form WhatsApp conversation, but per the
user's explicit requirement it has been fully replaced with deterministic
message parsing (plain string/regex logic in n8n) and formula-based
pricing. There is no traditional frontend -- WhatsApp is the interface.

## Phase status

| Phase | Status | Summary |
|---|---|---|
| 1 -- Project structure | Done | FastAPI scaffold, clean-architecture layout, health check, DB/Alembic plumbing, Docker Compose (local dev), test harness. |
| 2 -- Database | Done | `User`, `Material`, `MaterialPriceHistory`, `Quotation`, `Design` models, first Alembic revision, repository layer. |
| 3 -- FastAPI APIs | Done | All routers/schemas/services; API-key + employee-phone auth; employee/admin role split. |
| 4 -- n8n workflows | Done (rebuilt twice) | Originally 5 employee-facing workflows; consolidated into an AI-Agent-based `assistant.ts`; **since rebuilt again** to remove the AI Agent entirely in favor of deterministic command parsing (see "Formula-only redesign" below). |
| 5 -- WhatsApp integration | Done | Real WhatsApp Trigger/Send nodes live; media download + Supabase Storage upload for design files. |
| 6 -- AI vision integration | **Superseded, not planned** | The formula-only redesign replaced geometry/vision-based weight estimation with a typed Net Weight + Waste% for all new quotations. `metal_area_ratio`/vision env vars remain unused, kept only for the 3 `legacy_v1` historical rows. |
| 7 -- PDF generation | **Done** | `POST /api/v1/quotations/{quotation_number}/pdf` implemented with ReportLab (`app/services/pdf_service.py`), branching layout by `pricing_model`. Built as part of the formula-only redesign. |
| 8 -- Testing | Partial | pytest suite extended for the redesign (new calculation/service/API tests), but still no CI (`.github/workflows/`) and coverage isn't comprehensive per the original roadmap. |

## Formula-only redesign (most recent major change)

The user requested converting the WhatsApp assistant into a strictly
formula-based system with **zero AI/LLM involvement** (no Gemini, OpenAI,
Claude, OCR, or ML anywhere), plus new capabilities: a typed
Net-Weight-plus-Waste% pricing formula, permanent folder-per-quotation
file storage, a persistent Excel workbook export, real PDF generation,
and WhatsApp-driven history/settings/dashboard features. This was
implemented as an extension of the existing system (not a rewrite):

- **`Quotation.pricing_model`** (`"legacy_v1"` / `"flat_v2"`) lets one
  table hold both the original geometry-based design and the new flat
  formula side by side. The 3 pre-existing production rows classify as
  `legacy_v1` automatically via a server default -- no data migration
  needed. All new quotations are `flat_v2`.
- **New formula** (`app/services/quotation_calculations.py`): Effective
  Weight = Net Weight x (1 + Waste%/100); Material Cost = Effective
  Weight x Material Rate; Subtotal = Material Cost + Laser Charges +
  Other Charges; Profit = Subtotal x (Profit Margin/100); Final Total =
  Subtotal + Profit. Material Rate/Profit Margin default to the
  material's stored values but can be overridden per-quotation.
- **New quotation numbering**: `Q0001`, `Q0002`, ... going forward
  (`legacy_v1` rows keep their old `Q-2026-####` format).
- **New capabilities**: `ATTACH` (two-step file upload, always a
  follow-up message after `NEW QUOTATION`), `EDIT`/`DUPLICATE`
  (`flat_v2`-only), extended `SEARCH` (by phone/material too), `GET
  PDF`/`GET DXF`/`GET IMAGE`, and an admin `DASHBOARD` command.
- **n8n**: the AI Agent, its Conversation Memory, the Gemini model
  credential, and all 6 `httpRequestTool` nodes were deleted from
  `assistant.ts` and replaced with two plain Code nodes ("Parse Command",
  "Format Reply"), an IF for parse errors, a Switch with 8 command
  branches, and one plain `httpRequest` node per backend call -- see
  [`N8N_WORKFLOWS.md`](N8N_WORKFLOWS.md) for the full node breakdown.
  Rebuilt as a new workflow (`tByLqeM4r0toaea9`); the previous AI-Agent
  version (`5iPjx5evjjn9bi7J`) is archived, not deleted.
- **Excel export** (`app/services/excel_export_service.py`) and **PDF
  generation** (`app/services/pdf_service.py`) are new backend services,
  both best-effort (log-and-continue on failure, never block a
  quotation's creation/edit), writing to a **new** Supabase Storage
  bucket, `quotations` (folder-per-quotation), via a new thin HTTP client
  (`app/services/storage_client.py`) -- distinct from n8n's own Storage
  integration, since these are backend-generated artifacts.

## What's been verified

- **Backend**: full pytest suite (54 tests) passes, including new
  calculation-correctness tests, Excel append-vs-update-in-place
  behavior, PDF generation for both `pricing_model` branches (against a
  mocked Storage client), dashboard aggregation, and a legacy-row
  compatibility test. `ruff check` passes with zero warnings.
- **Migration**: the new revision (`2c7bf120c97f_add_flat_pricing_v2_fields`)
  verified via `alembic upgrade head --sql` (offline, Postgres dialect).
- **n8n workflow**: the rebuilt `assistant.ts` was successfully validated
  and created in n8n (`tByLqeM4r0toaea9`, 25 nodes), all credentials
  attached, published and holding the WhatsApp webhook.

## What hasn't been verified yet

- **The redesigned workflow has not been live-tested over real WhatsApp
  at all yet** -- unlike the previous AI-Agent version (which had full
  end-to-end verification), nothing in the new command-based flow (`NEW
  QUOTATION`, `ATTACH`, `UPDATE RATE`, `SEARCH`, `GET PDF/DXF/IMAGE`,
  `EDIT`, `DUPLICATE`, `DASHBOARD`) has been tried against the real Meta
  WhatsApp test number yet.
- **The new Alembic migration has not been run against the live Supabase
  database** -- only verified offline (`--sql`) and against SQLite via
  pytest.
- **The `quotations` Supabase Storage bucket does not exist yet** -- must
  be created (public) before `ATTACH` or PDF generation can work.
- **Backend Supabase env vars are not yet set on Render**
  (`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`,
  `SUPABASE_QUOTATIONS_BUCKET`) -- without them, Excel export and PDF
  generation fail (harmlessly, logged, non-blocking) on every call.
- **The updated backend code has not been deployed to Render yet** --
  Render is still running whatever was live before this redesign.

## Known issues

- **Supabase Storage `apikey` header**: `assistant.ts`'s "Upload to
  Supabase Storage" node has a manually-added `apikey` header left blank
  in source (by design, to avoid committing a secret). Must be filled in
  by hand inside n8n Cloud.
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
13. *(uncommitted as of this writing)* Formula-only redesign: `pricing_model` discriminator, new pricing formula, Excel export, PDF generation, extended history/settings/dashboard endpoints, and a rebuilt AI-free `assistant.ts` (workflow `tByLqeM4r0toaea9`)

**Reading of current focus**: the formula-only redesign is code-complete
and unit-tested, and the new n8n workflow is live and holding the
webhook, but **nothing has been deployed or live-tested yet** -- the
backend changes aren't on Render, the new Supabase bucket doesn't exist,
the new migration hasn't touched the live database, and no WhatsApp
message has been sent against the new command syntax. See
[`TODO.md`](TODO.md) for the concrete setup/verification steps needed
before this can be considered done.
