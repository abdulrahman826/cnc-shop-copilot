# Conversational WhatsApp Assistant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Convert the WhatsApp assistant's `NEW QUOTATION` → pricing → image-upload flow from a command/field-block syntax into a guided, one-question-at-a-time conversation, plus an `ESTIMATE` (never-persisted) mode and an optional break-even buffer — while leaving every other command, every calculation, Excel export, and PDF generation completely unchanged.

**Architecture:** All conversation memory lives in a new n8n Data Table (`whatsapp_conversation_state`, id `9eX1YiC7AtBP1TpG`, already created in project `hxdgcw7r12jxTIWn`) — n8n executions are stateless per webhook call, so this is what remembers "which question are we on" between messages. `Parse Command` becomes a small state machine that reads this table and decides whether the incoming message is a legacy command, a fresh trigger, or the answer to the pending question. Two small, additive FastAPI endpoints/fields support this (a stateless estimate endpoint and an optional buffer field) — everything else in the backend is untouched.

**Tech Stack:** FastAPI/SQLAlchemy/Pydantic (backend, unchanged stack), n8n Workflow SDK + n8n Data Table (conversation state), pytest/ruff (backend tests).

## Global Constraints

- Do not change `quotation_calculations.py`'s formulas. The buffer is applied *after* `calculate_breakeven_cost_per_kg()` returns, never inside it.
- Do not change Excel export format/columns, PDF layout, Supabase Storage integration, or the `pricing_model` discriminator.
- Every existing WhatsApp command and syntax (`SEARCH`, `UPDATE RATE`, `EDIT`, `DUPLICATE`, `DASHBOARD`, `GET PDF/DXF/IMAGE`, standalone `ATTACH <number>`, legacy one-shot `PRICE <number> <amount>` / `CHARGED <number> [amount]`) must keep working unchanged.
- `Profit Amount` is always computed against the true, unbuffered `material_cost` (Original Sheet Cost) — never against the buffered break-even figure.
- The design spec is at `docs/superpowers/specs/2026-07-31-conversational-whatsapp-assistant-design.md` — refer back to it for the "why" behind any decision below.
- Full path prefix for all backend file references: `C:\Users\rehan\OneDrive\Desktop\CNC\backend\`. Full path prefix for n8n: `C:\Users\rehan\OneDrive\Desktop\CNC\n8n\workflows\`.
- Live backend: `https://cnc-shop-copilot.onrender.com`. Live n8n workflow: `tByLqeM4r0toaea9`. Live Supabase project ref: `zqjvysgidjvdyvxgpfxy`.
- Render's auto-deploy on git push has been unreliable this session — every backend deploy has needed a manual "Deploy latest commit" click from the Render dashboard. Budget for that in Task 3.

---

### Task 1: Optional break-even buffer on quotation creation/edit

**Files:**
- Modify: `app/schemas/quotation.py`
- Modify: `app/services/quotation_service.py`
- Test: `tests/test_quotation_api.py`

**Interfaces:**
- Consumes: `calculate_breakeven_cost_per_kg` (existing, `app/services/quotation_calculations.py`) — unchanged signature.
- Produces: `QuotationCreateFlat.breakeven_buffer_amount: Decimal | None` and `QuotationUpdate.breakeven_buffer_amount: Decimal | None` — consumed by Task 4's n8n node config (the field name n8n will send in `jsonBody`).

- [ ] **Step 1: Write the failing test**

Add to `tests/test_quotation_api.py`, right after `test_create_quotation_with_unknown_material_returns_404`:

```python
def test_create_quotation_with_breakeven_buffer_amount(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")

    body = _create_quotation(api_client, breakeven_buffer_amount="10.00")

    assert body["subtotal"] == "76.67"  # BREAKEVEN_COST_PER_KG "66.67" + 10.00 buffer
    assert body["material_cost"] == ORIGINAL_SHEET_COST  # unaffected by the buffer


def test_edit_quotation_before_pricing_applies_breakeven_buffer_amount(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session, name="Mild Steel")
    body = _create_quotation(api_client)

    response = api_client.patch(
        f"/api/v1/quotations/{body['quotation_number']}",
        json={"breakeven_buffer_amount": "5.00"},
        headers=HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["subtotal"] == "71.67"  # "66.67" + 5.00
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv\Scripts\python -m pytest tests/test_quotation_api.py -k breakeven_buffer -v`
Expected: FAIL — `pydantic.error_wrappers.ValidationError` or `KeyError`/assertion mismatch, since `breakeven_buffer_amount` isn't a recognized field yet and `subtotal` is still `"66.67"`.

- [ ] **Step 3: Add the field to both schemas**

In `app/schemas/quotation.py`, in `QuotationCreateFlat`, add this field right after `original_sheet_weight_manual`:

```python
    breakeven_buffer_amount: Decimal | None = Field(
        default=None,
        gt=0,
        description="Flat amount per kg added to the calculated break-even cost before it's stored.",
    )
```

In `QuotationUpdate`, add the same field (still optional, same constraints) right after its `original_sheet_weight_manual` field:

```python
    breakeven_buffer_amount: Decimal | None = Field(default=None, gt=0)
```

- [ ] **Step 4: Apply the buffer in the service layer**

In `app/services/quotation_service.py`, the top of the file already imports `from decimal import Decimal`. Change that import line to also bring in `ROUND_HALF_UP`:

```python
from decimal import ROUND_HALF_UP, Decimal
```

Add a small private helper right after the `_UNPRICED_TOTAL` constant:

```python
_MONEY_QUANTIZE = Decimal("0.01")


def _apply_breakeven_buffer(subtotal: Decimal, buffer_amount: Decimal | None) -> Decimal:
    """Adds a flat per-kg amount to the break-even cost per kg -- applied after
    calculate_breakeven_cost_per_kg() returns, never inside it. Never touches
    material_cost (the true Original Sheet Cost) or profit calculations."""
    if buffer_amount is None:
        return subtotal
    return (subtotal + buffer_amount).quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)
```

In `create_quotation_v2`, right after the call to `self._compute_weight_and_cost(quotation, material)` (still before `self.quotations.create(quotation)`), add:

```python
        quotation.subtotal = _apply_breakeven_buffer(
            quotation.subtotal, payload.breakeven_buffer_amount
        )
```

In `update_quotation`, find the block:

```python
        self._compute_weight_and_cost(quotation, material)

        # The selling price itself never resets on a dimension/material edit,
```

and insert the buffer application between those two lines:

```python
        self._compute_weight_and_cost(quotation, material)
        quotation.subtotal = _apply_breakeven_buffer(
            quotation.subtotal, payload.breakeven_buffer_amount
        )

        # The selling price itself never resets on a dimension/material edit,
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `venv\Scripts\python -m pytest tests/test_quotation_api.py -k breakeven_buffer -v`
Expected: PASS (2 tests)

- [ ] **Step 6: Run the full backend suite + ruff**

Run: `venv\Scripts\python -m pytest -q` — expect 65 passed (63 existing + 2 new), 1 pre-existing unrelated flaky failure (`test_dashboard_aggregates_totals_and_recent_quotations`, a known UTC/local timezone issue, separately tracked — not caused by this change).
Run: `venv\Scripts\python -m ruff check .` — expect `All checks passed!`

- [ ] **Step 7: Commit**

```bash
git add app/schemas/quotation.py app/services/quotation_service.py tests/test_quotation_api.py
git commit -m "Add optional flat break-even cost buffer to quotation create/edit"
```

---

### Task 2: Stateless `POST /quotations/estimate` endpoint

**Files:**
- Modify: `app/schemas/quotation.py`
- Modify: `app/services/quotation_service.py`
- Modify: `app/routers/quotations.py`
- Test: Create `tests/test_quotation_estimate_api.py`

**Interfaces:**
- Consumes: `convert_length_to_meters`, `calculate_area_m2`, `calculate_volume_m3`, `calculate_weight_before_waste`, `calculate_waste_weight`, `calculate_final_estimated_weight`, `calculate_original_sheet_cost`, `calculate_breakeven_cost_per_kg` (all existing, `app/services/quotation_calculations.py`); `MaterialRepository.get_by_name_ci` (existing); `_apply_breakeven_buffer` (from Task 1, same file).
- Produces: `QuotationService.estimate(payload: QuotationEstimateRequest) -> QuotationEstimateResponse`, route `POST /api/v1/quotations/estimate` — consumed by Task 6's n8n "Estimate Quotation" node.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_quotation_estimate_api.py`:

