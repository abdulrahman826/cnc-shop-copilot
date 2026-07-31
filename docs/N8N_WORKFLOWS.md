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

This workflow has been reworked several times since the original spec:
first consolidated from five separate per-intent workflows into one
AI-Agent-based workflow (WhatsApp Cloud API allows only one webhook
subscription per Meta App), then rebuilt again to remove the AI Agent
entirely per the user's explicit requirement for a formula-only,
zero-AI/LLM system, then twice more to change the pricing formula
(dimension-based weight estimation) and, most recently, to turn `NEW
QUOTATION`/`ESTIMATE` into a guided conversation (this last rework is
code-complete but not yet pushed to the live workflow -- see "Known gaps"
below). All older published versions are archived in n8n, not deleted.

---

## 1. `assistant.ts` — CNC Shop Copilot - Assistant

- **File**: [`n8n/workflows/assistant.ts`](../n8n/workflows/assistant.ts)
- **n8n workflow**: `tByLqeM4r0toaea9`, published/active, holds the single WhatsApp webhook.
- **Purpose**: one deterministic command router covering all employee-facing capabilities -- a guided, one-question-at-a-time conversation for creating a quotation or getting a stateless estimate (dimension-based, unpriced until manually priced), file attachment, material rate/margin updates, job history search, quotation PDF/DXF/image retrieval, edit, duplicate, and an admin dashboard. **No AI/LLM of any kind is involved** -- every message is parsed with plain string/regex logic, stage-aware via a small conversation-state machine for the guided flow.

### Trigger
**WhatsApp Trigger** (`whatsAppTrigger`) — fires on any inbound WhatsApp message or status callback to the Meta App's phone number. Credential: `whatsAppTriggerApi` ("WhatsApp OAuth account").

### Nodes and data flow

```
WhatsApp Trigger
  -> Is Incoming Message?  (filter: drops Meta's delivery-status
                             callbacks, which have no messages[0])
    -> Get Conversation State  (Data Table, keyed by employee_phone --
                                 see "Conversation state Data Table" below)
    -> Parse Command  (Code node, plain JS, stage-aware -- no AI/LLM)
         reads text.body, or the image/document caption if media is
         attached, plus the employee's in-progress conversation row (if
         any); NEW QUOTATION/ESTIMATE (re)start a guided flow, an active
         conversation's reply is validated against whichever field is
         pending, and everything else falls back to the fixed legacy
         command table; returns { command, args, parseError }
    -> Has Parse Error?  (IF)
         TRUE  -> Format Error Reply -> Send WhatsApp Reply
         FALSE -> Route by Command  (Switch, 16 cases + fallback)
                    attach                          -> Extract Media ID ->
                                                        Get Media URL ->
                                                        Download Media ->
                                                        Upload to Supabase
                                                        Storage -> Attach Files
                    update_rate                     -> Update Material Rate
                                                        By Name
                    search                           -> Search Quotations ->
                                                        Aggregate Search
                                                        Results
                    get_quotation_field              -> Get Quotation ->
                                                        Needs PDF
                                                        Generation? ->
                                                        [Generate Quotation
                                                        PDF if missing]
                    edit                             -> Edit Quotation
                    price                            -> Set Selling Price
                    charged                          -> Record Actual Amount
                    duplicate                        -> Duplicate Quotation
                    dashboard                        -> Get Dashboard
                    create_quotation_from_conversation -> Create Quotation
                                                        From Conversation ->
                                                        Quotation Created
                                                        OK? -> Save State
                                                        After Quotation
                                                        Created / Save State
                                                        After Material Not
                                                        Found
                    estimate_from_conversation       -> Estimate Quotation
                                                        -> Estimate OK? ->
                                                        (straight to Format
                                                        Reply) / Save State
                                                        After Material Not
                                                        Found
                    set_price_from_conversation       -> Set Selling Price
                                                        (Conversation) ->
                                                        Save State After
                                                        Price
                    record_charged                    -> Record Actual
                                                        Amount (Conversation)
                                                        -> Save State After
                                                        Charged
                    attach_from_conversation           -> Extract Media ID ->
                                                        Get Media URL ->
                                                        Download Media ->
                                                        Upload to Supabase
                                                        Storage -> Attach
                                                        Files -> Clear
                                                        Conversation State
                    conversation_save_and_reply        -> Save Conversation
                                                        State
                    conversation_clear_and_reply       -> Clear Conversation
                                                        State
                    (fallback)           -> Format Unknown Reply
                  -> all branches converge on:
                       Format Reply  (Code node, plain JS -- builds the
                                      WhatsApp text from command + args +
                                      the last backend/Data-Table response)
                    -> Send WhatsApp Reply
```

