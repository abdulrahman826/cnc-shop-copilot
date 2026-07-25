# CNC Shop Copilot

Internal WhatsApp AI assistant for a CNC laser cutting shop. Employees upload
a design and receive an approximate quotation (weight, material cost, laser
cutting charges) within minutes, with full quotation history and admin
analytics.

```
WhatsApp -> n8n -> FastAPI -> PostgreSQL (Supabase)
```

- [`backend/`](backend/) — the FastAPI service. See
  [`backend/README.md`](backend/README.md) for setup/run instructions.
- [`n8n/workflows/`](n8n/workflows/) — n8n Workflow SDK source for the six
  automations (New Quotation, Update Material Rate, Update Profit Margin,
  Search Job History, Generate PDF, Monthly Admin Report), created directly
  in n8n starting Phase 4. See that folder's README for workflow URLs and
  setup steps.
- [`docs/architecture.md`](docs/architecture.md) — clean-architecture layer
  explanation and the full 8-phase delivery roadmap.

This project is being built in phases, with each phase reviewed and approved
before the next begins. See `docs/architecture.md` for current progress.