```python
"""Tests for the stateless POST /quotations/estimate endpoint -- computes
the same weight/cost breakdown as quotation creation but never persists
anything (no DB row, no Excel sync, no quotation number consumed, no PDF).
Numbers match the worked example already used in test_calculations.py and
test_quotation_api.py (5ft x 4ft x 3mm mild steel, density 7.85, purchase
rate 60/kg, 10% waste)."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import User, UserRole

EMPLOYEE_PHONE = "+910000000050"
ADMIN_PHONE = "+910000000051"

_ESTIMATE_PAYLOAD = {
    "material_name": "Mild Steel",
    "length_value": "5",
    "length_unit": "feet",
    "width_value": "4",
    "width_unit": "feet",
    "thickness": "3",
    "waste_percent": "10",
}


def _seed_employee(db_session: Session) -> None:
    db_session.add(User(name="Employee", phone_number=EMPLOYEE_PHONE, role=UserRole.EMPLOYEE))
    db_session.commit()


def _seed_material(api_client: TestClient, db_session: Session) -> None:
    db_session.add(User(name="Admin", phone_number=ADMIN_PHONE, role=UserRole.ADMIN))
    db_session.commit()
    response = api_client.post(
        "/api/v1/materials",
        json={
            "name": "Mild Steel",
            "density": "7.85",
            "purchase_rate": "60.00",
            "selling_rate": "100.00",
            "profit_margin": "20.00",
        },
        headers={"X-Employee-Phone": ADMIN_PHONE},
    )
    assert response.status_code == 201


def test_estimate_matches_quotation_creation_breakdown(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session)

    response = api_client.post(
        "/api/v1/quotations/estimate",
        json=_ESTIMATE_PAYLOAD,
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["area_m2"] == "1.858061"
    assert body["volume_m3"] == "0.005574183"
    assert body["net_weight"] == "43.757"
    assert body["waste_weight"] == "4.376"
    assert body["effective_weight"] == "39.381"
    assert body["material_cost"] == "2625.42"
    assert body["breakeven_cost_per_kg"] == "66.67"


def test_estimate_applies_breakeven_buffer(api_client: TestClient, db_session: Session) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session)

    payload = {**_ESTIMATE_PAYLOAD, "breakeven_buffer_amount": "10.00"}
    response = api_client.post(
        "/api/v1/quotations/estimate",
        json=payload,
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert response.status_code == 200, response.text
    assert response.json()["breakeven_cost_per_kg"] == "76.67"
    assert response.json()["material_cost"] == "2625.42"  # buffer never touches this


def test_estimate_does_not_persist_anything(api_client: TestClient, db_session: Session) -> None:
    _seed_employee(db_session)
    _seed_material(api_client, db_session)

    api_client.post(
        "/api/v1/quotations/estimate",
        json=_ESTIMATE_PAYLOAD,
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )

    search_response = api_client.get(
        "/api/v1/quotations", headers={"X-Employee-Phone": EMPLOYEE_PHONE}
    )
    assert search_response.status_code == 200
    assert search_response.json() == []


def test_estimate_with_unknown_material_returns_404(
    api_client: TestClient, db_session: Session
) -> None:
    _seed_employee(db_session)

    payload = {**_ESTIMATE_PAYLOAD, "material_name": "Unobtainium"}
    response = api_client.post(
        "/api/v1/quotations/estimate",
        json=payload,
        headers={"X-Employee-Phone": EMPLOYEE_PHONE},
    )
    assert response.status_code == 404
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `venv\Scripts\python -m pytest tests/test_quotation_estimate_api.py -v`
Expected: FAIL — `404 Not Found` (route doesn't exist yet) on every test.

- [ ] **Step 3: Add the request/response schemas**

In `app/schemas/quotation.py`, add these two classes right after `QuotationSetPrice`:

```python
class QuotationEstimateRequest(BaseModel):
    """A stateless 'just show me the weight and price' calculator -- reuses
    the exact same pure functions as quotation creation, but never touches
    the database, Excel, or PDF, and consumes no quotation number. No
    Customer Name, no Quantity: Quantity only matters once a job is priced,
    which this mode deliberately never does."""

    material_name: str = Field(min_length=1, max_length=100)
    length_value: Decimal = Field(gt=0)
    length_unit: LengthUnit = Field(default="feet")
    width_value: Decimal = Field(gt=0)
    width_unit: LengthUnit = Field(default="feet")
    thickness: Decimal = Field(gt=0, description="millimetres")
    waste_percent: Decimal = Field(ge=0, lt=100)
    breakeven_buffer_amount: Decimal | None = Field(default=None, gt=0)


class QuotationEstimateResponse(BaseModel):
    material_name: str
    area_m2: Decimal
    volume_m3: Decimal
    net_weight: Decimal  # weight before waste
    waste_percent: Decimal
    waste_weight: Decimal
    effective_weight: Decimal  # final estimated weight
    material_rate: Decimal  # purchase rate used
    material_cost: Decimal  # original sheet cost, unaffected by any buffer
    breakeven_cost_per_kg: Decimal  # buffered if breakeven_buffer_amount was given
```

- [ ] **Step 4: Add the service method**

In `app/services/quotation_service.py`, add these imports to the existing `from app.services.quotation_calculations import (...)` block (it already imports several of these -- add only the ones not already present):

```python
from app.schemas.quotation import (
    QuotationChargedUpdate,
    QuotationCreateFlat,
    QuotationEstimateRequest,
    QuotationEstimateResponse,
    QuotationFileAttach,
    QuotationSearchParams,
    QuotationSetPrice,
    QuotationUpdate,
)
```

Add this method to `QuotationService`, right after `_compute_weight_and_cost`:

```python
    def estimate(self, payload: QuotationEstimateRequest) -> QuotationEstimateResponse:
        """Same formula as quotation creation, zero persistence: no DB row,
        no Excel sync, no PDF, no quotation number consumed."""
        material = self.materials.get_by_name_ci(payload.material_name)
        if material is None:
            raise NotFoundException(f"Material '{payload.material_name}' not found")

        length_m = convert_length_to_meters(payload.length_value, payload.length_unit)
        width_m = convert_length_to_meters(payload.width_value, payload.width_unit)
        area_m2 = calculate_area_m2(length_m, width_m)
        volume_m3 = calculate_volume_m3(area_m2, payload.thickness)
        weight_before_waste = calculate_weight_before_waste(volume_m3, material.density)
        waste_weight = calculate_waste_weight(weight_before_waste, payload.waste_percent)
        final_estimated_weight = calculate_final_estimated_weight(
            weight_before_waste, waste_weight
        )
        original_sheet_cost = calculate_original_sheet_cost(
            weight_before_waste, material.purchase_rate
        )
        breakeven_cost_per_kg = calculate_breakeven_cost_per_kg(
            original_sheet_cost, final_estimated_weight
        )
        breakeven_cost_per_kg = _apply_breakeven_buffer(
            breakeven_cost_per_kg, payload.breakeven_buffer_amount
        )

        return QuotationEstimateResponse(
            material_name=material.name,
            area_m2=area_m2,
            volume_m3=volume_m3,
            net_weight=weight_before_waste,
            waste_percent=payload.waste_percent,
            waste_weight=waste_weight,
            effective_weight=final_estimated_weight,
            material_rate=material.purchase_rate,
            material_cost=original_sheet_cost,
            breakeven_cost_per_kg=breakeven_cost_per_kg,
        )
```

- [ ] **Step 5: Add the router**

In `app/routers/quotations.py`, add `QuotationEstimateRequest` and `QuotationEstimateResponse` to the existing `from app.schemas.quotation import (...)` block, then add this route (placement doesn't matter -- it's a distinct static POST path, so there's no ordering conflict with `GET /{quotation_number}` or any other route):

```python
@router.post("/estimate", response_model=QuotationEstimateResponse)
def estimate_quotation(
    payload: QuotationEstimateRequest,
    db: Session = Depends(get_db),
) -> QuotationEstimateResponse:
    return QuotationService(db).estimate(payload)
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `venv\Scripts\python -m pytest tests/test_quotation_estimate_api.py -v`
Expected: PASS (4 tests)

- [ ] **Step 7: Run the full backend suite + ruff**

Run: `venv\Scripts\python -m pytest -q` — expect 69 passed, 1 known unrelated flaky failure.
Run: `venv\Scripts\python -m ruff check .` — expect `All checks passed!`

- [ ] **Step 8: Commit**

```bash
git add app/schemas/quotation.py app/services/quotation_service.py app/routers/quotations.py tests/test_quotation_estimate_api.py
git commit -m "Add stateless POST /quotations/estimate endpoint"
```

---

### Task 3: Deploy backend (no migration needed)

**Files:** none (deploy-only task)

**Interfaces:**
- Consumes: Tasks 1-2's committed backend changes.
- Produces: A live Render deployment serving `breakeven_buffer_amount` and `POST /quotations/estimate` — required before Task 6's n8n nodes can be live-tested.

- [ ] **Step 1: Push to origin**

```bash
git push origin main
```

- [ ] **Step 2: Trigger a Render deploy**

Render's auto-deploy on push has not been firing reliably this session. Go to the Render dashboard → the `cnc-shop-copilot` service → Manual Deploy → "Deploy latest commit". Wait for it to finish.

- [ ] **Step 3: Verify the new route is live**

