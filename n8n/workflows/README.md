# n8n Workflows (Phases 4-5, consolidated)

Two workflows, built with the n8n Workflow SDK and created directly in n8n
(see each file's header for its workflow ID and URL). The `.ts` files here
are the source of truth for review/version control -- re-running them
through `create_workflow_from_code` (or n8n's own import) recreates the
same workflow.

| File | n8n workflow |
|---|---|
| `assistant.ts` | CNC Shop Copilot - Assistant |
| `monthly-admin-report.ts` | Monthly Admin Report |

## Why only two workflows now (architecture correction)

Phase 4/5 originally built five separate conversational workflows (new
quotation, update material rate, update profit margin, search job
history, generate PDF), each with its own WhatsApp Trigger. Live testing
against a real Meta App revealed that **WhatsApp Cloud API allows only
one webhook subscription per App** -- publishing a second (or third...)
trigger-based workflow on the same App either failed outright
("already has a webhook subscription") or silently stole the webhook
from whichever workflow was previously active, so the five could never
all run at once.

The fix: consolidate all four employee-facing capabilities into
**`assistant.ts`**, a single workflow with one WhatsApp Trigger feeding
one AI Agent that covers new quotation, rate/margin updates, job history
search, and quotation PDF via six tools and one combined system prompt.
The five old workflows have been **archived** in n8n (not deleted). This
is the same one-trigger-per-App constraint that makes Monthly Admin
Report safe to keep separate: it has no trigger at all (schedule-only,
outbound send), so it doesn't compete for the webhook.

## Architecture

**`assistant.ts`**: a WhatsApp Trigger feeds a Filter node ("Is Incoming
Message?") that drops anything that isn't an actual inbound message (see
the WhatsApp quirk below), then an IF node ("Has Media?") that branches
on whether the incoming message carries an image or document. If it
does, the workflow downloads it via WhatsApp's Media API and re-uploads
it to Supabase Storage, then builds the agent's input with the resulting
public URL injected as a system note (the employee never has to type a
URL). Otherwise the agent input is built directly from the message text.
Both paths converge on one AI Agent (Google
Gemini, with short-term memory keyed by the sender's WhatsApp number)
that talks to the employee and calls whichever of its six HTTP Request
Tool nodes matches the request, then "Send WhatsApp Reply" delivers the
response. **The agent never does arithmetic** -- weight/cost
calculation, rate lookups, and validation all happen in FastAPI
(Phase 3), exactly as the spec requires ("AI must never guess
dimensions", "do NOT use AI for calculations"). The agent's job is
purely to hold a natural conversation, collect the required fields, and
call the right backend endpoint once it has everything it needs.

**`monthly-admin-report.ts`**: plain scheduled automation (Schedule
Trigger -> HTTP Request -> Set -> Send WhatsApp Message) with no AI
involved, since there's no conversation to have -- it fetches the
previous month's report, formats it, and sends it to the admin over
WhatsApp.

## Why WhatsApp credentials are only in n8n, never in the backend

The backend (`backend/app/config/settings.py`) has no WhatsApp
configuration at all, by design: n8n receives messages, downloads media,
and sends replies using its own `whatsAppTriggerApi`/`whatsAppApi`
credentials, then calls the FastAPI backend exactly like any other client
(`X-API-Key` + `X-Employee-Phone`). The backend never talks to WhatsApp or
Meta directly. Likewise, Supabase Storage credentials for uploaded design
files live only in n8n -- the backend only ever receives the resulting
file URL as a plain string in `uploaded_file_url`.

## Known Phase-ordering gap (expected, not a bug)

- **Generate Quotation PDF** (a tool inside `assistant.ts`) calls
  `POST /api/v1/quotations/{quotation_number}/pdf`, which doesn't exist
  until Phase 7. This call will 404 until then; once Phase 7 adds it
  (expected to return `{ pdf_url }`), no workflow changes are needed.

## Current live status

- **Backend**: deployed to Render at `https://cnc-shop-copilot.onrender.com`
  (confirmed via `/health` and an authenticated `/api/v1/materials` call).
  Since n8n Cloud doesn't expose OS environment variables to users, every
  HTTP node's URL is **hardcoded** to this address rather than reading
  `$env.FASTAPI_BASE_URL` -- if the backend is ever redeployed elsewhere,
  update the URL directly in every tool node listed in `assistant.ts`'s
  header comment.
- **Database**: real Supabase Postgres project, both Alembic migrations
  applied.
- **Admin user**: `Shaikh Abdul Rahman` (`919010100980`, `role=admin`)
  exists in the database -- used for `X-Employee-Phone` fields and as the
  Monthly Admin Report recipient.
- **Meta App**: "CNC CoPilot" created at developers.facebook.com, WhatsApp
  product added, free test number provisioned. Phone Number ID
  `1267017623156387` is filled into every Send node. Business Account ID
  `1546233563577539`.
- **Credential "Header Auth account"** (httpHeaderAuth, "CNC Backend API
  Key" equivalent): attached to all six backend tool nodes in
  `assistant.ts` and to Monthly Admin Report's fetch node.
- **Credential "WhatsApp account"** (`whatsAppApi`, the access-token
  side): attached to `assistant.ts`'s Get Media URL, Download Media, and
  Send WhatsApp Reply nodes, plus Monthly Admin Report's send node
  (**verified working end-to-end**, including an actual delivered
  WhatsApp message).
- **Credential "WhatsApp OAuth account"** (`whatsAppTriggerApi`, the
  trigger side -- App ID/Secret from the Meta App's Basic Settings page):
  attached to `assistant.ts`'s WhatsApp Trigger.
- **Credential "Google Gemini(PaLM) Api account"** (`googlePalmApi`):
  attached to `assistant.ts`'s Gemini Model node (`lmChatGoogleGemini`,
  model `models/gemini-3.1-flash-lite`).
- **Credential "Supabase Storage"** (httpBearerAuth): attached to
  `assistant.ts`'s Upload to Supabase Storage node. Bucket `design-uploads`
  created and public.
- **`assistant.ts` is published/active** -- `5iPjx5evjjn9bi7J`, confirmed
  holding the single WhatsApp webhook now that the five old per-intent
  workflows are archived.
- **`assistant.ts` verified end-to-end over real WhatsApp**, including:
  a text-only conversation (agent asked for missing quotation fields
  correctly), an image attachment (downloaded from WhatsApp, uploaded to
  Supabase Storage, URL injected as a system note, quotation created with
  the correct deterministic weight/cost from FastAPI), and a second
  employee's phone number (multi-user conversation memory isolation
  confirmed, e.g. quotations `Q-2026-0001` and `Q-2026-0003` created
  correctly by two different employees).
- **Known WhatsApp quirk hit in testing**: a business-initiated message
  (like Monthly Admin Report's proactive send) only delivers if the
  recipient has messaged the business number within the last 24 hours --
  otherwise Meta accepts the API call (200 OK) but silently drops
  delivery. Not an issue for `assistant.ts`, since its replies are always
  triggered by an inbound message from the employee.
- **Another WhatsApp quirk hit in testing**: Meta sends delivery-status
  webhooks (`sent`/`delivered`/`read`) to the same trigger URL as actual
  incoming messages, but they carry no `messages[0]`. These were
  crashing Conversation Memory's session-key expression on every reply
  sent. Fixed by adding the "Is Incoming Message?" Filter node right
  after the WhatsApp Trigger.
- **Gemini model name**: `models/gemini-3.1-flash` 404s against Google's
  API (not a valid model id) -- corrected to `models/gemini-3.1-flash-lite`.
- **Supabase Storage upload needs an extra header**: its REST API
  requires both the `Authorization: Bearer` header (from the
  httpBearerAuth credential) and a separate `apikey` header carrying the
  same secret, or it returns a 400/Unauthorized. Added as a manual header
  parameter on Upload to Supabase Storage -- the value must be pasted in
  directly in n8n (never committed to this repo).
- **Test data seeded for live testing**: a `Mild Steel` material
  (density 7.85, purchase 55, selling 75, margin 20%) and a `per_kg`
  laser cutting rate (10/kg) were created via the API so quotations have
  something to resolve against. Two test employee users also exist
  beyond the admin: id 2 (deactivated, wrong test number) and id 3
  (active, used for the second-employee test above).

## Setup still required

- Nothing blocking -- the core conversational flow (new quotation, with
  and without a design file attachment, across multiple employees) is
  confirmed working end-to-end over real WhatsApp. Remaining gaps are
  the known Phase 7 (PDF) dependency above, and testing the other three
  capabilities (rate/margin update, job history search, PDF once it
  exists) as thoroughly as new-quotation has been.
