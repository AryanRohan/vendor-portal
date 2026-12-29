# Vendor portal

Week 1 foundation completed (**`R1–R6` + `R21` audit log**). Ready for Demo 1.

## Documentation & CI
- **R1–R6 guide (implementation + user walkthrough):** [docs/R1-R6-DOCUMENTATION.md](docs/R1-R6-DOCUMENTATION.md)
- **R8–R11 guide (implementation + user walkthrough):** [docs/R8-R11-DOCUMENTATION.md](docs/R8-R11-DOCUMENTATION.md)
- **R12–R14 guide (implementation + user walkthrough):** [docs/R12-R14-DOCUMENTATION.md](docs/R12-R14-DOCUMENTATION.md)
- **Database diagram & constraints:** [docs/database-diagram.md](docs/database-diagram.md)
- **API outline (OpenAPI / Swagger):** http://localhost:8000/docs
- **CI workflow:** [.github/workflows/ci.yml](.github/workflows/ci.yml) (runs `pytest --cov=app --cov-fail-under=80` on PostgreSQL 16 + `vite build`)

## Run it
1. Start Docker Desktop.
2. Ensure `.env` exists (copied from `.env.example` with `JWT_SECRET` and `SEED_PASSWORD`).
3. `docker compose up --build`
4. Open:
   - App: http://localhost:5173
   - API docs: http://localhost:8000/docs
   - Database viewer (Adminer): http://localhost:8080 (`db` / `postgres` / `postgres` / `portal`)

Seeded staff accounts (no dummy vendors):
- `admin@example.com` (Alex Morgan)
- `procurement@example.com` (Priya Nair)
- `finance@example.com` (Daniel Brooks)

## Test it
```powershell
docker compose exec -e DATABASE_URL=postgresql+psycopg://postgres:postgres@db:5432/portal_test api pytest -v --cov=app
```

## Progress
- [x] **R1** sessions, rotating refresh tokens, reuse revocation, active sign-ins, change password, vendor self-registration
- [x] **R2** vendor isolation (`vendors` table with `VND-xxxx` code, DB `user_vendor_link` constraint, centralized `scoped()` returning `404` on all other vendors' resources)
- [x] **R3** account lockout (5 failures in 15 min locks 15 min, serialized row lock, configurable settings, admin unlock)
- [x] **R4** multi-step vendor onboarding (Company, Contacts, Tax, Bank, Documents with draft save/resume, single-primary constraint, validated PDF/JPG/PNG uploads ≤10 MB)
- [x] **R5** vendor status lifecycle (`draft → submitted → under_review → approved / rejected`, send back, suspend, reinstate, history & audit)
- [x] **R6** dual-approval bank detail changes (one active & one pending partial unique index, 2nd internal user required, masked accounts, dedicated Bank approvals queue)
- [ ] **R7** document expiry warnings & quote-block guard (deferred)
- [x] **R8** RFQs, line items, and approved vendor invitations (`RFQ-xxxx`, centralized `scoped_rfqs()` isolation, draft/open/cancelled lifecycle)
- [x] **R9** sealed bids (`PUT /rfqs/{id}/quotation`, server-side `Decimal` totals, count-only before deadline, zero price leak in API & audit log)
- [x] **R10** quotation revision history (`quotation_revisions`, immutable history endpoints, server-clock deadline enforcement)
- [x] **R11** side-by-side comparison, weighted scoring & award (`60/25/15` configurable weights, vendor ratings, mandatory override reason, `score_snapshot`)
- [x] **R12** draft purchase order on award (`PO-xxxx`, `FOR UPDATE` + `UNIQUE(rfq_id)` & `UNIQUE(quotation_id)` concurrency safety, latest-revision snapshot)
- [x] **R13** finance approval threshold & no self-approval (`approvals`, configurable `po_approval_threshold`, blocked creator/requester self-approval)
- [x] **R14** PO revisions & vendor re-acknowledgement (`po_versions`, immutable history, resets ack on change, re-approval guard above threshold)
