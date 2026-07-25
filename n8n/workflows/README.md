# n8n Workflows (Phase 4)

Six workflows, one per required automation, built with the n8n Workflow SDK
and created directly in n8n (see each file's header for its workflow ID and
URL). The `.ts` files here are the source of truth for review/version
control -- re-running them through `create_workflow_from_code` (or n8n's own
import) recreates the same workflow.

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
an AI Agent (OpenAI, with short-term memory) that talks to the employee,
calling one or more HTTP Request Tool nodes that hit this project's FastAPI
backend. **The agent never does arithmetic** -- weight/cost calculation,
rate lookups, and validation all happen in FastAPI (Phase 3), exactly as the
spec requires ("AI must never guess dimensions", "do NOT use AI for
calculations"). The agent's job is purely to hold a natural conversation,
collect the required fields, and call the right backend endpoint once it
has everything it needs.

The Monthly Admin Report workflow is plain automation (Schedule Trigger ->
HTTP Request -> Set) with no AI involved, since there's no conversation to
have -- it just needs to run on a schedule and format a report.

## Why n8n's Chat Trigger instead of WhatsApp

Phase 5 (WhatsApp integration) hasn't happened yet, and the spec's own
phase breakdown puts it after this one. Every conversational workflow here
uses n8n's built-in Chat Trigger as a stand-in: it's the fastest way to
test the actual conversation logic (system prompts, tool wiring, backend
calls) without waiting on WhatsApp Cloud API credentials. Every workflow
has an in-canvas sticky note marking exactly what to swap in Phase 5:

- Replace the Chat Trigger with the WhatsApp Trigger node.
- Replace the `X-Employee-Phone` header value (currently the chat
  session ID, just to have *something* unique per conversation) with
  `nodeJson(whatsAppTrigger, 'messages.0.from')` -- the real sender's
  WhatsApp number.
- In New Quotation, `uploaded_file_url` is currently typed/pasted by
  whoever is testing; Phase 6 should populate it automatically from the
  inbound WhatsApp media message instead.

Nothing else in these workflows should need to change -- the AI Agent,
tools, and backend calls are channel-agnostic.

## Known Phase-ordering gaps (expected, not bugs)

- **Generate PDF** calls `POST /api/v1/quotations/{quotation_number}/pdf`,
  which doesn't exist until Phase 7. This call will 404 until then.
- **Monthly Admin Report** fetches and formats the report but does not
  send it anywhere yet -- no admin notification channel was specified in
  the spec beyond WhatsApp, and WhatsApp send isn't wired until Phase 5.

## Setup required before activating any of these workflows

1. **Environment variable** `FASTAPI_BASE_URL` on the n8n instance (e.g.
   `https://api.yourshop.example.com`) -- points every HTTP Request/Tool
   node at your deployed backend. Not set yet since the backend isn't
   deployed anywhere n8n can reach it in this environment.
2. **Credential "CNC Backend API Key"** (Header Auth): header name
   `X-API-Key`, value matching the backend's `INTERNAL_API_KEY` (see
   `backend/.env.example`).
3. **Credential "OpenAI"**: an OpenAI API key, for the AI Agent's chat
   model (New Quotation, Update Material Rate, Update Profit Margin,
   Search Job History, Generate PDF -- not needed for Monthly Admin
   Report, which has no AI Agent).
4. At least one admin `User` row must already exist in the database
   (materials can only be created by an admin) -- see
   `backend/README.md` for the one-off SQL insert.
5. **Monthly Admin Report**'s `X-Employee-Phone` header is a placeholder
   in the n8n UI -- fill it in with a real admin's phone number before
   activating the schedule.
