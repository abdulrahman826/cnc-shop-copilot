# TODO / Recommended Next Steps

Derived from [`PROJECT_STATE.md`](PROJECT_STATE.md)'s "what hasn't been
verified yet" and "known issues" sections. Roughly in priority order --
reprioritize as needed.

## 1. Deploy and configure the dimension-based redesign -- DONE
- [x] Deploy the updated backend code to Render (dimension-based fields,
      `PATCH .../price` and `PATCH .../charged` routes).
- [x] Run the new Alembic migration
      (`7a4d9e2f6c31_add_dimension_based_weight_fields`) against the live
      Supabase database -- purely additive, no changes to `materials`.
      Verified: 5 pre-existing rows intact, all new columns `NULL`.
- [x] Push the updated `assistant.ts` to the live n8n workflow
      (`tByLqeM4r0toaea9`) via `update_workflow` (atomic ops, since the
      live workflow holds the WhatsApp webhook) + `publish_workflow`.
      The two new HTTP nodes (Set Selling Price, Record Actual Amount)
      needed a follow-up `setNodeCredential` call -- `addNode`'s inline
      `credentials` field was silently skipped during auto-assignment.
- [x] Verified live via direct API calls: `NEW QUOTATION` (unpriced,
      weight/cost breakdown matches hand calculation) -> `PRICE`
      (`final_total`/`profit_amount` correct, PDF generated in Supabase
      Storage) -> `CHARGED` (`amount_difference` correct); `CHARGED`
      before `PRICE` correctly rejected with 422.
- The Supabase `quotations` bucket, its `apikey` header, and Render's
  `SUPABASE_URL`/`SUPABASE_SERVICE_ROLE_KEY`/`SUPABASE_QUOTATIONS_BUCKET`
  env vars were already set up for the prior formula-only redesign and
  needed no changes here.

## 2. Live-test the dimension-based WhatsApp flow (deployed and API-verified; not yet tried over real WhatsApp)
- [ ] `NEW QUOTATION` with Length/Width/Thickness/Quantity/Waste% --
      confirm the reply's Area/Volume/Weight-before-waste/Waste-weight/
      Final-estimated-weight/Original-sheet-cost/Break-even-cost-per-kg
      match hand calculation, and the quotation is created unpriced (no
      grand total, no PDF yet).
- [ ] A deliberately incomplete/malformed `NEW QUOTATION` (missing
      field, bad length unit) -- confirm a clean, specific error reply.
- [ ] `PRICE <number> <selling_price_per_kg>` -- confirm Final Quotation
      Amount/Profit compute correctly and a PDF is generated for the
      first time.
- [ ] `CHARGED <number>` sent **before** `PRICE` -- confirm a clean 422
      rejection, not a crash; then `CHARGED <number>` (both with and
      without an inline amount) **after** `PRICE`.
- [ ] `ATTACH <number>` with an image, confirm it lands at
      `Quotations/Q000X/image.jpg` and the quotation's `image_url`
      updates.
- [ ] `UPDATE RATE` for an existing material -- confirm it updates
      `purchase_rate` (not `selling_rate`).
- [ ] `SEARCH` matching both a new `Q000X` row and a legacy `Q-2026-####`
      row.
- [ ] `GET PDF` for both a new (priced) and a legacy quotation (confirm
      the layout branches correctly).
- [ ] `EDIT` before pricing (confirm weight/cost recompute, still
      unpriced) and after pricing (confirm the final amount recomputes
      too) -- and confirm the Excel workbook row updates in place rather
      than duplicating (this was a real bug class: Quotation Number
      moved from column 1 to column 2 in the new 26-column header).
- [ ] `DUPLICATE` of both an unpriced and a priced quotation.
- [ ] `DASHBOARD` from the admin number and from a non-admin number
      (confirm a clean rejection, not a crash).
- [ ] Confirm `monthly-admin-report.ts`'s existing schedule still runs
      correctly (unaffected by this redesign, but shares
      `admin_report_service.py`).

## 3. Deploy and live-test the conversational guided-flow redesign (code-complete, deploy/live-test deferred to after this branch merges)