Run:
```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST https://cnc-shop-copilot.onrender.com/api/v1/quotations/estimate -H "Content-Type: application/json" -d '{}'
```
Expected: `422` (route exists, request body validation failed because it's empty -- this confirms the route is registered). A `404` here means the deploy hasn't picked up the new commit yet; repeat Step 2.

- [ ] **Step 4: Confirm no data was created and no migration was needed**

No `alembic upgrade` step in this task on purpose -- neither Task 1 nor Task 2 added a column or table (the buffer is applied in-memory to the existing `subtotal` column; the estimate endpoint never writes to the database).

---

### Task 4: Rewrite `Parse Command` into the conversational state machine

**Files:**
- Modify: `assistant.ts` (in `n8n/workflows/`)

**Interfaces:**
- Consumes: `$('WhatsApp Trigger').item.json` (existing), `$('Get Conversation State').all()` (new node, wired in Task 6 -- until then this reference will be unresolved; that's fine, this task only edits the Code node's `jsCode` string, it doesn't need the graph wired yet to be internally correct).
- Produces: `{ command, args, parseError }` with the expanded command vocabulary consumed by Task 7's `Route by Command` switch: `attach`, `update_rate`, `search`, `get_quotation_field`, `edit`, `price`, `charged`, `duplicate`, `dashboard`, `create_quotation_from_conversation`, `estimate_from_conversation`, `set_price_from_conversation`, `record_charged`, `attach_from_conversation`, `conversation_save_and_reply`, `conversation_clear_and_reply`, `unknown`. `args.newState` (when `stateAction: 'save'`) always has the shape `{ employee_phone, stage, mode, quotation_number, answers_json, last_field }` -- these six keys are exactly the six Data Table columns Task 6's "Save Conversation State" node writes.

- [ ] **Step 1: Locate the current `Parse Command` node**

Open `n8n/workflows/assistant.ts` and find the `const parseCommand = node({...})` definition (its `jsCode` starts with `const message = $json.messages[0];`).

- [ ] **Step 2: Replace the entire `jsCode` string**

Replace everything between the opening backtick after `jsCode: \`` and the closing `` \`.trim() `` with:

```javascript
// ===================================================================
// Conversation-aware command parser (no AI/LLM). See n8n/workflows/README.md
// for the full guided-flow description. Legacy one-line commands (SEARCH,
// UPDATE RATE, EDIT, DUPLICATE, DASHBOARD, GET PDF/DXF/IMAGE, standalone
// ATTACH, and the old one-shot PRICE/CHARGED-by-number syntax) are parsed
// exactly as before and only reachable when no guided conversation is
// active for this employee.
// ===================================================================

const trigger = $('WhatsApp Trigger').item.json;
const message = trigger.messages[0];
const senderPhone = message.from;
const hasMedia = !!(message.image || message.document);
const rawText = hasMedia
  ? (message.image?.caption ?? message.document?.caption ?? '')
  : (message.text?.body ?? '');

const lines = rawText.split('\n').map(l => l.trim()).filter(l => l.length > 0);
const firstLine = lines[0] || '';
const firstLineUpper = firstLine.toUpperCase();
const trimmedWholeText = rawText.trim();

const stateRows = $('Get Conversation State').all().map(item => item.json);
const activeState = stateRows.length > 0 ? stateRows[0] : null;

function trailingToken(line, keywordLength) {
  const rest = line.slice(keywordLength).trim();
  return rest.length > 0 ? rest.split(/\s+/)[0] : null;
}

function trailingTokens(line, keywordLength) {
  const rest = line.slice(keywordLength).trim();
  return rest.length > 0 ? rest.split(/\s+/) : [];
}

const errors = [];

function parseNumber(value, label) {
  if (value === null || value === undefined) return null;
  const cleaned = String(value).replace(/[^0-9.\-]/g, '');
  const num = parseFloat(cleaned);
  if (Number.isNaN(num)) {
    errors.push(`"${label}" must be a number (got "${value}").`);
    return null;
  }
  return num;
}

function parseDateField(value, label) {
  if (value === null) return null;
  const match = value.match(/^(\d{1,2})-(\d{1,2})-(\d{4})$/);
  if (!match) {
    errors.push(`"${label}" must be in DD-MM-YYYY format (got "${value}").`);
    return null;
  }
  const [, day, month, year] = match;
  return `${year}-${month.padStart(2, '0')}-${day.padStart(2, '0')}`;
}

// Length/Width accept a bare number (defaults to feet) or a number followed
// by ft/feet/' or in/inch/inches/" -- e.g. "5", "5 ft", "5'", "60 in", "60\"".
function parseLengthField(value, label) {
  if (value === null) return null;
  const match = value.match(/^(\d+(?:\.\d+)?)\s*(ft|feet|'|in|inch|inches|")?$/i);
  if (!match) {
    errors.push(`"${label}" must be a number, optionally followed by ft/feet or in/inches (got "${value}").`);
    return null;
  }
  const unitToken = (match[2] || '').toLowerCase();
  const unit = ['in', 'inch', 'inches', '"'].includes(unitToken) ? 'inches' : 'feet';
  return { value: parseFloat(match[1]), unit };
}

function pickFieldsFromLines(bodyLines) {
  const fields = {};
  for (const line of bodyLines) {
    const sep = line.indexOf(':');
    if (sep === -1) continue;
    const label = line.slice(0, sep).trim().toLowerCase().replace(/[^a-z0-9%]+/g, ' ').trim();
    const value = line.slice(sep + 1).trim();
    if (value.length > 0) fields[label] = value;
  }
  return fields;
}

function pick(fields, aliases) {
  for (const alias of aliases) {
    if (fields[alias] !== undefined) return fields[alias];
  }
  return null;
}

// ---- Guided-flow field order ----
const QUOTATION_FIELDS = ['customer_name', 'material_name', 'length', 'width', 'thickness', 'quantity', 'waste_percent'];
const ESTIMATE_FIELDS = ['material_name', 'length', 'width', 'thickness', 'waste_percent'];

const FIELD_PROMPTS = {
  customer_name: 'Please enter the customer name.',
  material_name: 'Please enter the Material.',
  length: 'Please enter the Length (e.g. 5 ft or 60 in).',
  width: 'Please enter the Width (e.g. 4 ft or 48 in).',
  thickness: 'Please enter the Thickness in mm.',
  quantity: 'Please enter the Quantity.',
  waste_percent: 'Please enter the Waste % (0-100).',
};

function validateAndStoreField(fieldKey, rawValue, answers) {
  const value = (rawValue || '').trim();
  if (fieldKey === 'customer_name') {
    if (!value) { errors.push('Please enter the customer name.'); return false; }
    answers.customer_name = value;
    return true;
  }
  if (fieldKey === 'material_name') {
    if (!value) { errors.push('Please enter the Material.'); return false; }
    answers.material_name = value;
    return true;
  }
  if (fieldKey === 'length' || fieldKey === 'width') {
    const label = fieldKey === 'length' ? 'Length' : 'Width';
    const parsed = parseLengthField(value, label);
    if (parsed === null) return false;
    answers[`${fieldKey}_value`] = parsed.value;
    answers[`${fieldKey}_unit`] = parsed.unit;
    return true;
  }
  if (fieldKey === 'thickness') {
    const num = parseNumber(value, 'Thickness');
    if (num === null) return false;
    if (num <= 0) { errors.push('Thickness must be greater than zero.'); return false; }
    answers.thickness = num;
    return true;
  }
  if (fieldKey === 'quantity') {
    const num = parseNumber(value, 'Quantity');
    if (num === null) return false;
    if (!Number.isInteger(num) || num <= 0) {
      errors.push('Quantity must be a whole number greater than zero.');
      return false;
    }
    answers.quantity = num;
    return true;
  }
  if (fieldKey === 'waste_percent') {
    const num = parseNumber(value, 'Waste%');
    if (num === null) return false;
    if (num < 0 || num >= 100) {
      errors.push('Waste % must be between 0 and 100.');
      return false;
    }
    answers.waste_percent = num;
    return true;
  }
  return false;
}

function nextMissingField(fieldList, answers) {
  for (const key of fieldList) {
    if (key === 'length' && answers.length_value === undefined) return 'length';
    if (key === 'width' && answers.width_value === undefined) return 'width';
    if (key !== 'length' && key !== 'width' && answers[key] === undefined) return key;
  }
  return null;
}

function previousAnsweredField(fieldList, answers) {
  let last = null;
  for (const key of fieldList) {
    const answered = key === 'length' ? answers.length_value !== undefined
      : key === 'width' ? answers.width_value !== undefined
      : answers[key] !== undefined;
    if (answered) last = key; else break;
  }
  return last;
}

function clearField(fieldKey, answers) {
  if (fieldKey === 'length') { delete answers.length_value; delete answers.length_unit; }
  else if (fieldKey === 'width') { delete answers.width_value; delete answers.width_unit; }
  else delete answers[fieldKey];
}

function greeting(mode) {
  return mode === 'estimate' ? "Let's get an estimate.\n\n" : "Welcome 👋 Let's create a quotation.\n\n";
}

const result = { command: 'unknown', args: {}, parseError: null };

// ---- 0. Media received while a guided flow is waiting for an image ----
if (hasMedia && activeState && activeState.stage === 'awaiting_image') {
  result.command = 'attach_from_conversation';
  result.args = {
    quotationNumber: activeState.quotation_number,
    mediaType: message.image ? 'image' : (message.document ? 'document' : null),
    mediaId: message.image?.id ?? message.document?.id ?? null,
  };
}
// ---- 1. NEW QUOTATION / ESTIMATE always take priority and (re)start a guided flow ----
else if (firstLineUpper.startsWith('NEW QUOTATION') || firstLineUpper.startsWith('ESTIMATE')) {
  const mode = firstLineUpper.startsWith('ESTIMATE') ? 'estimate' : 'quotation';
  const fieldList = mode === 'estimate' ? ESTIMATE_FIELDS : QUOTATION_FIELDS;
  const fields = pickFieldsFromLines(lines.slice(1));
  const answers = {};

  // Power-user shortcut: pasting the old-style multi-line message (keyword +
  // all Label: value lines at once) pre-fills every recognized field, so it
  // still creates the quotation in one turn -- old muscle memory keeps working.
  const prefill = {
    customer_name: pick(fields, ['customer', 'customer name']),
    material_name: pick(fields, ['material']),
    length: pick(fields, ['length']),
    width: pick(fields, ['width']),
    thickness: pick(fields, ['thickness']),
    quantity: pick(fields, ['quantity', 'qty']),
    waste_percent: pick(fields, ['waste%', 'waste %', 'waste']),
  };
  for (const key of fieldList) {
    if (prefill[key] !== null) validateAndStoreField(key, prefill[key], answers);
  }
  // A bad pasted value just leaves that field unfilled -- the guided flow
  // asks for it normally instead of surfacing a paste-time validation error.
  errors.length = 0;

  const missing = nextMissingField(fieldList, answers);
  result.command = 'conversation_save_and_reply';
  result.args = {
    stateAction: 'save',
    newState: {
      employee_phone: senderPhone,
      stage: missing ? 'collecting' : 'awaiting_buffer_choice',
      mode,
      quotation_number: '',
      answers_json: JSON.stringify(answers),
      last_field: missing || '',
    },
    replyText: missing
      ? greeting(mode) + FIELD_PROMPTS[missing]
      : 'Would you like to round up the base cost? (Yes/No)',
  };
}
// ---- 2. Active guided conversation: Back/Cancel/Restart, then treat as an answer ----
else if (activeState) {
  const stage = activeState.stage;
  const mode = activeState.mode;
  const fieldList = mode === 'estimate' ? ESTIMATE_FIELDS : QUOTATION_FIELDS;
  const answers = JSON.parse(activeState.answers_json || '{}');
  const lowerText = trimmedWholeText.toLowerCase();

  if (lowerText === 'cancel') {
    result.command = 'conversation_clear_and_reply';
    result.args = {
      stateAction: 'clear',
      replyText: activeState.quotation_number
        ? `Cancelled. Note: quotation ${activeState.quotation_number} was already created but not yet priced.`
        : 'Cancelled.',
    };
  } else if (lowerText === 'restart') {
    result.command = 'conversation_save_and_reply';
    result.args = {
      stateAction: 'save',
      newState: {
        employee_phone: senderPhone,
        stage: 'collecting',
        mode,
        quotation_number: '',
        answers_json: '{}',
        last_field: fieldList[0],
      },
      replyText: greeting(mode) + FIELD_PROMPTS[fieldList[0]],
    };
  } else if (lowerText === 'back' && stage === 'collecting') {
    const prev = previousAnsweredField(fieldList, answers);
    if (prev === null) {
      result.command = 'conversation_clear_and_reply';
      result.args = { stateAction: 'clear', replyText: 'Cancelled.' };
    } else {
      clearField(prev, answers);
      result.command = 'conversation_save_and_reply';
      result.args = {
        stateAction: 'save',
        newState: {
          employee_phone: senderPhone,
          stage: 'collecting',
          mode,
          quotation_number: activeState.quotation_number || '',
          answers_json: JSON.stringify(answers),
          last_field: prev,
        },
        replyText: FIELD_PROMPTS[prev],
      };
    }
  } else if (stage === 'collecting') {
    const field = activeState.last_field;
    const ok = validateAndStoreField(field, trimmedWholeText, answers);
    if (!ok) {
      result.command = 'conversation_save_and_reply';
      result.args = {
        stateAction: 'save',
        newState: { ...activeState },
        replyText: errors.join(' '),
      };
    } else {
      const missing = nextMissingField(fieldList, answers);
      result.command = 'conversation_save_and_reply';
      result.args = {
        stateAction: 'save',
        newState: {
          employee_phone: senderPhone,
          stage: missing ? 'collecting' : 'awaiting_buffer_choice',
          mode,
          quotation_number: '',
          answers_json: JSON.stringify(answers),
          last_field: missing || '',
        },
        replyText: missing
          ? FIELD_PROMPTS[missing]
          : 'Would you like to round up the base cost? (Yes/No)',
      };
    }
  } else if (stage === 'awaiting_buffer_choice') {
    if (lowerText === 'yes') {
      result.command = 'conversation_save_and_reply';
      result.args = {
        stateAction: 'save',
        newState: { ...activeState, stage: 'awaiting_buffer_amount' },
        replyText: 'By how much per kg?',
      };
    } else if (lowerText === 'no') {
      result.args = { answers, mode, breakeven_buffer_amount: null };
      result.command = mode === 'estimate' ? 'estimate_from_conversation' : 'create_quotation_from_conversation';
    } else {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Please reply Yes or No.' };
    }
  } else if (stage === 'awaiting_buffer_amount') {
    const num = parseNumber(trimmedWholeText, 'amount');
    if (num === null || num <= 0) {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Please enter a positive amount.' };
    } else {
      result.args = { answers, mode, breakeven_buffer_amount: num };
      result.command = mode === 'estimate' ? 'estimate_from_conversation' : 'create_quotation_from_conversation';
    }
  } else if (stage === 'awaiting_price') {
    const num = parseNumber(trimmedWholeText, 'Selling Price Per Kg');
    if (num === null || num <= 0) {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Selling price must be a positive number.' };
    } else {
      result.args = { quotationNumber: activeState.quotation_number, selling_price_per_kg: num };
      result.command = 'set_price_from_conversation';
    }
  } else if (stage === 'awaiting_charged_choice') {
    if (lowerText === 'same') {
      result.args = { quotationNumber: activeState.quotation_number, actual_amount_charged: null };
      result.command = 'record_charged';
    } else if (lowerText === 'more' || lowerText === 'less') {
      result.command = 'conversation_save_and_reply';
      result.args = {
        stateAction: 'save',
        newState: { ...activeState, stage: 'awaiting_charged_amount' },
        replyText: 'Enter the actual amount charged:',
      };
    } else if (lowerText === 'not yet' || lowerText === 'notyet') {
      result.command = 'conversation_save_and_reply';
      result.args = {
        stateAction: 'save',
        newState: { ...activeState, stage: 'awaiting_image_choice' },
        replyText: 'Would you like to upload the design image?\nReply Yes or Skip',
      };
    } else {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Please reply Same, More, Less, or Not yet.' };
    }
  } else if (stage === 'awaiting_charged_amount') {
    const num = parseNumber(trimmedWholeText, 'amount');
    if (num === null || num <= 0) {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Please enter a positive amount.' };
    } else {
      result.args = { quotationNumber: activeState.quotation_number, actual_amount_charged: num };
      result.command = 'record_charged';
    }
  } else if (stage === 'awaiting_image_choice') {
    if (lowerText === 'yes') {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState, stage: 'awaiting_image' }, replyText: 'Send the image now.' };
    } else if (lowerText === 'skip') {
      result.command = 'conversation_clear_and_reply';
      result.args = { stateAction: 'clear', replyText: 'All done! ✅' };
    } else {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Please reply Yes or Skip.' };
    }
  } else if (stage === 'awaiting_image') {
    if (lowerText === 'skip') {
      result.command = 'conversation_clear_and_reply';
      result.args = { stateAction: 'clear', replyText: 'All done! ✅' };
    } else {
      result.command = 'conversation_save_and_reply';
      result.args = { stateAction: 'save', newState: { ...activeState }, replyText: 'Please send the image now, or type Skip.' };
    }
  } else {
    result.command = 'conversation_clear_and_reply';
    result.args = { stateAction: 'clear', replyText: "Something went wrong -- let's start over. Type NEW QUOTATION or ESTIMATE." };
  }
}
// ---- 3. Idle: fall back to the existing legacy one-line commands, unchanged ----
else {
  let command = null;
  let inlineArg = null;
  let field = null;
  let priceInline = null;
  let chargedInline = null;

  if (firstLineUpper.startsWith('ATTACH')) {
    command = 'attach';
    inlineArg = trailingToken(firstLine, 6);
  } else if (firstLineUpper.startsWith('UPDATE RATE')) {
    command = 'update_rate';
  } else if (firstLineUpper.startsWith('SEARCH')) {
    command = 'search';
  } else if (firstLineUpper.startsWith('GET PDF')) {
    command = 'get_quotation_field';
    field = 'pdf';
    inlineArg = trailingToken(firstLine, 7);
  } else if (firstLineUpper.startsWith('GET DXF')) {
    command = 'get_quotation_field';
    field = 'dxf';
    inlineArg = trailingToken(firstLine, 7);
  } else if (firstLineUpper.startsWith('GET IMAGE')) {
    command = 'get_quotation_field';
    field = 'image';
    inlineArg = trailingToken(firstLine, 9);
  } else if (firstLineUpper.startsWith('EDIT')) {
    command = 'edit';
    inlineArg = trailingToken(firstLine, 4);
  } else if (firstLineUpper.startsWith('PRICE')) {
    command = 'price';
    const tokens = trailingTokens(firstLine, 5);
    inlineArg = tokens[0] ?? null;
    priceInline = tokens[1] ?? null;
  } else if (firstLineUpper.startsWith('CHARGED')) {
    command = 'charged';
    const tokens = trailingTokens(firstLine, 7);
    inlineArg = tokens[0] ?? null;
    chargedInline = tokens[1] ?? null;
  } else if (firstLineUpper.startsWith('DUPLICATE')) {
    command = 'duplicate';
    inlineArg = trailingToken(firstLine, 9);
  } else if (firstLineUpper.startsWith('DASHBOARD')) {
    command = 'dashboard';
  } else {
    result.command = 'unknown';
    result.parseError =
      "I didn't recognize that command. Try: NEW QUOTATION, ESTIMATE, ATTACH <number>, UPDATE RATE, SEARCH, " +
      "GET PDF/DXF/IMAGE <number>, EDIT <number>, PRICE <number> <price>, CHARGED <number> [amount], " +
      "DUPLICATE <number>, or DASHBOARD.";
    return result;
  }

  const fields = pickFieldsFromLines(lines.slice(1));
  const materialName = pick(fields, ['material']);
  const rate = pick(fields, ['rate']);
  const margin = pick(fields, ['margin', 'profit margin']);
  const density = pick(fields, ['density']);
  const customerName = pick(fields, ['customer', 'customer name']);
  const customerPhone = pick(fields, ['phone', 'customer phone', 'phone number']);
  const lengthField = pick(fields, ['length']);
  const widthField = pick(fields, ['width']);
  const thickness = pick(fields, ['thickness']);
  const quantity = pick(fields, ['quantity', 'qty']);
  const wastePercent = pick(fields, ['waste%', 'waste %', 'waste']);
  const originalSheetWeight = pick(fields, ['original sheet weight', 'original weight', 'actual weight']);
  const remarks = pick(fields, ['remarks', 'remark']);
  const dateFrom = pick(fields, ['date from', 'from']);
  const dateTo = pick(fields, ['date to', 'to']);
  const quotationNumberField = pick(fields, ['quotation', 'quotation number']);

  const args = { quotationNumber: inlineArg };

  if (command === 'attach') {
    if (!hasMedia) errors.push('Please attach the design file (image or document) with this command as its caption.');
    if (!inlineArg) errors.push('Please include the quotation number, e.g. "ATTACH Q0007".');
    args.mediaType = message.image ? 'image' : (message.document ? 'document' : null);
    args.mediaId = message.image?.id ?? message.document?.id ?? null;
  } else if (command === 'update_rate') {
    if (!materialName) errors.push('Material name is required (e.g. "Material: Mild Steel").');
    if (rate === null && margin === null && density === null) {
      errors.push('Provide at least a new Rate, Margin, or Density to update.');
    }
    args.material_name = materialName;
    args.rate = parseNumber(rate, 'Rate');
    args.margin = parseNumber(margin, 'Margin');
    args.density = parseNumber(density, 'Density');
  } else if (command === 'search') {
    args.customer_name = customerName;
    args.customer_phone = customerPhone;
    args.quotation_number = quotationNumberField;
    args.material_name = materialName;
    args.date_from = parseDateField(dateFrom, 'Date From');
    args.date_to = parseDateField(dateTo, 'Date To');
  } else if (command === 'get_quotation_field') {
    args.field = field;
    if (!inlineArg) errors.push(`Please include the quotation number, e.g. "GET ${field.toUpperCase()} Q0007".`);
  } else if (command === 'edit') {
    if (!inlineArg) errors.push('Please include the quotation number, e.g. "EDIT Q0007".');
    const length = parseLengthField(lengthField, 'Length');
    const width = parseLengthField(widthField, 'Width');

    args.customer_name = customerName;
    args.customer_phone = customerPhone;
    args.material_name = materialName;
    args.length_value = length ? length.value : null;
    args.length_unit = length ? length.unit : null;
    args.width_value = width ? width.value : null;
    args.width_unit = width ? width.unit : null;
    args.thickness = parseNumber(thickness, 'Thickness');
    args.quantity = quantity !== null ? Math.round(parseNumber(quantity, 'Quantity')) : null;
    args.waste_percent = parseNumber(wastePercent, 'Waste%');
    args.original_sheet_weight_manual = parseNumber(originalSheetWeight, 'Original Sheet Weight');
    args.remarks = remarks;
  } else if (command === 'price') {
    if (!inlineArg) errors.push('Please include the quotation number, e.g. "PRICE Q0007 45.5".');
    if (!priceInline) errors.push('Please include the selling price per kg, e.g. "PRICE Q0007 45.5".');
    args.selling_price_per_kg = parseNumber(priceInline, 'Selling Price Per Kg');
  } else if (command === 'charged') {
    if (!inlineArg) errors.push('Please include the quotation number, e.g. "CHARGED Q0007" or "CHARGED Q0007 1200".');
    args.actual_amount_charged = chargedInline !== null ? parseNumber(chargedInline, 'Actual Amount Charged') : null;
  } else if (command === 'duplicate') {
    if (!inlineArg) errors.push('Please include the quotation number, e.g. "DUPLICATE Q0007".');
  }

  result.command = command;
  result.args = args;
  result.parseError = errors.length > 0 ? errors.join(' ') : null;
}

return result;
```

- [ ] **Step 2 (verification): Validate the node config in isolation**

This can't be pytest-tested (no test framework exists for n8n Code nodes in this project), so the verification here is `validate_node_config` (schema-level) now, and a full `validate_workflow` once Task 7 finishes wiring the graph. Call:

```
validate_node_config({
  nodes: [{
    name: "Parse Command",
    type: "n8n-nodes-base.code",
    typeVersion: 2,
    parameters: { mode: "runOnceForEachItem", language: "javaScript", jsCode: "<the code above>" }
  }]
})
```
Expected: `valid: true`. If it reports a syntax error, re-check for an unescaped backtick or `${...}` inside the JS (the n8n Code node's `jsCode` is a plain string, not a template literal wrapper -- backticks inside the code above are fine as-is since this is the literal string value, not TypeScript source needing escaping).

- [ ] **Step 3: Commit the source file change**

```bash
cd n8n/workflows
git add assistant.ts
git commit -m "Rewrite Parse Command into a conversational state machine"
```

(This commits the `.ts` source only -- the live n8n workflow isn't touched until Task 8.)

---

### Task 5: Rewrite `Format Reply` for every new conversational reply case

**Files:**
- Modify: `n8n/workflows/assistant.ts`

**Interfaces:**
- Consumes: `$('Parse Command').item.json.command`/`.args` (Task 4's expanded vocabulary), `$json` (whichever backend node ran last in this branch, or Parse Command's own passthrough for no-backend-call branches).
- Produces: `{ output: string }` — the exact WhatsApp reply text, consumed by `Send WhatsApp Reply` (unchanged node).

- [ ] **Step 1: Locate the current `Format Reply` node**

Find `const formatReply = node({...})`, whose `jsCode` starts with `const command = $('Parse Command').item.json.command;`.

- [ ] **Step 2: Replace the entire `jsCode` string**

```javascript
const command = $('Parse Command').item.json.command;
const args = $('Parse Command').item.json.args;
const result = $json;

function money(value) {
  return value === null || value === undefined ? '-' : Number(value).toFixed(2);
}

let output;

if (command === 'attach') {
  output = `Got it -- file attached to ${args.quotationNumber}.`;
} else if (command === 'update_rate') {
  output = `Updated ${result.name}: density ${result.density} g/cm3, purchase rate is now ${money(result.purchase_rate)}, margin ${money(result.profit_margin)}%.`;
} else if (command === 'search') {
  const list = result.results || [];
  output = list.length === 0
    ? 'No matching quotations found.'
    : `Found ${list.length} quotation(s):\n` + list.map(q =>
        `${q.quotation_number} - ${q.customer_name} - ${(q.created_at || '').slice(0, 10)} - ${money(q.final_total)}`
      ).join('\n');
} else if (command === 'get_quotation_field') {
  if (args.field === 'pdf') {
    output = result.pdf_url ? `PDF: ${result.pdf_url}` : 'No PDF available yet.';
  } else if (args.field === 'dxf') {
    output = result.design_file_url ? `Design file: ${result.design_file_url}` : 'No design file attached yet.';
  } else {
    output = result.image_url ? `Image: ${result.image_url}` : 'No image attached yet.';
  }
} else if (command === 'edit') {
  output = Number(result.final_total) > 0
    ? `Updated ${result.quotation_number}. New grand total: ${money(result.final_total)}.`
    : `Updated ${result.quotation_number}. Break-even cost per kg: ${money(result.subtotal)}. ` +
      `Send "PRICE ${result.quotation_number} <price>" to price it.`;
} else if (command === 'price' || command === 'set_price_from_conversation') {
  output = `Priced ${result.quotation_number} at ${money(result.selling_price_per_kg)}/kg.\n` +
    `Final Quotation Amount: ${money(result.final_total)}\nProfit: ${money(result.profit_amount)}`;
} else if (command === 'charged' || command === 'record_charged') {
  output = `Recorded actual amount charged for ${result.quotation_number}: ${money(result.actual_amount_charged)} ` +
    `(difference: ${money(result.amount_difference)}).`;
} else if (command === 'duplicate') {
  output = Number(result.final_total) > 0
    ? `Duplicated as ${result.quotation_number}. Grand total: ${money(result.final_total)}.`
    : `Duplicated as ${result.quotation_number}. Send "PRICE ${result.quotation_number} <price>" to price it.`;
} else if (command === 'dashboard') {
  const recent = (result.recent_quotations || []).map(q =>
    `${q.quotation_number} - ${q.customer_name} - ${money(q.final_total)}`
  ).join('\n');
  output = `Total quotations: ${result.total_quotations}\nToday: ${result.today_quotations}\n` +
    `This month's revenue: ${money(result.monthly_revenue)}\nMost used material: ${result.most_used_material || 'N/A'}\n\nRecent:\n${recent}`;
} else if (command === 'create_quotation_from_conversation') {
  if (result.detail) {
    // Material not found -- the state machine already rolled back to
    // re-ask Material; this just relays why.
    output = `${result.detail}. Please enter the Material.`;
  } else {
    output = `✅ Quotation Created\nNumber: ${result.quotation_number}\nMaterial: ${result.material_name}\n` +
      `Estimated Weight Before Waste: ${result.net_weight} kg\n` +
      `Waste (${result.waste_percent}%): ${result.waste_weight} kg\n` +
      `Final Estimated Weight: ${result.effective_weight} kg\n` +
      `Original Sheet Cost: ${money(result.material_cost)}\n` +
      `Break-even Cost Per Kg: ${money(result.subtotal)}\n\n` +
      `Enter Selling Price Per Kg`;
  }
} else if (command === 'estimate_from_conversation') {
  output = result.detail
    ? `${result.detail}. Please enter the Material.`
    : `Estimated Final Weight: ${result.effective_weight} kg\n` +
      `Estimated Break-even Cost Per Kg: ${money(result.breakeven_cost_per_kg)}`;
} else if (command === 'attach_from_conversation') {
  output = 'Saved! ✅';
} else if (command === 'conversation_save_and_reply' || command === 'conversation_clear_and_reply') {
  output = args.replyText;
} else {
  output = 'Done.';
}

return { output };
```

Note: the `create_quotation_from_conversation`/`estimate_from_conversation` branches check `result.detail` to detect the material-not-found case, using the `neverError`-driven pattern set up in Task 6 (a 404 response body is `{"detail": "Material '...' not found"}`, a success response never has a top-level `detail` key).

- [ ] **Step 2 (verification): Validate the node config in isolation**

```
validate_node_config({
  nodes: [{
    name: "Format Reply",
    type: "n8n-nodes-base.code",
    typeVersion: 2,
    parameters: { mode: "runOnceForEachItem", language: "javaScript", jsCode: "<the code above>" }
  }]
})
```
Expected: `valid: true`.

- [ ] **Step 3: Commit**

```bash
git add assistant.ts
git commit -m "Rewrite Format Reply for the conversational flow's new cases"
```

---

### Task 6: Add Data Table nodes and the buffer/estimate/error-branch HTTP nodes

**Files:**
- Modify: `n8n/workflows/assistant.ts`

**Interfaces:**
- Consumes: `n8n-nodes-base.dataTable` (v1.1, confirmed via `get_node_types`/`validate_node_config` during design), Data Table id `9eX1YiC7AtBP1TpG` (already created, columns: `employee_phone`, `stage`, `mode`, `quotation_number`, `answers_json`, `last_field`, all `string`).
- Produces: node references `getConversationState`, `saveConversationState`, `clearConversationState`, `quotationCreatedOk` (ifElse), `estimateOk` (ifElse), `saveStateAfterQuotationCreated`, `saveStateAfterMaterialNotFound`, `saveStateAfterPrice`, `saveStateAfterCharged`, `estimateQuotation`, `setSellingPriceConversation`, `recordActualAmountConversation` — all consumed by Task 7's `Route by Command` wiring.

- [ ] **Step 1: Add the Data Table constant and the three conversation-state nodes**

Add this right after the `HEADER_PHONE` constant definition:

```typescript
const CONVERSATION_STATE_TABLE_ID = '9eX1YiC7AtBP1TpG';

const getConversationState = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Get Conversation State',
    parameters: {
      resource: 'row',
      operation: 'get',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $json.messages[0].from }}") }
        ]
      },
      returnAll: true
    }
  }
});

