# Conversational WhatsApp Assistant — Design

## Context and constraints

The live WhatsApp assistant (`n8n/workflows/assistant.ts`, workflow `tByLqeM4r0toaea9`) is command-based: an employee types a keyword (`NEW QUOTATION`, `PRICE Q0007 120`, etc.) plus a multi-line `Label: value` block in a single message. The calculations, Excel export, PDF generation, and every FastAPI endpoint are correct and must not change. The problem is purely UX: employees have to remember command syntax and fill in several fields at once.

**Explicit constraints from the user:**
- Do not rewrite the application. Do not change backend architecture, existing APIs, database/Excel logic, quotation calculations, weight calculations, or project structure *unless absolutely necessary*.
- Only two backend additions are judged necessary for this redesign (both called out explicitly below) — everything else lives in n8n.
- Preserve every existing capability: weight/waste/pricing/break-even/profit calculations, Excel storage, image upload, PDF generation, all existing commands.

**Scope for this redesign** (confirmed with the user):
- Convert only `NEW QUOTATION` → pricing → image upload into a guided, one-question-at-a-time conversation.
- `SEARCH`, `UPDATE RATE`, `EDIT`, `DUPLICATE`, `DASHBOARD`, `GET PDF/DXF/IMAGE`, standalone `ATTACH <number>`, and even the old one-shot multi-line `NEW QUOTATION`/`PRICE`/`CHARGED` syntax all keep working exactly as they do today, untouched, as a fallback.

## Architecture overview

No changes to the FastAPI backend's structure, and (with the two exceptions below) no changes to its logic. All new behavior lives in `assistant.ts` plus one new n8n Data Table used purely as conversation memory (n8n executions are stateless per webhook call, so *something* has to persist "which question are we on" between messages).

```
WhatsApp Trigger → Is Incoming Message? → Get Conversation State (Data Table)
  → Parse Command (reworked into a small state machine, still plain JS, no AI)
  → Route by Command (Switch — existing legacy cases + new conversational ones)
  → [existing backend calls, unchanged, plus the two new ones below] → Format Reply → Send WhatsApp Reply
```

`Parse Command` becomes stage-aware: it reads the employee's in-progress conversation row (if any) alongside the incoming message and decides whether the message is a legacy command, the `NEW QUOTATION`/`ESTIMATE` trigger, or the answer to whatever question is currently pending.

## Conversation state (n8n Data Table)

Table `whatsapp_conversation_state`, one row per employee phone number, deleted when idle:

| Column | Type | Purpose |
|---|---|---|
| `employee_phone` | string | key |
| `stage` | string | `collecting` \| `awaiting_buffer_choice` \| `awaiting_buffer_amount` \| `awaiting_price` \| `awaiting_charged_choice` \| `awaiting_charged_amount` \| `awaiting_image_choice` \| `awaiting_image` |
| `mode` | string | `quotation` \| `estimate` — which flow this row belongs to |
| `quotation_number` | string | set once a real quotation is created (never set in `estimate` mode) |
| `answers_json` | string | JSON blob of fields collected so far |
| `last_field` | string | which field was just asked (drives `Back` and validation re-asks) |

### Field order

- **`quotation` mode**: `customer_name → material_name → length → width → thickness → quantity → waste_percent`, then the buffer question, then the calculation/summary, then price, then the charged question, then image upload.
- **`estimate` mode**: `material_name → length → width → thickness → waste_percent` (no Customer Name, no Quantity — quantity only matters once a job is priced, which estimate mode never does), then the buffer question, then the summary. Nothing is persisted; no quotation number is consumed.

Each turn: the incoming reply is validated against `last_field`'s rule, merged into `answers_json`, and the state machine finds the next field in the mode's list that's still missing and asks for it. When none remain, it proceeds to the buffer question below.

**Bonus (no extra cost)**: pasting the entire old-style multi-line `NEW QUOTATION` message (keyword + all `Label: value` lines at once) still works — it just finds zero missing fields immediately and proceeds straight to the buffer question / creation. Existing muscle memory isn't broken.

