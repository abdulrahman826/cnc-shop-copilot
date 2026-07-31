# n8n Workflows (formula-only redesign)

Two workflows, built with the n8n Workflow SDK and created directly in n8n
(see each file's header for its workflow ID and URL). The `.ts` files here
are the source of truth for review/version control -- re-running them
through `create_workflow_from_code` (or n8n's own import) recreates the
same workflow.

| File | n8n workflow |
|---|---|
| `assistant.ts` | CNC Shop Copilot - Assistant |
| `monthly-admin-report.ts` | Monthly Admin Report |

## No AI/LLM anywhere (most recent redesign)

`assistant.ts` previously used a Google Gemini AI Agent to hold a
free-form WhatsApp conversation. Per the user's explicit requirement, it
has been **rebuilt to remove all AI/LLM involvement** -- no Gemini, no
OpenAI, no Claude, no OCR, no ML. Every incoming message is now parsed
deterministically by a plain Code node ("Parse Command"), matched against
a fixed command table, and routed by a Switch node to exactly one backend
HTTP call; a second plain Code node ("Format Reply") builds the WhatsApp
response text. The previous AI-Agent workflow (`5iPjx5evjjn9bi7J`) is
archived, not deleted; the current workflow is `tByLqeM4r0toaea9`.

This is still one workflow with one WhatsApp Trigger, preserving the
earlier fix for **WhatsApp Cloud API's one-webhook-per-App limit**
(publishing a second trigger-based workflow on the same Meta App either
fails outright or silently steals the webhook). `monthly-admin-report.ts`
remains safe to keep separate since it has no trigger at all.

## WhatsApp command syntax

`NEW QUOTATION` and `ESTIMATE` now start a **guided, one-question-at-a-time
conversation** (see "Guided conversational flow" below) instead of a
single multi-field message. Every other command is still one message per
action -- first line is a command keyword, remaining lines are `Label:
value` pairs (label matching is case-insensitive and tolerates minor
variants, e.g. `Waste%`/`Waste %`/`Waste`). There is no weight field to
fill in anywhere -- weight is always derived automatically from dimensions
and the material's density.

### Guided conversational flow (`NEW QUOTATION` / `ESTIMATE`)

Sending `NEW QUOTATION` asks one field at a time, in this order: Customer
Name, Material, Length (e.g. `5 ft` or `60 in` -- bare numbers default to
feet), Width, Thickness (mm), Quantity, Waste% (0-100). `ESTIMATE` (a
lighter sibling, for a quick weight/price check with no side effects) asks
only Material, Length, Width, Thickness, Waste% -- no Customer Name, no
Quantity, and it never creates a quotation, Excel row, or PDF.

After the last field, the assistant asks:

```
Would you like to round up the base cost? (Yes/No)
```

Yes prompts `By how much per kg?` for a flat amount added to the break-even
cost per kg (see `docs/architecture.md`'s API table and the design spec for
the backend side of this). No skips straight to the result. `NEW QUOTATION`
then creates the quotation **unpriced** and asks:

```
Enter Selling Price Per Kg
```

This is always a manual, business-judgment number -- never an
auto-computed margin. Once supplied, it sets the Final Quotation
Amount/Profit, generates the first PDF, and asks:

```
Did you charge less or more than this amount?
Reply: Same / More / Less / Not yet
```

`Same` records the actual amount charged as exactly the Final Amount (zero
difference); `More`/`Less` ask for the actual amount charged; `Not yet`
skips it (still recordable later via the standalone `CHARGED` command
below). Finally:

```
Would you like to upload the design image?
Reply Yes or Skip
```

`Yes` waits for the very next image/document message (no caption needed)
and attaches it via the existing media pipeline; `Skip` ends the
conversation.

During the field-collection stage, `Back` undoes the most recently answered
field and re-asks it. At any point, `Cancel` clears the in-progress
conversation (mentioning the quotation number if one was already created but
not yet priced), and `Restart` cancels then immediately re-asks the first
field of the same mode. Pasting the entire old-style multi-line
`NEW QUOTATION` message (keyword + all `Label: value` lines at once) still
works -- it just pre-fills every recognized field and skips straight past
questions that are already answered.

Conversation memory lives in the `whatsapp_conversation_state` n8n Data
Table (one row per employee phone, cleared on Cancel/Restart or once a
guided flow completes -- there is no idle-timeout expiry, so an abandoned
mid-flow row persists until the employee sends Cancel/Restart or finishes)
-- see
[`../../docs/N8N_WORKFLOWS.md`](../../docs/N8N_WORKFLOWS.md#conversation-state-data-table)
for its columns and why it's needed. Full rationale and exact reply-text
templates: [`../../docs/superpowers/specs/2026-07-31-conversational-whatsapp-assistant-design.md`](../../docs/superpowers/specs/2026-07-31-conversational-whatsapp-assistant-design.md).

Then, as a **separate follow-up message** with the design file attached
(image or document) and this as its caption:

```
ATTACH Q0007
```

### Legacy one-shot commands (unchanged)

`SEARCH`/`UPDATE RATE`/`EDIT`/`DUPLICATE`/`DASHBOARD`/`GET PDF/DXF/IMAGE`/
standalone `ATTACH` and the old one-shot `PRICE <number> <price>`/
`CHARGED <number> [amount]` syntax all still work exactly as before, and
are only reachable when no guided conversation is active for that employee
phone number.

The old multi-line `NEW QUOTATION` paste is now a **shortcut into the
guided flow rather than a one-shot create**: it pre-fills only the 7
guided-flow fields (Customer, Material, Length, Width, Thickness,
Quantity, Waste%) and then jumps straight to the round-up buffer question.
Phone, Remarks, and Original Sheet Weight are no longer read from a pasted
`NEW QUOTATION` message even if you include them -- the guided flow never
asks for those three, so use `EDIT <number>` afterwards to set them.

```
UPDATE RATE
Material: Mild Steel
Density: 7.86     (optional -- g/cm3, used by the weight formula)
Rate: 65
Margin: 22
```
```
SEARCH
Customer: ABC Ltd
Phone: 9876543210
Quotation: Q0007
Material: Mild Steel
Date From: 01-07-2026
Date To: 30-07-2026
```
```
GET PDF Q0007      /      GET DXF Q0007      /      GET IMAGE Q0007
```
```
EDIT Q0007
Waste%: 5
Quantity: 12
```
```
CHARGED Q0007            (defaults to the Final Quotation Amount)
CHARGED Q0007 9500        (records the actual amount invoiced instead)
```
```
DUPLICATE Q0007
```
```
DASHBOARD
```
(admin phone numbers only)

`EDIT`/`DUPLICATE` only work on quotations created under the new formula
(`pricing_model == "flat_v2"`) -- the 3 historical quotations created
under the old geometry-based design are read-only under these two
commands (a clean error reply, not a crash). `CHARGED` is rejected (422)
until the quotation has been `PRICE`d.

## Architecture

**`assistant.ts`**: WhatsApp Trigger -> "Is Incoming Message?" (Filter,
drops Meta's delivery-status callbacks) -> "Get Conversation State" (Data
Table) -> "Parse Command" (Code node, plain JS, stage-aware, no AI) ->
"Has Parse Error?" (IF) -> either a plain-text error reply, or "Route by
Command" (Switch, 16 branches) -> one backend HTTP call, or a Data Table
save/clear, per command -> "Format Reply" (Code node, plain JS) -> "Send
WhatsApp Reply". See [`../../docs/N8N_WORKFLOWS.md`](../../docs/N8N_WORKFLOWS.md)
for the full node-by-node breakdown.

**`monthly-admin-report.ts`**: unchanged -- plain scheduled automation
(Schedule Trigger -> HTTP Request -> Set -> Send WhatsApp Message), no AI
involved, since there's no conversation to have.

## Why WhatsApp credentials are only in n8n, never in the backend

The backend (`backend/app/config/settings.py`) has no WhatsApp
configuration at all, by design: n8n receives messages, downloads media,
and sends replies using its own `whatsAppTriggerApi`/`whatsAppApi`
credentials, then calls the FastAPI backend exactly like any other client
(`X-API-Key` + `X-Employee-Phone`). The backend never talks to WhatsApp or
Meta directly.

**Employee-uploaded** design files/images (the `ATTACH` command) are
written by n8n straight to Supabase Storage using n8n's own credential --
the backend only ever receives the resulting URL. **System-generated**
files (the Excel workbook, PDFs) are a separate integration: the backend
now writes those directly to Supabase Storage itself
(`app/services/storage_client.py`), using its own `SUPABASE_SERVICE_ROLE_KEY`
env var -- distinct from n8n's credential, since these are artifacts the
backend produces, not files an employee uploads.

## Current live status

- **Backend**: deployed to Render at `https://cnc-shop-copilot.onrender.com`,
  including the dimension-based redesign's fields and two-step price/
  charged routes. **The conversational guided-flow redesign's backend
  changes (`breakeven_buffer_amount`, `POST /quotations/estimate`) have
  not been deployed there yet** (see `docs/TODO.md`) -- code-complete and
  committed, deployment deliberately deferred until after this branch
  merges. Every HTTP node's URL is hardcoded to this address (n8n Cloud
  doesn't expose OS environment variables).
- **Database**: real Supabase Postgres project; the dimension-based
  redesign's Alembic migration (`7a4d9e2f6c31_add_dimension_based_weight_fields`)
  has been run against it. The conversational guided-flow redesign needs
  **no migration** -- both backend additions are columnless/in-memory.
- **Admin user**: `Shaikh Abdul Rahman` (`919010100980`, `role=admin`) --
  used for `X-Employee-Phone` fields and as the Monthly Admin Report
  recipient.
- **Meta App**: "CNC CoPilot", Phone Number ID `1267017623156387`,
  Business Account ID `1546233563577539`.
- **Credential "Header Auth account"** (httpHeaderAuth): attached to all
  14 backend `httpRequest` nodes in the reworked `assistant.ts` source
  (not yet pushed live -- the currently-published workflow has fewer,
  matching its previous, non-conversational node set).
- **Credential "WhatsApp account"** (`whatsAppApi`): attached to Get Media
  URL, Download Media, and Send WhatsApp Reply.
- **Credential "WhatsApp OAuth account"** (`whatsAppTriggerApi`): attached
  to the WhatsApp Trigger.
- **Credential "Supabase Storage"** (httpBearerAuth): attached to Upload
  to Supabase Storage, **plus a manual `apikey` header left blank in
  source** -- must be pasted in directly inside n8n.
- **No Gemini/LLM credential exists anymore** in `assistant.ts`.
- **`assistant.ts` is published/active** -- `tByLqeM4r0toaea9`, holding
  the single WhatsApp webhook now that the previous AI-Agent version is
  archived. **The published version is still the dimension-based one**;
  the conversational guided-flow rework in this repo's `assistant.ts` has
  not yet been pushed via `update_workflow`/`publish_workflow`.
- **Known WhatsApp quirk from earlier testing**: Meta sends delivery-status
  webhooks (`sent`/`delivered`/`read`) to the same trigger URL as actual
  incoming messages, with no `messages[0]` -- handled by the "Is Incoming
  Message?" Filter node.
- **Supabase Storage requires two headers**: `Authorization: Bearer` (from
  the credential) and a separate `apikey` header carrying the same
  secret, or it returns 400/Unauthorized -- same fix applied to both the
  n8n `ATTACH` upload path and the backend's new `storage_client.py`.

## Setup still required

1. **Deploy the conversational guided-flow redesign's backend changes to
   Render** (`breakeven_buffer_amount` on create/edit, `POST
   /quotations/estimate`) -- no migration needed.
2. **Push the reworked `assistant.ts` to the live n8n workflow** --
   `validate_workflow` then `update_workflow` (atomic ops, since the live
   workflow holds the WhatsApp webhook) + `publish_workflow`, to add the
   Data Table nodes, the conversation-aware `Parse Command`/`Format
   Reply`, and the 6 new `Route by Command` cases.
3. **Live-test the guided flow and every legacy command** over real
   WhatsApp -- see `docs/TODO.md` for the full checklist (guided `NEW
   QUOTATION`, `ESTIMATE`, `Back`/`Cancel`/`Restart`, material-not-found
   recovery, the round-up buffer, the Same/More/Less charged question,
   image upload, and every unchanged legacy command).

All of the above is deliberately deferred until after this branch merges
back to `main`. (The Supabase `quotations` bucket, its `apikey` header,
the Supabase/env-var setup for Excel/PDF, and the dimension-based
redesign's own deploy/migration were already completed in earlier work
and carry over unchanged -- only its live-WhatsApp test remains open, see
`docs/TODO.md`.)