const saveConversationState = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Save Conversation State',
    parameters: {
      resource: 'row',
      operation: 'upsert',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      },
      columns: {
        mappingMode: 'defineBelow',
        value: {
          employee_phone: expr("{{ $('Parse Command').item.json.args.newState.employee_phone }}"),
          stage: expr("{{ $('Parse Command').item.json.args.newState.stage }}"),
          mode: expr("{{ $('Parse Command').item.json.args.newState.mode }}"),
          quotation_number: expr("{{ $('Parse Command').item.json.args.newState.quotation_number }}"),
          answers_json: expr("{{ $('Parse Command').item.json.args.newState.answers_json }}"),
          last_field: expr("{{ $('Parse Command').item.json.args.newState.last_field }}")
        }
      }
    }
  }
});

const clearConversationState = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Clear Conversation State',
    parameters: {
      resource: 'row',
      operation: 'deleteRows',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      }
    }
  }
});
```

Note: `Get Conversation State`'s filter reads `$json.messages[0].from` (its OWN direct input, which is `Is Incoming Message?`'s output) rather than `$('WhatsApp Trigger')` — both resolve to the same value, but this node is being wired as a direct child of `Is Incoming Message?` in Task 7, so referencing its own `$json` is simplest and matches how `Is Incoming Message?` itself is written.

- [ ] **Step 2: Add `dryRun: false`-free `columns` note and validate the three nodes**

```
validate_node_config({
  nodes: [
    { name: "Get Conversation State", type: "n8n-nodes-base.dataTable", typeVersion: 1.1, parameters: { resource: "row", operation: "get", dataTableId: { __rl: true, mode: "id", value: "9eX1YiC7AtBP1TpG" }, filters: { conditions: [{ keyName: "employee_phone", condition: "eq", keyValue: "={{ $json.messages[0].from }}" }] }, returnAll: true } },
    { name: "Save Conversation State", type: "n8n-nodes-base.dataTable", typeVersion: 1.1, parameters: { resource: "row", operation: "upsert", dataTableId: { __rl: true, mode: "id", value: "9eX1YiC7AtBP1TpG" }, filters: { conditions: [{ keyName: "employee_phone", condition: "eq", keyValue: "={{ $('WhatsApp Trigger').item.json.messages[0].from }}" }] }, columns: { mappingMode: "defineBelow", value: { employee_phone: "=x", stage: "=x", mode: "=x", quotation_number: "=x", answers_json: "=x", last_field: "=x" } } } },
    { name: "Clear Conversation State", type: "n8n-nodes-base.dataTable", typeVersion: 1.1, parameters: { resource: "row", operation: "deleteRows", dataTableId: { __rl: true, mode: "id", value: "9eX1YiC7AtBP1TpG" }, filters: { conditions: [{ keyName: "employee_phone", condition: "eq", keyValue: "={{ $('WhatsApp Trigger').item.json.messages[0].from }}" }] } } }
  ]
})
```
Expected: all three `valid: true`. (This exact shape was already confirmed valid during the design phase.)

- [ ] **Step 3: Modify the existing `Create Quotation` node**

Find `const createQuotation = node({...})`. Rename its `name` parameter to `'Create Quotation From Conversation'`, add `breakeven_buffer_amount` to its `jsonBody`, switch its `args.*` references from `$('Parse Command').item.json.args.*` (the old flat one-shot shape) to reading from the new conversation-derived `answers` object, and set `neverError: true`:

Replace the entire `createQuotation` definition with:

```typescript
const createQuotationFromConversation = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Create Quotation From Conversation',
    parameters: {
      method: 'POST',
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/quotations',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        customer_name: expr("{{ $('Parse Command').item.json.args.answers.customer_name }}"),
        material_name: expr("{{ $('Parse Command').item.json.args.answers.material_name }}"),
        length_value: expr("{{ $('Parse Command').item.json.args.answers.length_value }}"),
        length_unit: expr("{{ $('Parse Command').item.json.args.answers.length_unit }}"),
        width_value: expr("{{ $('Parse Command').item.json.args.answers.width_value }}"),
        width_unit: expr("{{ $('Parse Command').item.json.args.answers.width_unit }}"),
        thickness: expr("{{ $('Parse Command').item.json.args.answers.thickness }}"),
        quantity: expr("{{ $('Parse Command').item.json.args.answers.quantity }}"),
        waste_percent: expr("{{ $('Parse Command').item.json.args.answers.waste_percent }}"),
        breakeven_buffer_amount: expr("{{ $('Parse Command').item.json.args.breakeven_buffer_amount }}")
      },
      options: { response: { response: { neverError: true } } }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});