### Keywords recognized at any stage (both modes)

- **Back** — undo the most recently answered field, re-ask it. If nothing has been answered yet, behaves like Cancel.
- **Cancel** — clear the conversation row. If a real quotation already exists unpriced (i.e. cancelling during `awaiting_price` or later), the reply mentions its number so it isn't orphaned-feeling.
- **Restart** — Cancel, then immediately re-ask the first field of the same mode.

### Material-not-found recovery

If the backend call that consumes the collected fields 404s on an unknown material — `POST /quotations` in `quotation` mode, `POST /quotations/estimate` in `estimate` mode — that's caught gracefully (via `continueOnFail`/error-output branching on that HTTP node, a new pattern not used elsewhere in this workflow) and the state rolls back to `material_name`, re-asking with an error message, instead of crashing the execution. Both modes use the same `MaterialRepository.get_by_name_ci` lookup, so the failure mode and recovery are identical.

### Other commands mid-flow

If the employee sends a different command (e.g. `SEARCH`) while a conversation is active, it's treated as an off-script answer to the current question ("I didn't understand that — please enter the Material name."). They must `Back`/`Cancel`/`Restart` or finish first. A fresh `NEW QUOTATION`/`ESTIMATE` mid-flow auto-cancels whatever was in progress and starts over.

## Validation rules

Reusing the existing `parseNumber`/`parseLengthField` helpers already in `assistant.ts`:

| Field | Rule | Error message |
|---|---|---|
| Customer Name | non-empty | "Please enter the customer name." |
| Material | non-empty (existence checked at creation) | "Please enter the material name." |
| Length / Width | number, optional `ft`/`in` suffix, > 0 | "Please enter a valid length, e.g. `5 ft` or `60 in`." |
| Thickness | number > 0 | "Thickness must be greater than zero." |
| Quantity | whole number > 0 | "Quantity must be a whole number greater than zero." |
| Waste % | number, 0 ≤ x < 100 | "Waste % must be between 0 and 100." |
| Round-up amount | number > 0 (only asked if they said Yes) | "Please enter a positive amount." |
| Selling Price/kg | number > 0 | "Selling price must be a positive number." |
| Charged amount | number > 0 (only asked if More/Less) | "Please enter a positive amount." |

## Reply flow (quotation mode)

```
Welcome 👋 Let's create a quotation.
Please enter the customer name.
```
… one question per turn through Waste%, then, in both modes:
```
Would you like to round up the base cost? (Yes/No)
```
If Yes → `"By how much per kg?"` → amount → applied. Then (quotation mode only):
```
✅ Quotation Created
Number: Q0009
Material: Mild Steel
Estimated Weight Before Waste: 52.5 kg
Waste (12%): 6.3 kg
Final Estimated Weight: 46.2 kg
Original Sheet Cost: ₹4200.72
Break-even Cost Per Kg: ₹95.91

Enter Selling Price Per Kg
```
No engineering values (Area, Volume, unit conversions, density) are ever shown — they're still computed internally, exactly as today.

After a price reply:
```
Quotation Generated
Selling Price Per Kg: ₹100.00
Final Estimated Weight: 46.2 kg
Final Amount: ₹4620.00
Estimated Profit: ₹419.28

Did you charge less or more than this amount?
Reply: Same / More / Less / Not yet
```
- **Same** → records the charged amount as exactly the Final Amount (difference = 0).
- **More/Less** → "Enter the actual amount charged:" → records it, difference computed automatically.
- **Not yet** → skipped; the quotation stays as-is. Can still be recorded later via the existing (now unadvertised, still functional) `CHARGED <number> <amount>` command.

Then:
```
Would you like to upload the design image?
Reply Yes or Skip
```
- **Yes** → `"Send the image now."` → the very next image/document message (no caption needed) is attached to the active quotation via the existing media pipeline. → `"Saved! ✅"` → idle.
- **Skip** → `"All done! ✅"` → idle.

## Reply flow (estimate mode)

