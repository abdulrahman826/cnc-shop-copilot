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

Employees send one message per action -- first line is a command
keyword, remaining lines are `Label: value` pairs (label matching is
case-insensitive and tolerates minor variants, e.g. `Waste%`/`Waste %`/
`Waste`):

```
NEW QUOTATION
Customer: ABC Ltd
Phone: 9876543210
Material: Mild Steel
Thickness: 5
Net Weight: 12.5
Waste%: 10
Rate: 60            (optional -- overrides the material's stored rate)
Margin: 20          (optional -- overrides the material's stored margin)
Laser Charges: 500
Other Charges: 100  (optional, default 0)
Quantity: 4         (optional, informational only)
Remarks: urgent job (optional)
```

Then, as a **separate follow-up message** with the design file attached
(image or document) and this as its caption:

```
ATTACH Q0007
```

Other commands:

```
UPDATE RATE
Material: Mild Steel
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
Net Weight: 15
Waste%: 8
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
commands (a clean error reply, not a crash).

## Architecture

**`assistant.ts`**: WhatsApp Trigger -> "Is Incoming Message?" (Filter,
drops Meta's delivery-status callbacks) -> "Parse Command" (Code node,
plain JS, no AI) -> "Has Parse Error?" (IF) -> either a plain-text error
reply, or "Route by Command" (Switch, 8 branches) -> one backend HTTP
call per command -> "Format Reply" (Code node, plain JS) -> "Send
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
  but **the redesign's backend changes have not been deployed there yet**
  (see `docs/TODO.md`). Every HTTP node's URL is hardcoded to this address
  (n8n Cloud doesn't expose OS environment variables).
- **Database**: real Supabase Postgres project; the redesign's new Alembic
  migration has **not yet been run against it** (only verified offline).
- **Admin user**: `Shaikh Abdul Rahman` (`919010100980`, `role=admin`) --
  used for `X-Employee-Phone` fields and as the Monthly Admin Report
  recipient.
- **Meta App**: "CNC CoPilot", Phone Number ID `1267017623156387`,
  Business Account ID `1546233563577539`.
- **Credential "Header Auth account"** (httpHeaderAuth): attached to all
  9 backend `httpRequest` nodes in `assistant.ts`.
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
  archived.
- **Known WhatsApp quirk from earlier testing**: Meta sends delivery-status
  webhooks (`sent`/`delivered`/`read`) to the same trigger URL as actual
  incoming messages, with no `messages[0]` -- handled by the "Is Incoming
  Message?" Filter node.
- **Supabase Storage requires two headers**: `Authorization: Bearer` (from
  the credential) and a separate `apikey` header carrying the same
  secret, or it returns 400/Unauthorized -- same fix applied to both the
  n8n `ATTACH` upload path and the backend's new `storage_client.py`.

## Setup still required

1. **Create the new Supabase Storage bucket `quotations`** (public) --
   separate from the old `design-uploads` bucket, which nothing writes to
   anymore.
2. **Paste the Supabase secret key** into the blank `apikey` header field
   on "Upload to Supabase Storage" inside n8n.
3. **Deploy the updated backend to Render** and add
   `SUPABASE_URL`/`SUPABASE_SERVICE_ROLE_KEY`/`SUPABASE_QUOTATIONS_BUCKET`
   to its environment variables.
4. **Run the new Alembic migration** against the live Supabase database.
5. **Live-test every command** over real WhatsApp -- nothing in the
   redesigned flow has been tried against the real Meta test number yet.
   See `docs/TODO.md` for the full checklist.