```

(The old `createQuotation` variable and its one-shot-flat-args `jsonBody` -- `customer_phone`, `original_sheet_weight_manual`, `remarks` -- are dropped: the guided flow never collects those fields per the approved design, so there's nothing to send for them.)

- [ ] **Step 4: Add the `Estimate Quotation` node**

```typescript
const estimateQuotation = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Estimate Quotation',
    parameters: {
      method: 'POST',
      url: 'https://cnc-shop-copilot.onrender.com/api/v1/quotations/estimate',
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        material_name: expr("{{ $('Parse Command').item.json.args.answers.material_name }}"),
        length_value: expr("{{ $('Parse Command').item.json.args.answers.length_value }}"),
        length_unit: expr("{{ $('Parse Command').item.json.args.answers.length_unit }}"),
        width_value: expr("{{ $('Parse Command').item.json.args.answers.width_value }}"),
        width_unit: expr("{{ $('Parse Command').item.json.args.answers.width_unit }}"),
        thickness: expr("{{ $('Parse Command').item.json.args.answers.thickness }}"),
        waste_percent: expr("{{ $('Parse Command').item.json.args.answers.waste_percent }}"),
        breakeven_buffer_amount: expr("{{ $('Parse Command').item.json.args.breakeven_buffer_amount }}")
      },
      options: { response: { response: { neverError: true } } }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});
