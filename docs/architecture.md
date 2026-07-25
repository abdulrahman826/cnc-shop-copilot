# CNC Shop Copilot — Architecture

## System flow

```
WhatsApp -> n8n -> FastAPI -> PostgreSQL (Supabase)
```

Employees interact with the assistant entirely through WhatsApp. n8n owns the
conversational flow (collecting Customer Name, Material, Thickness, Overall
Length, Overall Width, Quantity) and file handling, then calls the FastAPI
backend to persist data and run calculations. The backend never guesses
dimensions and never uses AI for arithmetic -- a vision model is used only to
estimate what fraction of the uploaded design's overall area is metal; every
weight/cost calculation is deterministic Python.

## Backend clean-architecture layers (`backend/app/`)

| Layer          | Responsibility                                                                 |
|----------------|---------------------------------------------------------------------------------|
| `routers/`     | HTTP request/response handling only. Delegates to `services/`.                  |
| `services/`    | Business logic and orchestration. Calls one or more `repositories/`.            |
| `repositories/`| The only layer that talks to the SQLAlchemy session/ORM directly.              |
| `models/`      | SQLAlchemy ORM models (under `db/models/`), one file per entity.                |
| `schemas/`     | Pydantic request/response models, one file per entity.                         |
| `utils/`       | Generic, entity-agnostic helpers. No business logic.                           |
| `config/`      | Environment-driven settings (`pydantic-settings`).                             |
| `core/`        | Cross-cutting concerns: logging, the exception hierarchy, exception handlers.  |

Each layer only depends on the layer(s) below it (routers -> services ->
repositories -> models), which keeps business logic testable independent of
FastAPI and the database.

## Phase roadmap

- [x] **Phase 1 — Project structure**: this scaffold. Clean-architecture
      package layout, health-check endpoint, DB/Alembic plumbing (no models
      yet), Docker Compose for local dev, test harness.
- [ ] **Phase 2 — Database**: `Material`, `MaterialPriceHistory`, `Quotation`,
      `Design`, `User` SQLAlchemy models, first Alembic revision, repository
      CRUD scaffolding.
- [ ] **Phase 3 — FastAPI APIs**: routers/schemas/services for materials,
      quotations, designs, and users/auth, including the employee/admin role
      split and admin-only analytics endpoints.
- [ ] **Phase 4 — n8n workflows**: New Quotation, Update Material Rate, Update
      Profit Margin, Search Job History, Generate PDF, Monthly Admin Report.
- [ ] **Phase 5 — WhatsApp integration**: n8n <-> WhatsApp Cloud API wiring
      for inbound/outbound messages and file uploads.
- [ ] **Phase 6 — AI vision integration**: vision model estimates metal area
      from the uploaded design; all arithmetic stays in the service layer.
- [ ] **Phase 7 — PDF generation**: ReportLab-based quotation PDFs.
- [ ] **Phase 8 — Testing**: broader pytest coverage, test DB fixtures, CI.
