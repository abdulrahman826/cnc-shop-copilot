# n8n Workflows

Summary of the two live n8n workflows for the CNC Shop Copilot. Source of
truth for both is the TypeScript SDK code in
[`n8n/workflows/`](../n8n/workflows/), hosted on **n8n Cloud**
(`abdulrahman08.app.n8n.cloud`) -- there is no self-hosted/Docker n8n in
this project. This file is a docs-suite-level overview; for full live
deployment status (Meta App IDs, credential verification history, WhatsApp
quirks discovered in testing, seeded test data), see
[`n8n/workflows/README.md`](../n8n/workflows/README.md), which is kept
up to date directly alongside the workflow source.

This workflow has been rebuilt twice since the original spec: first
consolidated from five separate per-intent workflows into one AI-Agent-based
workflow (WhatsApp Cloud API allows only one webhook subscription per Meta
App), then rebuilt again to remove the AI Agent entirely per the user's
explicit requirement for a formula-only, zero-AI/LLM system. All older
versions are archived in n8n, not deleted.

---

## 1. `assistant.ts` — CNC Shop Copilot - Assistant

- **File**: [`n8n/workflows/assistant.ts`](../n8n/workflows/assistant.ts)
- **n8n workflow**: `tByLqeM4r0toaea9`, published/active, holds the single WhatsApp webhook.
- **Purpose**: one deterministic command router covering all employee-facing capabilities -- new quotation (dimension-based, unpriced), file attachment, material rate/margin updates, job history search, quotation PDF/DXF/image retrieval, edit, the two-step price/charged flow, duplicate, and an admin dashboard. **No AI/LLM of any kind is involved** -- every message is parsed with plain string/regex logic.

### Trigger
**WhatsApp Trigger** (`whatsAppTrigger`) — fires on any inbound WhatsApp message or status callback to the Meta App's phone number. Credential: `whatsAppTriggerApi` ("WhatsApp OAuth account").

### Nodes and data flow

```
WhatsApp Trigger
  -> Is Incoming Message?  (filter: drops Meta's delivery-status
                             callbacks, which have no messages[0])
    -> Parse Command  (Code node, plain JS -- no AI/LLM)
         reads text.body, or the image/document caption if media is
         attached; matches the first line against a fixed command
         table, parses remaining "Label: value" lines via an alias
         map; returns { command, args, parseError }
    -> Has Parse Error?  (IF)
         TRUE  -> Format Error Reply -> Send WhatsApp Reply
         FALSE -> Route by Command  (Switch, 10 cases + fallback)
                    new_quotation        -> Create Quotation
                    attach               -> Extract Media ID -> Get Media URL
                                            -> Download Media -> Upload to
                                            Supabase Storage -> Attach Files
                    update_rate          -> Update Material Rate By Name
                    search               -> Search Quotations -> Aggregate
                                            Search Results
                    get_quotation_field  -> Get Quotation -> Needs PDF
                                            Generation? -> [Generate
                                            Quotation PDF if missing]
                    edit                 -> Edit Quotation
                    price                -> Set Selling Price
                    charged              -> Record Actual Amount
                    duplicate            -> Duplicate Quotation
                    dashboard            -> Get Dashboard
                    (fallback)           -> Format Unknown Reply
                  -> all branches converge on:
                       Format Reply  (Code node, plain JS -- builds the
                                      WhatsApp text from command + the
                                      backend's response)
                    -> Send WhatsApp Reply
```

| Node | Type | Role |
|---|---|---|
| WhatsApp Trigger | `whatsAppTrigger` | Entry point for all inbound WhatsApp traffic. |
| Is Incoming Message? | `filter` | Drops non-message webhook payloads (delivery/read receipts). |
| Parse Command | `code` | Deterministically extracts `{command, args, parseError}` -- see "Command parsing" below. |
| Has Parse Error? | `if` | Routes a bad/incomplete message straight to a plain-text error reply. |
| Route by Command | `switch` (rules, 10 cases + `extra` fallback) | Sends the parsed command to exactly one backend call. |
| Extract Media ID | `set` | Pulls the WhatsApp media ID + target filename (`image.jpg`/`design.dxf`) for the `ATTACH` branch. |
| Get Media URL | `whatsApp` (media, mediaUrlGet) | Resolves a temporary download URL for the media ID. |
| Download Media | `httpRequest` | Downloads the file binary from WhatsApp. |
| Upload to Supabase Storage | `httpRequest` | Uploads the binary to `Quotations/{quotation_number}/...` in the `quotations` bucket. |
| Create/Edit/Duplicate Quotation, Attach Files, Update Material Rate By Name, Search Quotations, Get Quotation, Generate Quotation PDF, Set Selling Price, Record Actual Amount, Get Dashboard | `httpRequest` | One plain HTTP call per command -- see "Backend calls" below. |
| Aggregate Search Results | `aggregate` | Collapses Search Quotations' array response into one `{results: [...]}` item so one WhatsApp message covers all matches. |
| Needs PDF Generation? | `if` | For `GET PDF`, only calls Generate Quotation PDF if `pdf_url` is still empty (reuses a cached PDF otherwise). |
| Format Error Reply / Format Unknown Reply | `set` | Plain-text replies for parse errors / unrecognized commands. |
| Format Reply | `code` | Shared reply builder for every successful command -- reads `Parse Command`'s `command`/`args` plus the last backend response. |
| Send WhatsApp Reply | `whatsApp` (message, send) | Sends the final `output` back to the sender. |