```

- [ ] **Step 5: Add the two `ifElse` error-branch gates**

```typescript
const quotationCreatedOk = ifElse({
  version: 2.3,
  config: {
    name: 'Quotation Created OK?',
    parameters: {
      conditions: {
        options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
        combinator: 'and',
        conditions: [
          { leftValue: expr('{{ $json.detail }}'), operator: { type: 'string', operation: 'notExists' }, rightValue: '' }
        ]
      }
    }
  }
});

const estimateOk = ifElse({
  version: 2.3,
  config: {
    name: 'Estimate OK?',
    parameters: {
      conditions: {
        options: { caseSensitive: true, leftValue: '', typeValidation: 'loose' },
        combinator: 'and',
        conditions: [
          { leftValue: expr('{{ $json.detail }}'), operator: { type: 'string', operation: 'notExists' }, rightValue: '' }
        ]
      }
    }
  }
});
```

(`neverError: true` on the two HTTP nodes above means a 404 flows through as a normal successful node execution with `$json.detail` set to the error message -- these two `ifElse` nodes are what turn that into a graceful "please re-enter Material" reply instead of a crashed execution.)

- [ ] **Step 6: Add the four state-transition Data Table nodes for the create/estimate branches**

```typescript
const saveStateAfterQuotationCreated = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Save State After Quotation Created',
    parameters: {
      resource: 'row',
      operation: 'upsert',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      },
      columns: {
        mappingMode: 'defineBelow',
        value: {
          employee_phone: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}"),
          stage: 'awaiting_price',
          mode: 'quotation',
          quotation_number: expr("{{ $json.quotation_number }}"),
          answers_json: expr("{{ JSON.stringify($('Parse Command').item.json.args.answers) }}"),
          last_field: ''
        }
      }
    }
  }
});

const saveStateAfterMaterialNotFound = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Save State After Material Not Found',
    parameters: {
      resource: 'row',
      operation: 'upsert',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      },
      columns: {
        mappingMode: 'defineBelow',
        value: {
          employee_phone: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}"),
          stage: 'collecting',
          mode: expr("{{ $('Parse Command').item.json.args.mode }}"),
          quotation_number: '',
          answers_json: expr("{{ (() => { const a = { ...$('Parse Command').item.json.args.answers }; delete a.material_name; return JSON.stringify(a); })() }}"),
          last_field: 'material_name'
        }
      }
    }
  }
});