| Node | Type | Role |
|---|---|---|
| WhatsApp Trigger | `whatsAppTrigger` | Entry point for all inbound WhatsApp traffic. |
| Is Incoming Message? | `filter` | Drops non-message webhook payloads (delivery/read receipts). |
| Get Conversation State | `dataTable` (get) | Reads the employee's in-progress conversation row, if any -- see "Conversation state Data Table" below. |
| Parse Command | `code` | Deterministically extracts `{command, args, parseError}`, stage-aware -- see "Command parsing" below. |
| Has Parse Error? | `if` | Routes a bad/incomplete message straight to a plain-text error reply. |
| Route by Command | `switch` (rules, 16 cases + `extra` fallback) | Sends the parsed command to exactly one backend call, or a Data Table save/clear. |
| Extract Media ID | `set` | Pulls the WhatsApp media ID + target filename (`image.jpg`/`design.dxf`) for the `attach`/`attach_from_conversation` branches. |
| Get Media URL | `whatsApp` (media, mediaUrlGet) | Resolves a temporary download URL for the media ID. |
| Download Media | `httpRequest` | Downloads the file binary from WhatsApp. |
| Upload to Supabase Storage | `httpRequest` | Uploads the binary to `Quotations/{quotation_number}/...` in the `quotations` bucket. |
| Edit/Duplicate Quotation, Attach Files, Update Material Rate By Name, Search Quotations, Get Quotation, Generate Quotation PDF, Set Selling Price, Record Actual Amount, Get Dashboard, Create Quotation From Conversation, Estimate Quotation, Set Selling Price (Conversation), Record Actual Amount (Conversation) | `httpRequest` | One plain HTTP call per command -- see "Backend calls" below. |
| Quotation Created OK? / Estimate OK? | `if` | Branches on whether `create_quotation_from_conversation`/`estimate_from_conversation`'s backend call 404'd on an unknown material (`neverError: true` is set on both HTTP nodes so a 404 flows through as data, not a workflow error) -- true continues normally, false rolls the conversation back to re-ask Material. |
| Save/Clear Conversation State | `dataTable` (upsert/deleteRows) | Persists or clears the employee's conversation row for the guided flow's plain "ask another question" and terminal turns. |
| Save State After Quotation Created / After Material Not Found / After Price / After Charged | `dataTable` (upsert) | Advances the conversation row's `stage` after a successful conversational backend call (to `awaiting_price`, back to `collecting` with `material_name` cleared, to `awaiting_charged_choice`, or to `awaiting_image_choice`, respectively). |
| Aggregate Search Results | `aggregate` | Collapses Search Quotations' array response into one `{results: [...]}` item so one WhatsApp message covers all matches. |
| Needs PDF Generation? | `if` | For `GET PDF`, only calls Generate Quotation PDF if `pdf_url` is still empty (reuses a cached PDF otherwise). |
| Format Error Reply / Format Unknown Reply | `set` | Plain-text replies for parse errors / unrecognized commands. |
| Format Reply | `code` | Shared reply builder for every successful command -- reads `Parse Command`'s `command`/`args` plus the last backend/Data-Table response. |
| Send WhatsApp Reply | `whatsApp` (message, send) | Sends the final `output` back to the sender. |

### Command parsing (no AI/LLM)