### Command parsing (no AI/LLM)

"Parse Command" implements the exact syntax documented in
[`architecture.md`](architecture.md#whatsapp-command-syntax): the first
line matches one of `NEW QUOTATION` / `ATTACH` / `UPDATE RATE` / `SEARCH`
/ `GET PDF` / `GET DXF` / `GET IMAGE` / `EDIT` / `PRICE` / `CHARGED` /
`DUPLICATE` / `DASHBOARD` (case-insensitive prefix match); remaining lines
are split on the first `:` into a label/value map, with an alias list per
field (e.g. `waste%`, `waste %`, and `waste` all resolve to the same
field) so minor phrasing differences don't break parsing. `PRICE <number>
<price>` and `CHARGED <number> [amount]` pull two inline tokens off the
first line via a `trailingTokens` helper (`trailingToken` only returns
one). `Length`/`Width` accept a bare number (defaults to feet) or a
number followed by `ft`/`feet`/`'`/`in`/`inch`/`inches`/`"`, parsed by
`parseLengthField` into `{value, unit}`. Required-field validation
happens here too -- a missing/invalid field produces a specific,
human-readable `parseError` string (never a stack trace), routed
straight to a WhatsApp reply via "Has Parse Error?" before anything
reaches the Switch.

### Backend calls

All `httpRequest` nodes (base URL `https://cnc-shop-copilot.onrender.com`,
credential `httpHeaderAuth` "Header Auth account", header `X-Employee-Phone`
= the sender's number):

| Node | Endpoint | Command |
|---|---|---|
| Create Quotation | `POST /api/v1/quotations` | `new_quotation` |
| Attach Files | `PATCH /api/v1/quotations/{number}/files` | `attach` |
| Update Material Rate By Name | `PATCH /api/v1/materials/by-name/{name}/rates` | `update_rate` |
| Search Quotations | `GET /api/v1/quotations` | `search` |
| Get Quotation | `GET /api/v1/quotations/{number}` | `get_quotation_field` |
| Generate Quotation PDF | `POST /api/v1/quotations/{number}/pdf` | `get_quotation_field` (only if `pdf_url` missing) |
| Edit Quotation | `PATCH /api/v1/quotations/{number}` | `edit` |
| Set Selling Price | `PATCH /api/v1/quotations/{number}/price` | `price` |
| Record Actual Amount | `PATCH /api/v1/quotations/{number}/charged` | `charged` |
| Duplicate Quotation | `POST /api/v1/quotations/{number}/duplicate` | `duplicate` |
| Get Dashboard | `GET /api/v1/admin/reports/dashboard` | `dashboard` |

### Credentials used

| Credential name | Type | Used by |
|---|---|---|
| WhatsApp OAuth account | `whatsAppTriggerApi` | WhatsApp Trigger |
| WhatsApp account | `whatsAppApi` | Get Media URL, Download Media, Send WhatsApp Reply |
| Supabase Storage | `httpBearerAuth` | Upload to Supabase Storage (plus a manually-added `apikey` header, left blank in source, filled in only inside n8n -- Supabase Storage's REST API needs both) |
| Header Auth account | `httpHeaderAuth` | All 11 backend `httpRequest` nodes |

No Gemini/LLM credential exists anywhere in this workflow anymore.

### Connection to the application
Every backend call hits the FastAPI backend on Render
(`https://cnc-shop-copilot.onrender.com/api/v1/...`) with `X-API-Key`
(shared secret, set as a static value on the "Header Auth account"
credential) and `X-Employee-Phone` (the WhatsApp sender, resolved
server-side to a `User` row -- see
[`architecture.md`](architecture.md#authentication)). Employee-uploaded
design files never pass through the backend directly; n8n writes them
straight to Supabase Storage's `quotations` bucket and only ever hands
FastAPI the resulting URL string via `PATCH .../files`.

### Known gaps / setup still required
- **This dimension-based rebuild has not been deployed or live-tested
  yet** -- the previous command-based flow (typed Net Weight + Waste%)
  was live-tested end-to-end (`NEW QUOTATION` confirmed delivered over
  real WhatsApp); this rebuild changes `NEW QUOTATION`'s fields, adds the
  `PRICE`/`CHARGED` commands, and needs its own full pass: each command,
  a deliberately malformed message (confirm a clean error reply),
  `PRICE` before/after `NEW QUOTATION`, `CHARGED` before/after `PRICE`,
  `ATTACH`, `EDIT`, `DUPLICATE`, and `DASHBOARD` from both an admin and
  non-admin number.
- The backend must be redeployed to Render and the new Alembic migration
  (`7a4d9e2f6c31_add_dimension_based_weight_fields`) run against the live
  Supabase database before any of the above can be tried.

---

## 2. `monthly-admin-report.ts` — CNC Shop Copilot - Monthly Admin Report

- **File**: [`n8n/workflows/monthly-admin-report.ts`](../n8n/workflows/monthly-admin-report.ts)
- **n8n workflow**: `mR20SB5AOhCFcfIT` (supersedes an earlier draft archived as `tvUgYYrjkZy70956`).
- **Purpose**: scheduled, non-AI automation that sends the admin last month's numbers over WhatsApp. Has no trigger competing for the WhatsApp webhook, since it only sends outbound.

### Trigger
**Schedule Trigger** — monthly, on the 1st, at 08:00.

### Nodes and data flow

```
Monthly on the 1st at 08:00 (Schedule Trigger)
  -> Fetch Monthly Admin Report (GET /api/v1/admin/reports/monthly,
                                  year/month = previous month)
    -> Format Report Text (Set: builds a plain-text summary)
      -> Send Report to Admin (WhatsApp send)
```

| Node | Type | Role |
|---|---|---|
| Monthly on the 1st at 08:00 | `scheduleTrigger` | Fires once a month. |
| Fetch Monthly Admin Report | `httpRequest` | Calls the backend for the previous month's totals. |
| Format Report Text | `set` | Builds the WhatsApp message text (revenue, jobs, top material, top customer). |
| Send Report to Admin | `whatsApp` (message, send) | Delivers the report to the admin's WhatsApp number. |

No AI or Code nodes are involved.

### Credentials used

| Credential name | Type | Used by |
|---|---|---|
| CNC Backend API Key | `httpHeaderAuth` | Fetch Monthly Admin Report |
| WhatsApp Business Cloud | `whatsAppApi` | Send Report to Admin |

Note: "CNC Backend API Key" and `assistant.ts`'s "Header Auth account" are
documented as the same conceptual credential (shared `X-API-Key` secret);
worth confirming in n8n Cloud that they're literally the same credential
object rather than an accidental duplicate.

### Connection to the application
Calls `GET /api/v1/admin/reports/monthly?year=&month=` on the same Render
backend, authenticated the same way as `assistant.ts` (`X-API-Key` +
`X-Employee-Phone`, hardcoded to the admin's number
`919010100980`). This is an admin-only endpoint (`require_admin()`).

### Known gaps
None currently known -- both nodes and the credential wiring are
documented as working.

---

## Cross-cutting notes

- **Hardcoded values**: because n8n Cloud doesn't expose OS environment
  variables, the backend base URL, Supabase project URL, WhatsApp phone
  number ID, and the admin's phone number are all hardcoded directly into
  node parameters across both files rather than read from `$env`. A
  backend redeploy means editing every occurrence by hand.
- **Missing/placeholder credentials**: the Supabase Storage `apikey`
  header on `assistant.ts`'s "Upload to Supabase Storage" node (blank in
  source); everything else is documented as configured.
- **Credential naming**: `assistant.ts` uses "Header Auth account" and
  `monthly-admin-report.ts` uses "CNC Backend API Key" for what's
  documented as the same shared `X-API-Key` secret/credential type
  (`httpHeaderAuth`) -- still worth confirming in n8n Cloud whether
  they're the same credential object or accidental duplicates.
- **No AI/LLM anywhere**: as of the formula-only redesign, neither
  workflow uses any AI Agent, LLM, or Gemini credential. `assistant.ts`'s
  previous Gemini-based version is archived, not deleted.
