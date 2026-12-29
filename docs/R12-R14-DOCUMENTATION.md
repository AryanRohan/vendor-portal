# Vendor Portal — R12 to R14 Documentation

Complete implementation reference and user guide for **`R12` through `R14`** (draft purchase orders on award, finance approval thresholds & separation of duties, and versioned revisions with vendor re-acknowledgement) in `vendor-portal-v1`.

*(Note: **`R7`** — daily document expiry alerts & blocking expired mandatory docs on quotations — remains intentionally deferred.)*

## Portal Access & Seeded Accounts

- **Web Portal:** http://localhost:5173
- **API Docs (Swagger UI):** http://localhost:8000/docs
- **Database Viewer (Adminer):** http://localhost:8080 (`PostgreSQL` / `db` / `postgres` / `postgres` / `portal`)
- **Health Check:** `GET http://localhost:8000/api/v1/health`

Pre-seeded internal staff accounts (password is stored in `.env` as `SEED_PASSWORD`; no dummy vendors are seeded):

| Email | Name | Role |
| --- | --- | --- |
| `admin@example.com` | Alex Morgan | Administrator (`admin`) |
| `procurement@example.com` | Priya Nair | Procurement officer (`procurement`) |
| `finance@example.com` | Daniel Brooks | Finance approver (`finance`) |

---

## R12 — Draft Purchase Order on Award (Concurrency-Safe)

> **Requirement:** *Awarding a quotation creates one draft purchase order, even if the request is sent twice.*
>
> **Acceptance check:** *Two award requests sent at the same time create one order.*

### How it has been achieved

- **Database ([0008_r12_purchase_orders.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0008_r12_purchase_orders.py), [models.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/models.py)):**
  - Sequence `po_code_seq` generates readable codes (`PO-0001`, `PO-0002`, …).
  - `purchase_orders`: `id`, unique `po_code`, **`UNIQUE rfq_id`** (`uq_po_rfq`), **`UNIQUE quotation_id`** (`uq_po_quotation`), indexed `vendor_id`, `status` (`CHECK IN ('draft', 'pending_approval', 'approved', 'issued', 'acknowledged', 'cancelled')`), `current_version_no`, `total_amount NUMERIC(14,2)` (`CHECK >= 0`), `created_by`.
  - `po_versions`: immutable order versions (`UNIQUE (po_id, version_no)`), `delivery_days` (`CHECK > 0`), `notes`, `total_amount NUMERIC(14,2)`, `created_by`, `created_at`.
  - `po_items`: snapshot copy of line items per version (`version_id`, `rfq_item_id`, `line_order`, `description`, `quantity NUMERIC(12,2)`, `unit`, `unit_price NUMERIC(14,2)`, `line_total NUMERIC(14,2)`).
- **Two layers of duplicate protection ([services/rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/rfqs.py), [services/purchase_orders.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/purchase_orders.py)):**
  1. **Row lock (`SELECT ... FOR UPDATE`):** `award_rfq()` locks the `rfqs` row, verifies `status == 'open'`, marks it `awarded`, calls `create_draft_po_for_award()` inside the **exact same database transaction**, records both `rfq.awarded` and `po.created`, and commits. Any concurrent second award request waits on the lock and immediately sees `status == 'awarded'`, returning **`409 invalid_transition`**.
  2. **Database `UNIQUE` constraints:** `uq_po_rfq` and `uq_po_quotation` guarantee at most one PO per RFQ/quotation even if Python checks were ever bypassed.
- **Latest revision snapshot:** `create_draft_po_for_award()` copies the winning quotation's **latest revision** (`current_revision_no`) — exact `Decimal` unit prices, quantities, line totals, delivery days, and notes — so future quotation or RFQ changes never mutate the PO.
- **Centralized vendor isolation ([repositories/purchase_orders.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/repositories/purchase_orders.py)):**
  - All PO queries pass through `scoped_pos(stmt, user)`. Vendors can **only** read their own POs once status is in `('issued', 'acknowledged', 'cancelled')`. Draft, pending-approval, and approved POs — and any other vendor's PO IDs — return the **exact same `404 not_found`**.
  - On `RFQOut`, `purchase_order_id` and `purchase_order_code` are withheld (`null`) from vendors.
