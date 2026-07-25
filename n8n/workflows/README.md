# n8n Workflows (Phases 4-5)

Six workflows, one per required automation, built with the n8n Workflow SDK
and created directly in n8n (see each file's header for its workflow ID and
URL). The `.ts` files here are the source of truth for review/version
control -- re-running them through `create_workflow_from_code` (or n8n's own
import) recreates the same workflow. Phase 4's Chat-Trigger drafts have all
been archived in n8n (not deleted) now that Phase 5 replaces them with real
WhatsApp Business Cloud triggers/sends.

| File | n8n workflow |
|---|---|
| `new-quotation.ts` | New Quotation |
| `update-material-rate.ts` | Update Material Rate |
| `update-profit-margin.ts` | Update Profit Margin |
| `search-job-history.ts` | Search Job History |
| `generate-pdf.ts` | Generate PDF |
| `monthly-admin-report.ts` | Monthly Admin Report |

## Architecture

The four employee-facing conversational workflows (new quotation, update
material rate, update profit margin, search job history) share one pattern:
a WhatsApp Trigger feeds an AI Agent (Google Gemini, with short-term memory keyed
by the sender's WhatsApp number) that talks to the employee, calling one or
more HTTP Request Tool nodes that hit this project's FastAPI backend, then
an explicit "Send WhatsApp Reply" node delivers the agent's response.
**The agent never does arithmetic** -- weight/cost calculation, rate
lookups, and validation all happen in FastAPI (Phase 3), exactly as the
spec requires ("AI must never guess dimensions", "do NOT use AI for
calculations"). The agent's job is purely to hold a natural conversation,
collect the required fields, and call the right backend endpoint once it
has everything it needs.

New Quotation additionally handles file uploads: if the incoming WhatsApp
message carries an image or document, the workflow downloads it via
WhatsApp's Media API and re-uploads it to Supabase Storage, then injects
the resulting public URL into the conversation as a system note -- the
employee never has to type a URL, and the AI extracts it from context when
calling the Create Quotation tool.

Monthly Admin Report is plain scheduled automation (Schedule Trigger ->
HTTP Request -> Set -> Send WhatsApp Message) with no AI involved, since
there's no conversation to have -- it fetches the previous month's report,
formats it, and now sends it to the admin over WhatsApp.

## Why WhatsApp credentials are only in n8n, never in the backend

The backend (`backend/app/config/settings.py`) has no WhatsApp
configuration at all, by design: n8n receives messages, downloads media,
and sends replies using its own `whatsAppTriggerApi`/`whatsAppApi`
credentials, then calls the FastAPI backend exactly like any other client
(`X-API-Key` + `X-Employee-Phone`). The backend never talks to WhatsApp or
Meta directly. Likewise, Supabase Storage credentials for uploaded design
files live only in n8n -- the backend only ever receives the resulting
file URL as a plain string in `uploaded_file_url`.

## Known Phase-ordering gaps (expected, not bugs)

- **Generate PDF** calls `POST /api/v1/quotations/{quotation_number}/pdf`,
  which doesn't exist until Phase 7. This call will 404 until then; once
  Phase 7 adds it (expected to return `{ pdf_url }`), this workflow needs
  no changes.
- **New Quotation**'s media handling (download from WhatsApp -> upload to
  Supabase Storage) could not be tested live -- there's no WhatsApp
  Business Account or Supabase project connected in this environment. The
  design follows n8n's documented node behavior; verify against your real
  accounts before relying on it (see the in-workflow sticky note for the
  specific assumption that needs checking: whether the `whatsAppApi`
  credential can be reused via `predefinedCredentialType` on a plain HTTP
  Request node to download the temporary media URL).

## Current live status

- **Backend**: deployed to Render at `https://cnc-shop-copilot.onrender.com`
  (confirmed via `/health` and an authenticated `/api/v1/materials` call).
  Since n8n Cloud doesn't expose OS environment variables to users, every
  HTTP node's URL is **hardcoded** to this address rather than reading
  `$env.FASTAPI_BASE_URL` -- if the backend is ever redeployed elsewhere,
  update the URL directly in each node listed in that workflow's file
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
- **Credential "CNC Backend API Key"**: created and attached to every node
  that calls the backend, across all 6 workflows.
- **Credential "WhatsApp account"** (`whatsAppApi`, the access-token side):
  created and attached everywhere it's needed -- Monthly Admin Report's
  send node (**verified working end-to-end**, including an actual
  delivered WhatsApp message), plus New Quotation's media nodes (Get Media
  URL, Download Media) and every workflow's Send WhatsApp Reply node.
- **Credential `whatsAppTriggerApi` (the trigger side, Client ID/Secret)**:
  **not created yet**. This is the one remaining WhatsApp credential --
  needed by the WhatsApp Trigger node on all 5 conversational workflows.
  Without it, those triggers won't activate even though everything
  downstream (Gemini, tools, backend, send) is now wired up. Found under
  the Meta App's Basic Settings page (App ID + App Secret), not the
  WhatsApp API Setup page.
- **Credential "Google Gemini(PaLM) Api account"** (`googlePalmApi`):
  created and attached to the Gemini Model node on all 5 conversational
  workflows -- swapped in from OpenAI per user preference
  (`lmChatGoogleGemini`, model `models/gemini-3.1-flash`).
- **Known WhatsApp quirk hit in testing**: a business-initiated message
  (like Monthly Admin Report's proactive send) only delivers if the
  recipient has messaged the business number within the last 24 hours --
  otherwise Meta accepts the API call (200 OK) but silently drops
  delivery. Not an issue for the other 5 workflows, since their replies
  are always triggered by an inbound message from the employee.
- **Not yet done**: `whatsAppTriggerApi` credential (see above --
  the one thing blocking the 5 conversational workflows from actually
  activating) and Supabase Storage bucket/credential.

## Setup still required before activating the remaining workflows

1. **Credential `whatsAppTriggerApi`**: create it on any WhatsApp Trigger
   node (New Quotation, Update Material Rate, Update Profit Margin, Search
   Job History, or Generate PDF) using the Meta App's App ID + App Secret
   (Basic Settings page). Once saved, select the same credential on the
   other 4 workflows' triggers.
2. **Credential "Supabase Storage"** (Generic Bearer Auth): the Supabase
   project's service role key. New Quotation only. Also needs the
   `SUPABASE_URL`/`SUPABASE_STORAGE_BUCKET` environment variables set (or,
   given n8n Cloud's env-var limitation above, hardcoded the same way the
   backend URL was) -- the bucket must already exist and be **public**.