See [`PROJECT_STATE.md`](PROJECT_STATE.md#conversational-guided-flow-redesign-most-recent-major-change----code-complete-not-yet-deployed)
and the design spec/plan for full context. All implementation tasks are
committed and reviewed; nothing below has been started yet.

- [ ] Deploy the updated backend to Render (`breakeven_buffer_amount` on
      `POST/PATCH /quotations`, new `POST /quotations/estimate` route) --
      no migration needed, both changes are columnless/in-memory.
- [ ] Push the reworked `assistant.ts` to the live n8n workflow
      (`tByLqeM4r0toaea9`) via `update_workflow` (atomic ops, since the
      live workflow holds the WhatsApp webhook) + `publish_workflow`,
      same process as the dimension-based redesign's deploy.
- [ ] Confirm the `whatsapp_conversation_state` Data Table
      (`9eX1YiC7AtBP1TpG`, project `hxdgcw7r12jxTIWn`) is reachable from
      the published workflow (it already exists -- created ahead of this
      implementation work).
- [ ] Live-test the guided `NEW QUOTATION` flow end-to-end: each field
      prompt in order, a deliberately invalid answer at each step (confirm
      a clean re-ask, not a crash), `Back` (undo one field), `Cancel`
      (confirm the row clears), `Restart`, and a material name that
      doesn't exist (confirm it rolls back to re-ask Material).
- [ ] Live-test the round-up buffer question (Yes -> amount -> applied to
      Break-even Cost Per Kg only, never `material_cost`; No -> skipped)
      on both `NEW QUOTATION` and `ESTIMATE`.
- [ ] Live-test the Same/More/Less/Not yet charged question after pricing,
      and confirm `Not yet` leaves the quotation recordable later via the
      standalone `CHARGED <number> <amount>` command.
- [ ] Live-test the image-upload question (Yes -> send an image with no
      caption -> attached; Skip -> ends cleanly).
- [ ] Live-test `ESTIMATE` mode end-to-end (Material -> Length -> Width ->
      Thickness -> Waste% -> buffer question -> summary) and confirm
      nothing is persisted (no quotation number, no Excel row, no PDF).
- [ ] Confirm every legacy command/syntax still works unchanged over real
      WhatsApp: `SEARCH`, `UPDATE RATE`, `EDIT`, `DUPLICATE`, `DASHBOARD`,
      `GET PDF/DXF/IMAGE`, standalone `ATTACH`, and the old one-shot
      multi-line `NEW QUOTATION`/`PRICE`/`CHARGED` syntax (including the
      "paste everything at once" shortcut inside the guided flow).
- [ ] Send an unrelated command (e.g. `SEARCH`) while a guided conversation
      is active and confirm it's treated as an off-script answer, not
      silently dropped or crashed.

## 4. Doc / housekeeping cleanup
- [ ] Confirm in n8n Cloud whether "Header Auth account"
      (`assistant.ts`) and "CNC Backend API Key" (`monthly-admin-report.ts`)
      are the same credential object or accidental duplicates; document
      whichever is true.
- [ ] Decide whether to clean up the now-unused `design-uploads` Supabase
      Storage bucket (nothing writes to it anymore after the redesign).
- [ ] `backend/app/config/settings.py`'s `secret_key` is declared but
      unused -- either wire it up for something or remove it if confirmed
      dead.
- [ ] Fix the pre-existing UTC/local date mismatch in
      `QuotationRepository.count_for_date()` (used by the dashboard's
      `today_quotations`) -- compares a UTC-stored `created_at` against
      `date.today()` (local time), so it can misfire near
      midnight/timezone boundaries. Unrelated to either pricing redesign;
      already flagged as a separate follow-up task.
- [ ] Revisit the WhatsApp command/reply language simplification the user
      asked for earlier (shorter field labels, plainer bot replies) --
      discussed but never finalized, since both pricing redesigns took
      priority. Should wait until the dimension-based formula is
      confirmed stable in production.
- [ ] Set up the WhatsApp permanent System User token (the user
      explicitly asked for this once the formula work settled) -- still
      open; the assistant currently runs on a temporary ~24h token that
      needs manual refreshing.

## 5. Phase 8 -- Testing & CI
- [ ] Add a CI pipeline (none exists yet -- no `.github/workflows/` or
      equivalent) that at minimum runs `pytest` and `ruff check` on push.
- [ ] Consider a fixture-seeded local Postgres (docker-compose) test lane
      in addition to the current SQLite-based unit tests, to catch
      Postgres-specific issues (e.g. the new migration) before they reach
      the live database.