- **Read API endpoints ([routes/purchase_orders.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/purchase_orders.py)):**
  - `GET /api/v1/purchase-orders` — paging, filtering (`status`, `q`), sorting (`updated_at`, `total_amount`, `po_code`).
  - `GET /api/v1/purchase-orders/summary` — internal only (`total`, `by_status`).
  - `GET /api/v1/purchase-orders/{po_id}` — PO header, all versions with line items, plus approvals/threshold metadata (internal only).
- **Frontend ([PurchaseOrdersView.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/PurchaseOrdersView.jsx), [RfqsView.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/RfqsView.jsx), [main.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/main.jsx)):**
  - Added **Purchase orders** sidebar item with summary cards, status tabs, search, list table, and PO detail view.
  - Awarded RFQ banner (internal only) displays **`Draft order: PO-xxxx`** with an **Open PO-xxxx** jump button.
- **Automated tests ([test_r12_purchase_orders.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r12_purchase_orders.py)):**
  - `test_r12_award_creates_draft_po_with_latest_revision_snapshot`
  - `test_r12_sequential_and_parallel_award_create_one_po` (fires 3 simultaneous threads with a `Barrier`; asserts `[200, 409, 409]` and `COUNT(*) == 1`)
  - `test_r12_db_unique_constraint_blocks_duplicate_po`
  - `test_r12_vendor_cannot_see_draft_po_and_isolation_404`

### How the user performs it in the portal

1. Sign in as **`procurement@example.com`** (`SEED_PASSWORD`).
2. Open **RFQs** → select an expired open RFQ with bids → under **Comparison and scoring**, click **Award** → **Confirm award**.
3. The awarded banner immediately shows **`Draft order: PO-xxxx`** — click **Open PO-xxxx** (or open **Purchase orders** in the sidebar under **Draft**).
4. Verify the copied vendor name, source RFQ code, delivery lead time, snapshot line items, total, and **`v1 Current`** version.
5. **Verify vendor isolation:** sign in as the winning vendor → open **Purchase orders** → confirm the `Draft` PO is **not visible yet**.
6. **Verify duplicate award blocked (Swagger):** re-send `POST /api/v1/rfqs/{rfq_id}/award` → returns **`409`**, and only one PO exists.

---

## R13 — Finance Approval Threshold & No Self-Approval

> **Requirement:** *Orders above a configurable amount need finance approval. The person who created an order cannot approve it.*

### How it has been achieved

