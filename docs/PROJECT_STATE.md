# Project State

Snapshot as of 2026-07-31. See [`architecture.md`](architecture.md) for
system design and [`N8N_WORKFLOWS.md`](N8N_WORKFLOWS.md) for workflow
detail.

## What this project is

**CNC Shop Copilot** -- an internal WhatsApp assistant for a CNC laser
cutting shop. Creating a quotation (or getting a quick estimate) is now a
guided, one-question-at-a-time WhatsApp conversation; every other action
(attach a design file, update a rate, search history, get a PDF, edit,
record the actual amount charged, duplicate) is still one fixed-format
message, and the backend calculates and stores everything deterministically;
admins get a dashboard and monthly analytics. **There is no AI/LLM
anywhere in this system** -- an earlier version used a Gemini AI Agent to
hold a free-form WhatsApp conversation, but per the user's explicit
requirement it has been fully replaced with deterministic message parsing
(plain string/regex logic in n8n, stage-aware for the guided flow) and
formula-based pricing. Weight is now derived automatically from typed
physical dimensions (Length, Width, Thickness) and the material's density
-- the employee never types or estimates a weight -- and the selling
price per kg is always a manual, business-judgment entry rather than an
auto-computed margin. There is no traditional frontend -- WhatsApp is the
interface.

## Phase status

| Phase | Status | Summary |
|---|---|---|
| 1 -- Project structure | Done | FastAPI scaffold, clean-architecture layout, health check, DB/Alembic plumbing, Docker Compose (local dev), test harness. |
| 2 -- Database | Done | `User`, `Material`, `MaterialPriceHistory`, `Quotation`, `Design` models, first Alembic revision, repository layer. |
| 3 -- FastAPI APIs | Done | All routers/schemas/services; API-key + employee-phone auth; employee/admin role split. |
| 4 -- n8n workflows | Done (rebuilt three times); latest rebuild not yet deployed | Originally 5 employee-facing workflows; consolidated into an AI-Agent-based `assistant.ts`; rebuilt again to remove the AI Agent entirely in favor of deterministic command parsing (see "Formula-only redesign" below); **most recently rebuilt a third time** to turn `NEW QUOTATION`/`ESTIMATE` into a guided conversation (see "Conversational guided-flow redesign" below) -- code-complete but not yet pushed to the live workflow. |
| 5 -- WhatsApp integration | Done | Real WhatsApp Trigger/Send nodes live; media download + Supabase Storage upload for design files. |
| 6 -- AI vision integration | **Superseded, not planned** | Weight estimation now comes from typed physical dimensions (Length/Width/Thickness) and the material's density (see "Dimension-based weight estimation redesign" below), never geometry/vision/OCR. `metal_area_ratio`/vision env vars remain unused, kept only for the 3 `legacy_v1` historical rows. |
| 7 -- PDF generation | **Done** | `POST /api/v1/quotations/{quotation_number}/pdf` implemented with ReportLab (`app/services/pdf_service.py`), branching layout by `pricing_model`. Now deferred until a quotation is priced (`PRICE` command) for `flat_v2` rows. |
| 8 -- Testing | Partial | pytest suite extended for both redesigns (calculation/service/API tests), but still no CI (`.github/workflows/`) and coverage isn't comprehensive per the original roadmap. |

## Conversational guided-flow redesign (most recent major change -- code-complete, not yet deployed)

The user asked to convert the `NEW QUOTATION` -> pricing -> image-upload
flow from a single command-plus-field-block message into a guided,
one-question-at-a-time WhatsApp conversation, plus a lighter never-persisted
`ESTIMATE` mode and an optional break-even buffer -- without changing any
existing calculation, endpoint, or command (`SEARCH`, `UPDATE RATE`, `EDIT`,
`DUPLICATE`, `DASHBOARD`, `GET PDF/DXF/IMAGE`, standalone `ATTACH`, and even
the old one-shot multi-line `NEW QUOTATION`/`PRICE`/`CHARGED` syntax all
still work exactly as before). Full rationale:
[`superpowers/specs/2026-07-31-conversational-whatsapp-assistant-design.md`](superpowers/specs/2026-07-31-conversational-whatsapp-assistant-design.md);
implementation plan: [`superpowers/plans/2026-07-31-conversational-whatsapp-assistant.md`](superpowers/plans/2026-07-31-conversational-whatsapp-assistant.md).

- **Two small, additive backend changes** (`app/schemas/quotation.py`,
  `app/services/quotation_service.py`, `app/routers/quotations.py`): an
  optional `breakeven_buffer_amount: Decimal | None` on
  `QuotationCreateFlat`/`QuotationUpdate` (a flat ₹/kg amount added to
  `subtotal`/Break-even Cost Per Kg after the existing formula runs --
  never touches `material_cost` or `profit_amount`), and a new stateless
  `POST /api/v1/quotations/estimate` endpoint that reuses the same
  calculation functions and material lookup but never persists anything
  (no DB row, no Excel sync, no PDF, no quotation number consumed). No
  migration needed -- both changes are in-memory/columnless.