"Parse Command" implements the exact syntax documented in
[`architecture.md`](architecture.md#whatsapp-command-syntax). It first
checks whether media just arrived while a conversation is waiting for an
image, then whether the first line is `NEW QUOTATION`/`ESTIMATE`
((re)starting a guided flow), then whether a conversation row already
exists for this employee phone (in which case the message is validated as
the answer to whichever field/question is pending, with `Back`/`Cancel`/
`Restart` recognized at any point), and only falls through to the fixed
legacy command table -- one of `ATTACH` / `UPDATE RATE` / `SEARCH` /
`GET PDF` / `GET DXF` / `GET IMAGE` / `EDIT` / `PRICE` / `CHARGED` /
`DUPLICATE` / `DASHBOARD` (case-insensitive prefix match), plus the old
one-shot multi-line `NEW QUOTATION`/`PRICE <number> <price>`/`CHARGED
<number> [amount]` syntax -- when no conversation is active. Remaining
lines in any branch are split on the first `:` into a label/value map,
with an alias list per field (e.g. `waste%`, `waste %`, and `waste` all
resolve to the same field) so minor phrasing differences don't break
parsing. `PRICE <number> <price>` and `CHARGED <number> [amount]` pull two
inline tokens off the first line via a `trailingTokens` helper
(`trailingToken` only returns one). `Length`/`Width` accept a bare number
(defaults to feet) or a number followed by `ft`/`feet`/`'`/`in`/`inch`/
`inches`/`"`, parsed by `parseLengthField` into `{value, unit}` -- reused
by both the guided flow's Length/Width questions and the legacy `EDIT`
command. Required-field validation happens here too -- a missing/invalid
field produces a specific, human-readable `parseError` string (never a
stack trace) for the legacy path, or a plain re-ask reply for the guided
flow; neither ever reaches the Switch with bad data.

### Backend calls

All `httpRequest` nodes (base URL `https://cnc-shop-copilot.onrender.com`,
credential `httpHeaderAuth` "Header Auth account", header `X-Employee-Phone`
= the sender's number):

| Node | Endpoint | Command |
|---|---|---|
| Create Quotation From Conversation | `POST /api/v1/quotations` | `create_quotation_from_conversation` |
| Estimate Quotation | `POST /api/v1/quotations/estimate` | `estimate_from_conversation` |
| Attach Files | `PATCH /api/v1/quotations/{number}/files` | `attach` / `attach_from_conversation` |
| Update Material Rate By Name | `PATCH /api/v1/materials/by-name/{name}/rates` | `update_rate` |
| Search Quotations | `GET /api/v1/quotations` | `search` |
| Get Quotation | `GET /api/v1/quotations/{number}` | `get_quotation_field` |
| Generate Quotation PDF | `POST /api/v1/quotations/{number}/pdf` | `get_quotation_field` (only if `pdf_url` missing) |
| Edit Quotation | `PATCH /api/v1/quotations/{number}` | `edit` |
| Set Selling Price | `PATCH /api/v1/quotations/{number}/price` | `price` (legacy one-shot) |
| Set Selling Price (Conversation) | `PATCH /api/v1/quotations/{number}/price` | `set_price_from_conversation` |
| Record Actual Amount | `PATCH /api/v1/quotations/{number}/charged` | `charged` (legacy one-shot) |
| Record Actual Amount (Conversation) | `PATCH /api/v1/quotations/{number}/charged` | `record_charged` |
| Duplicate Quotation | `POST /api/v1/quotations/{number}/duplicate` | `duplicate` |
| Get Dashboard | `GET /api/v1/admin/reports/dashboard` | `dashboard` |

Note: `new_quotation` no longer exists as a command -- `NEW QUOTATION`
always starts (or continues) the guided conversation now; the old one-shot
multi-line message is still accepted, but it's parsed as a pre-filled
guided conversation (see `docs/architecture.md#whatsapp-command-syntax`),
not a separate code path.

### Credentials used

| Credential name | Type | Used by |
|---|---|---|
| WhatsApp OAuth account | `whatsAppTriggerApi` | WhatsApp Trigger |
| WhatsApp account | `whatsAppApi` | Get Media URL, Download Media, Send WhatsApp Reply |
| Supabase Storage | `httpBearerAuth` | Upload to Supabase Storage (plus a manually-added `apikey` header, left blank in source, filled in only inside n8n -- Supabase Storage's REST API needs both) |
| Header Auth account | `httpHeaderAuth` | All 14 backend `httpRequest` nodes |

No Gemini/LLM credential exists anywhere in this workflow anymore.

### Conversation state Data Table

`whatsapp_conversation_state` (Data Table id `9eX1YiC7AtBP1TpG`, project
`hxdgcw7r12jxTIWn`) is the guided flow's only memory. n8n executions are
stateless per webhook call -- nothing survives from one incoming WhatsApp
message to the next inside the workflow itself -- so "which question is
the employee on, and what have they answered so far" has to live somewhere
external. This table is that "somewhere": one row per employee phone
number, read at the start of every execution (`Get Conversation State`)
and written or deleted at the end of it (`Save Conversation State` /
`Clear Conversation State`, plus the four `Save State After ...` nodes that
advance `stage` after a successful conversational backend call).

| Column | Type | Purpose |
|---|---|---|
| `employee_phone` | string | Key -- the WhatsApp sender's phone number; at most one row per employee. |
| `stage` | string | Which question is currently pending: `collecting` \| `awaiting_buffer_choice` \| `awaiting_buffer_amount` \| `awaiting_price` \| `awaiting_charged_choice` \| `awaiting_charged_amount` \| `awaiting_image_choice` \| `awaiting_image`. |
| `mode` | string | `quotation` (full `NEW QUOTATION` flow) or `estimate` (the lighter, never-persisted `ESTIMATE` flow). |
| `quotation_number` | string | Set once a real quotation exists (empty in `estimate` mode, and empty for `quotation` mode too until the buffer question is answered and the quotation is actually created). |
| `answers_json` | string | JSON blob of the fields collected so far for the current turn's mode/field list. |
| `last_field` | string | Which field was just asked -- drives `Back`'s "undo the most recent answer" and re-asking after a failed validation. |

The row is deleted (not just left `stage: 'idle'`) as soon as the
conversation reaches a terminal point -- `Cancel`, finishing the image-
upload step, or skipping it -- so a stale/abandoned conversation can't
silently intercept a later, unrelated message from the same employee as if
it were still an answer to an old question.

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
- **The conversational guided-flow redesign described above (the guided
  `NEW QUOTATION`/`ESTIMATE` flow, the two new backend calls, and the
  `whatsapp_conversation_state` Data Table) is code-complete and
  task-scoped-reviewed, but has not yet been deployed or live-tested** --
  the backend redeploy, pushing the reworked `assistant.ts` to the live
  workflow, and a full live-WhatsApp pass (guided flow, `Back`/`Cancel`/
  `Restart`, material-not-found recovery, the round-up buffer, the Same/
  More/Less charged question, image upload, and `ESTIMATE` mode) are all
  deliberately deferred until after this branch merges. See
  [`PROJECT_STATE.md`](PROJECT_STATE.md) and [`TODO.md`](TODO.md).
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