Triggered by a second keyword, `ESTIMATE`, alongside `NEW QUOTATION`. Discoverable (not memorized) via the idle/welcome message mentioning both options. Asks Material → Length → Width → Thickness → Waste% (no Customer, no Quantity), then the same round-up question, then:
```
Estimated Final Weight: 46.2 kg
Estimated Break-even Cost Per Kg: ₹95.91
```
Nothing is saved: no quotation number, no Excel row, no database record, no PDF.

## Backend changes (the two deliberate exceptions)

Both are small, additive, and reuse existing pure functions — no new tables, no migrations.

### 1. `POST /api/v1/quotations/estimate`

A stateless calculator. Request: `material_name, length_value, length_unit, width_value, width_unit, thickness, waste_percent, breakeven_buffer_amount?`. Reuses the exact same functions in `quotation_calculations.py` and `MaterialRepository.get_by_name_ci` (same 404-if-unknown behavior) — zero duplicated math. No DB write, no Excel row, no PDF, no quotation number consumed. Response includes the full breakdown; the WhatsApp reply only ever surfaces Final Estimated Weight + Break-even Cost Per Kg.

### 2. Optional break-even buffer on quotation creation/edit

`QuotationCreateFlat`/`QuotationUpdate` gain an optional `breakeven_buffer_amount: Decimal | None` (flat ₹/kg, not a percentage — confirmed with the user). When present, `QuotationService` adds it to the result of `calculate_breakeven_cost_per_kg(...)` **before** storing it in `subtotal` (the existing "Break-even Cost Per Kg" column — no new column needed). This is a genuine pricing-logic change, made deliberately and explicitly at the user's request, after flagging the tension with their own "don't touch pricing logic" instruction.

**Confirmed scope of the buffer:**
- Only `subtotal` (Break-even Cost Per Kg) is affected. `material_cost` (Original Sheet Cost) is never touched — it's the true material cost, not adjustable.
- **Profit Amount stays computed against the true, unbuffered Original Sheet Cost** (`final_quotation_amount - (material_cost × quantity)`), exactly as today. The buffer is a negotiating floor shown to the employee; it never redefines what "profit" means. (User had no preference between the two options here; this is the recommended default, called out for visibility.)
- The buffer is a per-quotation choice (asked conversationally every time), not a per-material setting — the existing `Material.profit_margin` column is *not* reused or repurposed for this.
- Wording is deliberately non-obvious ("round up the base cost") since WhatsApp messages may be visible to or read aloud to the customer; nothing in the bot's text says "buffer," "negotiate," or "markup."

## What's explicitly unaffected

- `quotation_calculations.py`'s weight/waste/cost formulas — untouched (the buffer is applied *after* `calculate_breakeven_cost_per_kg` returns, not inside it).
- Excel export format/columns, PDF layout, Supabase Storage integration, `pricing_model` discriminator, `legacy_v1` handling — untouched.
- Every existing endpoint's request/response shape — untouched, except the two additive changes above.
- All existing WhatsApp commands (`SEARCH`, `UPDATE RATE`, `EDIT`, `DUPLICATE`, `DASHBOARD`, `GET PDF/DXF/IMAGE`, standalone `ATTACH`, and the old one-shot `NEW QUOTATION`/`PRICE`/`CHARGED` syntax) — untouched, remain fully functional.

## Rollout plan

1. Backend: add the estimate endpoint (schema + service method + route) and the `breakeven_buffer_amount` field to the create/update path. Tests, pytest, ruff. No migration required.
2. n8n: create the `whatsapp_conversation_state` Data Table; rework `Parse Command`/`Format Reply` into the state machine described above; add Data-Table read/write nodes; extend `Route by Command`.
3. Deploy backend to Render; push the reworked `assistant.ts` to the live workflow via `update_workflow` + `publish_workflow` (same process as recent deploys) — not a new workflow, so the WhatsApp webhook is never at risk.
4. Live-test: full guided quotation (incl. Back/Cancel/Restart, material-not-found recovery, round-up buffer, Same/More/Less charged question, image upload) and `ESTIMATE` mode, over real WhatsApp.
5. Confirm every old command/syntax still works unchanged.