- **`assistant.ts` rebuilt around a small conversation-state machine**:
  `Parse Command` now reads a new `whatsapp_conversation_state` n8n Data
  Table (one row per employee phone, cleared when idle -- see
  [`N8N_WORKFLOWS.md`](N8N_WORKFLOWS.md#conversation-state-data-table))
  to decide whether an incoming message is a legacy command, a fresh
  `NEW QUOTATION`/`ESTIMATE` trigger, or the answer to whichever question
  is currently pending; `Route by Command` grew from 10 to 16 cases;
  `Format Reply` grew a matching set of new reply-text branches. `Back`/
  `Cancel`/`Restart` work at any point in the guided flow, an unknown
  material rolls the conversation back to re-ask Material instead of
  crashing, and pasting the entire old-style multi-line message still
  works as a "pre-fill everything, skip straight to the buffer question"
  shortcut.
- **Status: code-complete and reviewed, not yet deployed or live-tested.**
  All 6 implementation tasks (the two backend additions; rewriting `Parse
  Command`; rewriting `Format Reply`; adding the Data Table + new HTTP/IF
  nodes; rewriting `Route by Command` and the connection graph) are done,
  committed, and passed their task-scoped code reviews with no unresolved
  concerns. **Deliberately deferred until after this branch merges back to
  `main`**: deploying the backend to Render, pushing the reworked
  `assistant.ts` to the live n8n workflow (`tByLqeM4r0toaea9`), and a full
  live-WhatsApp test pass (guided flow, `Back`/`Cancel`/`Restart`,
  material-not-found recovery, the round-up buffer question, the Same/
  More/Less charged question, image upload, `ESTIMATE` mode, and
  confirming every legacy command still works). Backend tests/`ruff` and
  `validate_workflow` were used to verify correctness in isolation; nothing
  in this redesign has been exercised against the live Render/Supabase/n8n
  stack or real WhatsApp yet.

## Dimension-based weight estimation redesign (earlier major change)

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

- **Conversational guided-flow redesign**: backend (`breakeven_buffer_amount`
  + `POST /quotations/estimate`) verified with 4 new/updated pytest cases
  (breakeven-buffer application on create/edit, estimate matches quotation
  creation's breakdown, estimate applies the buffer without touching
  `material_cost`, estimate persists nothing, estimate 404s on an unknown
  material) -- full suite at 70 passed, `ruff check` clean. The `assistant.ts`
  rewrite was verified with `validate_node_config`/`validate_workflow`
  (schema- and graph-level, since there's no test framework for n8n Code
  nodes in this project) and each implementation task passed its
  task-scoped code review with no unresolved concerns. **Not yet verified
  against the live Render/Supabase/n8n stack or real WhatsApp** -- see
  "What hasn't been verified yet" below.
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

- **The entire conversational guided-flow redesign is unverified outside
  unit tests and static workflow validation** -- the backend changes
  haven't been deployed to Render, no migration is needed but the new
  route has never been hit on the live server, the reworked `assistant.ts`
  hasn't been pushed to the live n8n workflow (`tByLqeM4r0toaea9`), and
  none of the guided flow (`NEW QUOTATION`, `ESTIMATE`, the round-up
  buffer, the Same/More/Less charged question, image upload, `Back`/
  `Cancel`/`Restart`, material-not-found recovery) or the legacy commands'
  continued correctness has been exercised over real WhatsApp. This is
  intentional -- deploy and live-test are deferred until after this
  branch merges to `main`.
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
14. `274662d` Dimension-based weight estimation redesign: replaces the interim formula with automatic Length/Width/Thickness-derived weight and cost, adds the two-step `PRICE` command, reworks Excel export's header/column-scan, and updates `assistant.ts` accordingly
15. `5fc5a3f` Document dimension-based redesign as deployed and n8n-live
16. `ef13e75` Fix `StorageClient.download_object` misreading missing-object as a hard error
17. `2cb19dd` Make material density editable via `UPDATE RATE`
18. `74f5d59` Add design spec for conversational WhatsApp assistant redesign
19. `fd6676f` Add implementation plan for conversational WhatsApp assistant redesign
20. `4f305a2` Add optional flat break-even cost buffer to quotation create/edit
21. `32af4da` Add stateless `POST /quotations/estimate` endpoint
22. `412c0ff` Rewrite Parse Command into a conversational state machine
23. `f92262c` Rewrite Format Reply for the conversational flow's new cases
24. `93eb0e6` Add conversation-state Data Table nodes and buffer/estimate/error-branch HTTP nodes
25. `c369d12` Wire the conversational flow: Route by Command + full connection graph

**Reading of current focus**: the dimension-based redesign (items 14-17)
is fully deployed -- backend on Render, migration applied to live
Supabase, and `assistant.ts` published live in n8n -- and verified correct
via direct API calls end-to-end (`NEW QUOTATION` -> `PRICE` -> `CHARGED`,
plus the before-pricing `CHARGED` rejection), with a live WhatsApp test
still outstanding. The conversational guided-flow redesign (items 18-25,
this branch) is **code-complete and reviewed but not yet deployed or
live-tested** -- see "Conversational guided-flow redesign" above and
[`TODO.md`](TODO.md) for the concrete checklist, both for this redesign and
the still-outstanding live WhatsApp test of the dimension-based one.