const saveStateAfterPrice = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Save State After Price',
    parameters: {
      resource: 'row',
      operation: 'upsert',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      },
      columns: {
        mappingMode: 'defineBelow',
        value: {
          employee_phone: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}"),
          stage: 'awaiting_charged_choice',
          mode: 'quotation',
          quotation_number: expr("{{ $json.quotation_number }}"),
          answers_json: '{}',
          last_field: ''
        }
      }
    }
  }
});

const saveStateAfterCharged = node({
  type: 'n8n-nodes-base.dataTable',
  version: 1.1,
  config: {
    name: 'Save State After Charged',
    parameters: {
      resource: 'row',
      operation: 'upsert',
      dataTableId: { __rl: true, mode: 'id', value: CONVERSATION_STATE_TABLE_ID },
      filters: {
        conditions: [
          { keyName: 'employee_phone', condition: 'eq', keyValue: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}") }
        ]
      },
      columns: {
        mappingMode: 'defineBelow',
        value: {
          employee_phone: expr("{{ $('WhatsApp Trigger').item.json.messages[0].from }}"),
          stage: 'awaiting_image_choice',
          mode: 'quotation',
          quotation_number: expr("{{ $json.quotation_number }}"),
          answers_json: '{}',
          last_field: ''
        }
      }
    }
  }
});
```

- [ ] **Step 7: Duplicate `Set Selling Price` and `Record Actual Amount` for the conversational branches**

These are kept as separate nodes from the existing legacy `setSellingPrice`/`recordActualAmount` (used by the untouched legacy one-shot `PRICE <number> <amount>`/`CHARGED <number> [amount]` commands) rather than reused, because the conversational versions need a *different* downstream continuation (a state-save step) that must not fire for the legacy commands. This is the one deliberate, small duplication in this plan -- noted here rather than hidden.

```typescript
const setSellingPriceConversation = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Set Selling Price (Conversation)',
    parameters: {
      method: 'PATCH',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}/price"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        selling_price_per_kg: expr("{{ $('Parse Command').item.json.args.selling_price_per_kg }}")
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});

const recordActualAmountConversation = node({
  type: 'n8n-nodes-base.httpRequest',
  version: 4.4,
  config: {
    name: 'Record Actual Amount (Conversation)',
    parameters: {
      method: 'PATCH',
      url: expr("=https://cnc-shop-copilot.onrender.com/api/v1/quotations/{{ $('Parse Command').item.json.args.quotationNumber }}/charged"),
      authentication: 'genericCredentialType',
      genericAuthType: 'httpHeaderAuth',
      sendHeaders: true,
      specifyHeaders: 'keypair',
      headerParameters: { parameters: [HEADER_PHONE] },
      sendBody: true,
      contentType: 'json',
      specifyBody: 'json',
      jsonBody: {
        actual_amount_charged: expr("{{ $('Parse Command').item.json.args.actual_amount_charged }}")
      }
    },
    credentials: { httpHeaderAuth: newCredential('Header Auth account') }
  }
});
```

- [ ] **Step 8: Commit**

```bash
git add assistant.ts
git commit -m "Add conversation-state Data Table nodes and buffer/estimate/error-branch HTTP nodes"
```

---

### Task 7: Rewrite `Route by Command` and the full connection graph

**Files:**
- Modify: `n8n/workflows/assistant.ts`

**Interfaces:**
- Consumes: every node reference from Tasks 4-6, plus all pre-existing untouched nodes (`whatsAppTrigger`, `isIncomingMessage`, `hasParseError`, `formatErrorReply`, `extractMediaId`, `getMediaUrl`, `downloadMedia`, `uploadToSupabaseStorage`, `attachFiles`, `updateMaterialRateByName`, `searchQuotations`, `aggregateSearchResults`, `getQuotationForField`, `needsPdfGeneration`, `generateQuotationPdf`, `editQuotation`, `setSellingPrice` (legacy), `duplicateQuotation`, `recordActualAmount` (legacy), `getDashboard`, `formatUnknownReply`, `sendReply`).
- Produces: the final exported `workflow(...)` graph, validated end-to-end.

- [ ] **Step 1: Replace `Route by Command`'s `rules.values` array**

Find `const routeByCommand = switchCase({...})`. Replace the `rules.values` array with 16 entries (one per new command, in this exact order -- the order determines the `.onCase(n, ...)` index used in Step 3):

```typescript
const routeByCommand = switchCase({
  version: 3.4,
  config: {
    name: 'Route by Command',
    parameters: {
      rules: {
        values: [
          { outputKey: 'attach', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'attach' }] } },
          { outputKey: 'update_rate', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'update_rate' }] } },
          { outputKey: 'search', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'search' }] } },
          { outputKey: 'get_quotation_field', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'get_quotation_field' }] } },
          { outputKey: 'edit', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'edit' }] } },
          { outputKey: 'price', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'price' }] } },
          { outputKey: 'charged', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'charged' }] } },
          { outputKey: 'duplicate', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'duplicate' }] } },
          { outputKey: 'dashboard', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'dashboard' }] } },
          { outputKey: 'create_quotation_from_conversation', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'create_quotation_from_conversation' }] } },
          { outputKey: 'estimate_from_conversation', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'estimate_from_conversation' }] } },
          { outputKey: 'set_price_from_conversation', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'set_price_from_conversation' }] } },
          { outputKey: 'record_charged', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'record_charged' }] } },
          { outputKey: 'attach_from_conversation', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'attach_from_conversation' }] } },
          { outputKey: 'conversation_save_and_reply', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'conversation_save_and_reply' }] } },
          { outputKey: 'conversation_clear_and_reply', conditions: { options: { caseSensitive: true, leftValue: '', typeValidation: 'strict' }, combinator: 'and', conditions: [{ leftValue: expr("{{ $('Parse Command').item.json.command }}"), operator: { type: 'string', operation: 'equals' }, rightValue: 'conversation_clear_and_reply' }] } }
        ]
      },
      options: { fallbackOutput: 'extra', renameFallbackOutput: 'Unknown' }
    }
  }
});
```

- [ ] **Step 2: Update the sticky note text**

Find `const architectureNote = sticky(...)`. Replace its first string argument with:

```typescript
  '## Conversational assistant (no AI, single WhatsApp Trigger)\n' +
    'NEW QUOTATION and ESTIMATE now start a guided, one-question-at-a-time flow: Customer -> Material -> ' +
    'Length -> Width -> Thickness -> Quantity -> Waste% (ESTIMATE skips Customer/Quantity), then an optional ' +
    'round-up amount, then (quotation mode) Selling Price -> Same/More/Less charged question -> optional ' +
    'image upload. Conversation memory lives in the "whatsapp_conversation_state" Data Table (one row per ' +
    'employee phone, cleared when idle) since n8n executions are stateless per webhook call. All other ' +
    'commands (SEARCH, UPDATE RATE, EDIT, DUPLICATE, DASHBOARD, GET PDF/DXF/IMAGE, standalone ATTACH, and the ' +
    'old one-shot PRICE/CHARGED-by-number syntax) are unchanged and only reachable when no guided conversation ' +
    'is active for that employee. All arithmetic still happens in FastAPI, never here.\n\n' +
    '- Back/Cancel/Restart work at any point in a guided flow.\n' +
    '- Credentials: "WhatsApp OAuth account" (trigger), "WhatsApp account" (send/media), ' +
    '"Supabase Storage" (+ manual apikey header), "Header Auth account" (all backend calls). ' +
    'No Gemini/LLM credential needed anymore.',
```

- [ ] **Step 3: Replace the final `export default workflow(...)` chain**

Case 0 (`attach`, the legacy standalone `ATTACH <number>` command) and case 13 (`attach_from_conversation`, media arriving during a guided flow's image-upload stage) both start with the same five-node media pipeline (`extractMediaId` → `getMediaUrl` → `downloadMedia` → `uploadToSupabaseStorage` → `attachFiles`) but diverge at the end -- case 0 goes straight to `formatReply`, case 13 inserts `clearConversationState` first. Re-using the same five node references across two different `.onCase()` branches with different endings is the fan-out pattern confirmed safe by the SDK reference during design: each `.onCase()` defines its own complete path, and the shared inner nodes each still only run once per execution, since only one `Route by Command` case fires per message.

```typescript
export default workflow('cnc-shop-copilot-assistant', 'CNC Shop Copilot - Assistant')
  .add(whatsAppTrigger)
  .to(isIncomingMessage)
  .to(getConversationState)
  .add(isIncomingMessage)
  .to(parseCommand)
  .to(
    hasParseError
      .onTrue(formatErrorReply.to(sendReply))
      .onFalse(
        routeByCommand
          .onCase(0, extractMediaId.to(getMediaUrl.to(downloadMedia.to(uploadToSupabaseStorage.to(attachFiles.to(formatReply))))))
          .onCase(1, updateMaterialRateByName.to(formatReply))
          .onCase(2, searchQuotations.to(aggregateSearchResults.to(formatReply)))
          .onCase(3, getQuotationForField.to(needsPdfGeneration.onTrue(generateQuotationPdf.to(formatReply)).onFalse(formatReply)))
          .onCase(4, editQuotation.to(formatReply))
          .onCase(5, setSellingPrice.to(formatReply))
          .onCase(6, recordActualAmount.to(formatReply))
          .onCase(7, duplicateQuotation.to(formatReply))
          .onCase(8, getDashboard.to(formatReply))
          .onCase(9, createQuotationFromConversation.to(
            quotationCreatedOk
              .onTrue(saveStateAfterQuotationCreated.to(formatReply))
              .onFalse(saveStateAfterMaterialNotFound.to(formatReply))
          ))
          .onCase(10, estimateQuotation.to(
            estimateOk
              .onTrue(formatReply)
              .onFalse(saveStateAfterMaterialNotFound.to(formatReply))
          ))
          .onCase(11, setSellingPriceConversation.to(saveStateAfterPrice.to(formatReply)))
          .onCase(12, recordActualAmountConversation.to(saveStateAfterCharged.to(formatReply)))
          .onCase(13, extractMediaId.to(getMediaUrl.to(downloadMedia.to(uploadToSupabaseStorage.to(attachFiles.to(clearConversationState.to(formatReply)))))))
          .onCase(14, saveConversationState.to(formatReply))
          .onCase(15, clearConversationState.to(formatReply))
          .onCase(16, formatUnknownReply.to(sendReply))
      )
  )
  .add(formatReply)
  .to(sendReply)
  .add(architectureNote);