- **Database ([0009_r13_po_approvals.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0009_r13_po_approvals.py), [models.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/models.py)):**
  - Added `issued_at`, `issued_by`, `cancelled_at`, and `cancel_reason` on `purchase_orders`.
  - New table `approvals`: `id`, `po_id` FK (`ON DELETE CASCADE`), `version_no`, `requested_by`, `decided_by`, `decision` (`CHECK IN ('pending', 'approved', 'rejected')`), `note`, `threshold_amount NUMERIC(14,2)` (snapshot of threshold at request time), `requested_at`, `decided_at`.
  - Partial unique index `ix_approvals_one_pending` (`po_id WHERE decision = 'pending'`) ensures at most one pending approval per PO.
  - Seeded `po_approval_threshold = 100000` in `settings` (editable live by Admin; validated as integer `0..1,000,000,000` in [routes/settings.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/settings.py#L23-L25)).
- **Centralized PO status machine ([services/purchase_orders.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/purchase_orders.py), [routes/purchase_orders.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/purchase_orders.py)):**

  | Current status | Action | Next status | Role | Rule |
  | --- | --- | --- | --- | --- |
  | `draft` | `submit-approval` | `pending_approval` | `procurement` | Creates `pending` row in `approvals` with threshold snapshot |
  | `pending_approval` | `approve` | `approved` | `finance` | Blocked if `created_by == user.id` or `requested_by == user.id` (**`409 self_approval_not_allowed`**) |
  | `pending_approval` | `reject` | `draft` | `finance` | Same self-review block; written `reason` required (`422`) |
  | `draft` | `issue` | `issued` | `procurement` | Blocked if `total_amount > threshold` (**`409 approval_required`**) |
  | `approved` | `issue` | `issued` | `procurement` | Allowed regardless of amount; makes PO visible to winning vendor |
  | `draft` / `pending_approval` / `approved` | `cancel` | `cancelled` | `procurement` | Required `reason`; closes any open pending approval |

  - Every action locks the PO row (`SELECT ... FOR UPDATE`) and logs atomically to `audit_logs` (`po.approval_requested`, `po.approved`, `po.rejected`, `po.issued`, `po.cancelled`).
- **Frontend ([PurchaseOrdersView.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/PurchaseOrdersView.jsx), [InternalViews.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/InternalViews.jsx)):**
  - Displays a threshold warning banner on high-value drafts (*"Above the approval threshold (`100,000.00`) — finance approval is required before issuing this order"*).
  - Role-aware actions: **Submit for approval**, **Approve order**, **Reject to draft**, **Issue order**, **Cancel order**.
  - Self-approval warning replaces buttons if the signed-in Finance user created or submitted the order.
  - **Approvals** timeline card on the right (internal only; hidden from vendors).
  - Admin **Settings** screen edits `po_approval_threshold` live with zero restart.
  - Audit log filter includes `po.created`, `po.approval_requested`, `po.approved`, `po.rejected`, `po.issued`, and `po.cancelled`.
- **Automated tests ([test_r13_po_approvals.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r13_po_approvals.py)):**
  - `test_r13_low_value_po_issued_directly_and_visible_to_vendor`
  - `test_r13_high_value_po_requires_finance_approval_and_reject_cycle`
  - `test_r13_creator_cannot_approve_own_order_even_with_finance_role`
  - `test_r13_configurable_threshold_and_cancel_closes_pending_approval`

### How the user performs it in the portal

1. **Edit threshold (optional):** Sign in as **`admin@example.com`** → **Settings** → adjust `po_approval_threshold` (default `100000`) → click **Save**.
2. **Low-value order (`<= threshold`):** As **`procurement@example.com`**, open the `Draft` PO → click **Issue order** directly (no Finance step required).
3. **High-value order (`> threshold`):**
   - As **`procurement@example.com`**, open the `Draft` PO → click **Submit for approval** (status becomes **`Pending approval`**).
   - Sign in as **`finance@example.com`** → **Purchase orders** → **Pending approval** → open the PO.
   - *(Optional)* Enter a reason and click **Reject to draft**, then re-submit from Procurement.
   - Enter an optional note and click **Approve order** (status becomes **`Approved`**).
   - Sign back in as **`procurement@example.com`** → click **Issue order** (status becomes **`Issued`**).
4. **Verify vendor visibility:** Sign in as the winning vendor → open **Purchase orders** → confirm the **`Issued`** PO is now visible (with internal **Approvals** and threshold hidden).

---

## R14 — PO Revisions & Vendor Re-Acknowledgement

> **Requirement:** *Changing an issued order creates a new version, which the vendor must acknowledge again.*

### How it has been achieved

- **Database ([0010_r14_po_versions_ack.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0010_r14_po_versions_ack.py), [models.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/models.py)):**
  - Added `acknowledged_at` and `acknowledged_version_no` on `purchase_orders`.
  - Added `change_reason`, `acknowledged_by`, and `acknowledged_at` on `po_versions`.
- **API & business rules ([services/purchase_orders.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/purchase_orders.py), [routes/purchase_orders.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/purchase_orders.py)):**
  - `POST /api/v1/purchase-orders/{po_id}/revise` *(procurement only)*:
    - Allowed when `status` is `'issued'` or `'acknowledged'` (`409 invalid_transition` otherwise).
    - Requires a non-blank `change_reason` (`422`) and at least 1 line item; recomputes `line_total` and `total_amount` on the server with `Decimal` (`ROUND_HALF_UP`).
    - Inserts a **new `po_versions` row (`version_no + 1`)** + new `po_items` snapshot — old versions remain untouched forever.
    - Resets `acknowledged_at = None` and `acknowledged_version_no = None`.
    - **Protects `R13`:** if the revised total exceeds `po_approval_threshold`, moves status back to **`draft`** (requiring Finance approval and re-issue before the vendor sees the revised version). Otherwise sets status to **`issued`** so the vendor can immediately re-acknowledge.
    - Logs `po.revised` in `audit_logs` with `old_version_no`, `version_no`, `old_total`, `total_amount`, `change_reason`, and `requires_reapproval`.
  - `POST /api/v1/purchase-orders/{po_id}/acknowledge` *(winning vendor only; `404` for other vendors, `403` for internal roles)*:
    - Requires `status == 'issued'` (`409 invalid_transition` if already acknowledged or awaiting re-approval).
    - Sets `status = 'acknowledged'`, `acknowledged_at`, `acknowledged_version_no` on `purchase_orders`, and stamps `acknowledged_by` / `acknowledged_at` on the current `po_versions` row.
    - Logs `po.acknowledged` in `audit_logs`.
- **Frontend ([PurchaseOrdersView.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/PurchaseOrdersView.jsx), [InternalViews.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/InternalViews.jsx)):**
  - **Vendor view:** displays **Acknowledge order (`vN`)** button when `status === 'issued'`, and an **Acknowledged version `vN`** banner once accepted.
  - **Procurement view:** displays **Revise order** button on `issued` / `acknowledged` POs, opening an inline editor for delivery days, notes, line items (add/remove/edit qty & price with live total), and required **Reason for change**.
  - **Versions card:** displays every version (`v2 Current`, `v1 Acknowledged`), change reason, delivery days, total, acceptance timestamp, and an expandable **Items** table.
  - Audit log filter includes `po.revised` and `po.acknowledged`.
- **Automated tests ([test_r14_po_revisions.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r14_po_revisions.py)):**
  - `test_r14_revise_low_value_po_resets_acknowledgement_and_preserves_v1`
  - `test_r14_revise_above_threshold_requires_finance_reapproval`

### How the user performs it in the portal

1. **Vendor acknowledges `v1`:** Sign in as the winning vendor → open the **`Issued`** PO → click **Acknowledge order (v1)**. Status becomes **`Acknowledged`**.
2. **Procurement revises to `v2`:** Sign in as **`procurement@example.com`** → open the PO → click **Revise order** → update quantities/prices/delivery days, enter a **Reason for change** → click **Create revision v2**.
   - If the new total is **`<= po_approval_threshold`**: PO re-issues directly as **`Issued`** (acknowledgement cleared).
   - If the new total is **`> po_approval_threshold`**: PO moves to **`Draft`** and must go through **R13 Finance approval → Issue** before the vendor sees `v2`.
3. **Compare versions:** Under **Versions**, click **Items** on both **`v2 Current`** and **`v1 Acknowledged`** to confirm `v1` remained frozen with its original items and acceptance timestamp.
4. **Vendor re-acknowledges `v2`:** Sign in as the winning vendor → open the **`Issued`** PO → click **Acknowledge order (v2)**.
5. **Confirm audit trail:** As **`admin@example.com`**, check **Audit log** for `po.revised` and `po.acknowledged`.

---

## Running the Automated Test Suite

```powershell
cd C:\Users\AryanRohan\Downloads\vendor-portal-v1\vendor-portal
docker compose exec -e DATABASE_URL=postgresql+psycopg://postgres:postgres@db:5432/portal_test api pytest -v --cov=app
```

Current result: **`58 passed, 0 failed`** (`94%` total coverage across `app/`).
