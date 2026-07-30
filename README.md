# CNC Shop Copilot

Internal WhatsApp assistant for a CNC laser cutting shop. Employees send a
fixed-format WhatsApp message per action (new quotation, attach a design
file, update a rate, search history, get a PDF, edit, duplicate) and get a
formula-based quotation (weight, material cost, laser cutting charges,
profit) in seconds, with full quotation history, a persistent Excel export,
and admin analytics. **There is no AI/LLM anywhere in this system** --
every message is parsed deterministically and every calculation is plain
Python.

```
WhatsApp -> n8n -> FastAPI -> PostgreSQL (Supabase)
```

- [`backend/`](backend/) — the FastAPI service. See
  [`backend/README.md`](backend/README.md) for setup/run instructions.
- [`n8n/workflows/`](n8n/workflows/) — n8n Workflow SDK source for the two
  live automations (`assistant.ts` — the formula-only WhatsApp command
  router, and `monthly-admin-report.ts`), created directly in n8n. See
  that folder's README for workflow URLs, command syntax, and setup steps.
- [`docs/architecture.md`](docs/architecture.md) — clean-architecture layer
  explanation, the pricing formula, and the full delivery roadmap.

This project was built in phases, with each phase reviewed and approved
before the next began; it has since been extended with a formula-only
redesign that removed an earlier AI-Agent-based conversational layer. See
[`docs/PROJECT_STATE.md`](docs/PROJECT_STATE.md) for current status and
[`docs/TODO.md`](docs/TODO.md) for what's left before the redesign is
fully deployed and tested.