```

- [ ] **Step 4: Validate the complete workflow**

Call `validate_workflow` with the full contents of `assistant.ts` after all of Tasks 4-7's edits are applied.
Expected: `{"valid":true,"nodeCount":<N>}`. If it fails, the error will point at a specific line -- check first for a mismatched node reference name (a typo in a `$('Node Name')` expression is the most common cause) or an unclosed template literal inside `jsCode`.

- [ ] **Step 5: Commit**

```bash
git add assistant.ts
git commit -m "Wire the conversational flow: Route by Command + full connection graph"
```

---

### Task 8: Deploy the reworked workflow to n8n

**Files:** none (n8n-only deploy task)

**Interfaces:**
- Consumes: the fully validated `assistant.ts` from Task 7.
- Produces: a published, live version of workflow `tByLqeM4r0toaea9`.

- [ ] **Step 1: Translate the `.ts` diff into `update_workflow` operations**

The live workflow `tByLqeM4r0toaea9` cannot be replaced wholesale (it holds the single WhatsApp webhook; creating a new trigger-based workflow risks stealing or breaking that webhook). Every change from Tasks 4-7 must go through `update_workflow`'s atomic operations, following the exact same process already used earlier this project for the dimension-based redesign and the density-editable change:
- `setNodeParameter` on `Parse Command` (`/jsCode`) and `Format Reply` (`/jsCode`) with the new complete code from Tasks 4-5.
- `updateNodeParameters` (`replace: true`) on `Update Material Rate By Name`... (already done in an earlier session; not part of this plan) and `Route by Command` (the new 16-rule `rules` object from Task 7 Step 1).
- `setNodeParameter` on the renamed `Create Quotation From Conversation` node's `/jsonBody` and `/parameters/options` (for `neverError`).
- `addNode` for: `Get Conversation State`, `Save Conversation State`, `Clear Conversation State`, `Estimate Quotation`, `Quotation Created OK?`, `Estimate OK?`, `Save State After Quotation Created`, `Save State After Material Not Found`, `Save State After Price`, `Save State After Charged`, `Set Selling Price (Conversation)`, `Record Actual Amount (Conversation)` -- using the exact parameters from Task 6.
- `setNodeCredential` on the two new HTTP nodes (`Set Selling Price (Conversation)`, `Record Actual Amount (Conversation)`, `Estimate Quotation`) with credential id `3MSAelw6WuIPF1qs` (`Header Auth account`, `httpHeaderAuth`) -- `addNode`'s inline `credentials` field has been observed to be silently skipped during auto-assignment in this project before, so this follow-up call is required, not optional.
- `addConnection`/`removeConnection` pairs to rewire `Route by Command`'s 9 old outputs into the new 16, and to wire in the new fan-out (`Is Incoming Message?` → both `Get Conversation State` and `Parse Command`) and all the new node chains from Task 7 Step 3.
- `setNodeParameter` on the sticky note's text (Task 7 Step 2).

- [ ] **Step 2: Apply the operations**

Call `update_workflow` with `workflowId: "tByLqeM4r0toaea9"`, the operations from Step 1, and a `versionName` like `"Conversational NEW QUOTATION/ESTIMATE flow, buffer, Same/More/Less charged question"`.
Check the response for `validationWarnings` (the pre-existing `HARDCODED_CREDENTIALS` warning on `Upload to Supabase Storage` is expected and unrelated) and for any `"note"` about skipped credential auto-assignment on the new nodes -- if present, immediately follow up with the `setNodeCredential` calls from Step 1.

- [ ] **Step 3: Publish**

Call `publish_workflow` with `workflowId: "tByLqeM4r0toaea9"`.
Then call `get_workflow_details` and confirm `versionId === activeVersionId` and `active: true`.

- [ ] **Step 4: Spot-check the live graph**

Call `get_workflow_details` again (or fetch specific node parameters) and confirm: `Route by Command`'s `main` connections array has exactly 17 entries in the order from Task 7 Step 3; `Create Quotation From Conversation`'s `jsonBody` includes `breakeven_buffer_amount` and no longer includes `customer_phone`/`remarks`/`original_sheet_weight_manual`; the workflow still has exactly one trigger node (`WhatsApp Trigger`) and `active: true`.

---

### Task 9: Live-test over real WhatsApp

**Files:** none (manual verification task, requires the user to send messages)

- [ ] **Step 1: Full guided quotation happy path**

Send `NEW QUOTATION`, then answer Customer/Material/Length/Width/Thickness/Quantity/Waste% one at a time. Confirm each bot reply asks exactly one question, no engineering values (Area/Volume/density) ever appear, and the final "Quotation Created" summary matches hand-calculated numbers.

- [ ] **Step 2: Round-up buffer**

At the "round up the base cost?" prompt, reply `Yes`, then an amount (e.g. `5`). Confirm the displayed Break-even Cost Per Kg is exactly the pre-buffer value + 5, and Original Sheet Cost is unaffected.

- [ ] **Step 3: Selling price and Same/More/Less**

Reply with a selling price. Confirm "Quotation Generated" summary. Test all four charged replies across separate quotations: `Same` (difference 0), `More` with an amount, `Less` with an amount, `Not yet` (skips straight to the image question).

- [ ] **Step 4: Image upload**

Reply `Yes` to the image question, then send a photo with no caption. Confirm "Saved! ✅" and that the quotation's `image_url` was actually set (check via `GET /api/v1/quotations/{number}`).

- [ ] **Step 5: Back / Cancel / Restart**

Mid-flow (e.g. after answering Material), send `Back` and confirm it re-asks Material. Start a fresh flow and send `Cancel` before finishing; confirm no orphaned quotation exists (`GET /api/v1/quotations` shouldn't show one, since Cancel during `collecting` never reached `POST /quotations`). Start again and send `Restart`; confirm it re-asks Customer Name from scratch.

- [ ] **Step 6: Material-not-found recovery**

Run through the flow and deliberately enter a nonexistent material name. Confirm the bot replies with a clean error and re-asks Material (not a crashed/silent execution) -- check `search_executions`/`get_execution` for that run if the reply doesn't arrive, to confirm the `neverError`/`ifElse` branch actually fired as designed.

- [ ] **Step 7: ESTIMATE mode**

Send `ESTIMATE`, answer Material/Length/Width/Thickness/Waste% (no Customer/Quantity prompts). Confirm only Final Estimated Weight + Break-even Cost Per Kg are shown, and `GET /api/v1/quotations` shows no new row was created for it.

- [ ] **Step 8: Legacy commands untouched**

With no conversation active, confirm `SEARCH`, `UPDATE RATE`, `EDIT <number>`, `DUPLICATE <number>`, `DASHBOARD`, `GET PDF <number>`, standalone `ATTACH <number>`, and the old one-shot `PRICE <number> <amount>` / `CHARGED <number> [amount]` all still work exactly as before.

---

### Task 10: Update docs

**Files:**
- Modify: `docs/architecture.md`
- Modify: `docs/N8N_WORKFLOWS.md`
- Modify: `n8n/workflows/README.md`
- Modify: `docs/PROJECT_STATE.md`
- Modify: `docs/TODO.md`

- [ ] **Step 1: Update the WhatsApp command syntax section**

In `docs/architecture.md` and `n8n/workflows/README.md`, replace the `NEW QUOTATION`/`PRICE`/`CHARGED` command-syntax examples with the new guided-flow description (one question at a time; `ESTIMATE` mode; the round-up buffer prompt; Same/More/Less charged question; Back/Cancel/Restart). Keep the legacy-command table/examples for `SEARCH`/`UPDATE RATE`/`EDIT`/`DUPLICATE`/`DASHBOARD`/`GET PDF/DXF/IMAGE`/standalone `ATTACH` unchanged (they still work exactly as documented).

- [ ] **Step 2: Document the two backend additions**

In `docs/architecture.md`'s API table, add a row for `POST /quotations/estimate` and note the new optional `breakeven_buffer_amount` field on quotation create/edit, cross-referencing the design spec at `docs/superpowers/specs/2026-07-31-conversational-whatsapp-assistant-design.md` for the full rationale.

- [ ] **Step 3: Document the Data Table**

In `docs/N8N_WORKFLOWS.md`, add a short section describing `whatsapp_conversation_state` (id `9eX1YiC7AtBP1TpG`, project `hxdgcw7r12jxTIWn`) -- its columns, that it's cleared when idle, and why it exists (n8n executions are stateless per webhook call).

- [ ] **Step 4: Update status docs**

In `docs/PROJECT_STATE.md` and `docs/TODO.md`, mark this redesign's deploy/live-test status once Tasks 8-9 are actually done (don't mark complete preemptively).

- [ ] **Step 5: Commit**

```bash
git add docs/architecture.md docs/N8N_WORKFLOWS.md n8n/workflows/README.md docs/PROJECT_STATE.md docs/TODO.md
git commit -m "Document the conversational WhatsApp assistant redesign"
git push origin main
```
