# Vendor Portal — R8 to R11 Documentation

Complete implementation reference and user guide for **`R8` through `R11`** (RFQs, sealed bids, quotation revisions, and weighted scoring & award) in `vendor-portal-v1`.

*(Note: **`R7`** — daily document expiry alerts & blocking expired mandatory docs on quotations — is intentionally deferred and will be documented separately once implemented.)*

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

## R8 — RFQs, Line Items & Approved Vendor Invitations

> **Requirement:** *An RFQ has line items, a deadline and a list of invited approved vendors. Others cannot see it.*

### How it has been achieved

- **Database ([0005_r8_rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0005_r8_rfqs.py), [models.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/models.py)):**
  - Sequence `rfq_code_seq` generates readable codes (`RFQ-0001`, `RFQ-0002`, …).
  - `rfqs`: `id`, unique `rfq_code`, `title`, `description`, `deadline` (UTC `TIMESTAMPTZ`, indexed), `status` (`CHECK IN ('draft', 'open', 'cancelled', 'awarded')` after migration `0007`), `cancel_reason`, `created_by`, `published_at`, `cancelled_at`.
  - `rfq_items`: `rfq_id` FK (`ON DELETE CASCADE`), `line_order`, `description`, `quantity NUMERIC(12,2)` (`CHECK quantity > 0`), `unit`.
  - `rfq_invitations`: `rfq_id` FK (`ON DELETE CASCADE`), `vendor_id` FK, `invited_by`, `invited_at`, `UNIQUE (rfq_id, vendor_id)`.
- **Centralized isolation filter ([repositories/rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/repositories/rfqs.py)):**
  - Every RFQ query passes through `scoped_rfqs(stmt, user)`:
    ```python
    def scoped_rfqs(stmt, user: User):
        if user.role == "vendor":
            invited = exists(
                select(RFQInvitation.id).where(
                    RFQInvitation.rfq_id == RFQ.id,
                    RFQInvitation.vendor_id == user.vendor_id,
                )
            )
            return stmt.where(RFQ.status != "draft", invited)
        return stmt
    ```
  - Draft RFQs and RFQs where the vendor is **not invited** return the **exact same `404 not_found` response** as a missing UUID.
  - Vendors never receive `invited_count` (`null`) or the `invitations` list (`null`), so they cannot see competitor names or counts.
- **API & business rules ([services/rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/rfqs.py), [routes/rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/rfqs.py)):**
  - `GET /api/v1/rfqs` — server-side paging (`limit`, `offset`), filtering (`status`, `q`), and sorting (`deadline`, `title`, `updated_at`).
  - `GET /api/v1/rfqs/summary` — internal only (`total`, `by_status`).
  - `POST /api/v1/rfqs` *(procurement only)* — creates a `draft` RFQ; deduplicates `vendor_ids`; rejects nonexistent vendors (`404`) and non-`approved` vendors (`409 vendor_not_approved`).
  - `PATCH /api/v1/rfqs/{id}` *(procurement only)* — edits title, description, deadline, line items, and invitations while `status == 'draft'` (`409 invalid_transition` after publish).
  - `POST /api/v1/rfqs/{id}/publish` *(procurement only)* — requires at least 1 line item, at least 1 invited vendor, and a future deadline (`422 incomplete_rfq` otherwise). **Re-checks** that every invited vendor is still `approved` (blocks if a vendor was suspended after being added to the draft), transitions `draft → open`, and records `published_at`.
  - `POST /api/v1/rfqs/{id}/cancel` *(procurement only)* — allowed from `draft` or `open`, requires a non-blank `reason`, sets `status = 'cancelled'`.
  - All mutations write `rfq.created`, `rfq.updated`, `rfq.published`, and `rfq.cancelled` to `audit_logs`.
- **Frontend ([RfqsView.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/RfqsView.jsx)):**
  - Internal view: stat cards, status tabs (`All`, `Draft`, `Open`, `Awarded`, `Cancelled`), search, **New RFQ** builder (line items + deadline + approved-vendor selector), **Edit draft**, **Publish RFQ**, **Cancel RFQ** (with reason).
  - Vendor view: sees only published RFQs they were invited to (no `Draft` tab, no invited vendor list or count).
- **Automated tests ([test_r8_rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r8_rfqs.py)):**
  - `test_r8_create_edit_and_publish_rfq`
  - `test_r8_only_approved_vendors_can_be_invited`
  - `test_r8_publish_validates_completeness_deadline_and_rechecks_suspension`
  - `test_r8_uninvited_vendor_gets_identical_404_and_no_competitor_leak`
  - `test_r8_permissions_locked_after_publish_and_cancel_audit`

### How the user performs it in the portal

1. **Ensure at least two approved vendors exist** (onboarded via `R4`–`R5`).
2. Sign in as **`procurement@example.com`** (`SEED_PASSWORD`).
3. Open **RFQs** in the left sidebar → click **New RFQ**.
4. Enter a **Title**, optional **Description**, and a **future Deadline** (local time, stored in UTC).
5. Add one or more **Line items** (description, quantity, unit).
6. Select one or more **approved vendors** under **Invite approved vendors** → click **Save draft RFQ**.
   - While in **Draft**, invited vendors **cannot** see it yet.
   - Use **Edit draft** if you want to adjust line items, deadline, or invited vendors.
7. Click **Publish RFQ** → status changes to **Open** and editing is locked.
8. **Verify vendor isolation:**
   - Sign in as an **invited approved vendor** → open **RFQs** → you see the RFQ and its line items, with **no** competitor list or invitation count.
   - Sign in as an **uninvited vendor** → **RFQs** is empty; calling `GET /api/v1/rfqs/{rfq_id}` in Swagger returns **`404`**.

---

## R9 — Sealed Bids

> **Requirement:** *Bids are sealed: before the deadline, internal users see how many quotations arrived, but no prices.*
>
> **Hard rule:** *Remove prices in the API response. Hiding them in React does not count.*

### How it has been achieved

- **Database ([0006_r9_sealed_quotations.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0006_r9_sealed_quotations.py), [models.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/models.py)):**
  - `quotations`: one quotation per vendor per RFQ (`UNIQUE (rfq_id, vendor_id)`), tracks `current_revision_no`.
  - `quotation_revisions`: immutable revision rows (`UNIQUE (quotation_id, revision_no)`), `delivery_days` (`CHECK > 0`), `notes`, `total_amount NUMERIC(14,2)` (`CHECK >= 0`), `submitted_at`.
  - `quotation_items`: per-item prices (`UNIQUE (revision_id, rfq_item_id)`), `unit_price NUMERIC(14,2)` (`CHECK >= 0`), `line_total NUMERIC(14,2)` (`CHECK >= 0`).
- **Server-side pricing & sealing ([services/rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/rfqs.py), [routes/rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/rfqs.py)):**
  - `PUT /api/v1/rfqs/{rfq_id}/quotation` *(vendor only)*:
    - Requires invited `open` RFQ, `approved` vendor (`409 vendor_not_approved` if suspended), and server UTC time `< rfq.deadline` (`409 deadline_passed`).
    - Requires an exact match of `rfq_item_id`s (no missing, duplicate, or foreign items) and non-negative unit prices (`422`).
    - Ignores any client-supplied total; computes `line_total` and `total_amount` on the server with `Decimal` quantized `ROUND_HALF_UP`.
    - **Audit log safety:** records `quotation.submitted` with **only** `rfq_code`, `vendor_code`, `revision_no`, and `item_count` — **zero prices, totals, delivery days, or notes** (so even an Admin reading the audit log cannot peek at sealed bids early).
  - `GET /api/v1/rfqs/{rfq_id}/quotation` *(vendor only)* — returns only the caller's own current quotation (`404` if not yet submitted or uninvited).
  - `GET /api/v1/rfqs/{rfq_id}/quotations` *(internal only; `403` for vendors)*:
    - **Before deadline (`now < rfq.deadline`):** returns **`409 bids_sealed`** with zero prices or vendor identities.
    - **After deadline:** returns all latest quotations with full line-item breakdown.
  - On `GET /api/v1/rfqs` and `GET /api/v1/rfqs/{rfq_id}`:
    - Internal users receive `bids_received` (count only) and `bids_sealed` (`true`/`false`), with **zero price fields**.
    - Vendors receive `bids_received: null` (never learn competitor bid count) and `my_quotation_submitted` (`true`/`false`).
- **Frontend ([RfqsView.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/RfqsView.jsx), [InternalViews.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/InternalViews.jsx)):**
  - Vendor view: **Your quotation** form with per-item unit price inputs, live estimated total preview, delivery lead time (days), optional notes, and saved summary after submission/deadline.
  - Internal view (before deadline): **Bids received** count + quiet notice *"Bids are sealed until `<deadline>`"* (zero prices, zero vendor names).
  - Internal view (after deadline): **Submitted quotations** table with expandable **Items** breakdown.
  - Audit log filter includes `quotation.submitted`.
- **Automated tests ([test_r9_sealed_bids.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r9_sealed_bids.py)):**
  - `test_r9_vendor_submits_quotation_and_server_computes_totals`
  - `test_r9_internal_sees_count_only_and_zero_prices_before_deadline` (asserts raw JSON of list, detail, sealed `409`, and `audit_logs` contain none of the submitted price strings or notes)
  - `test_r9_unsealed_after_deadline_internal_only`
  - `test_r9_vendor_never_sees_competitor_count_or_prices`
  - `test_r9_suspended_late_and_cancelled_cannot_submit`

### How the user performs it in the portal

1. **Vendor submits a bid:** Sign in as an invited approved vendor → open an **Open** RFQ → enter **Unit price** for each item, **Delivery lead time (days)**, and optional **Notes** → click **Submit quotation**.
2. **Verify bids are sealed (internal):** Sign in as **`procurement@example.com`** (or `finance` / `admin`) → open the same RFQ → verify you see **Bids received: 1** and *"Bids are sealed until..."* with **no prices and no vendor name**.
3. **Verify API refuses early access (Swagger):** Authorize as an internal user at http://localhost:8000/docs and call `GET /api/v1/rfqs/{rfq_id}/quotations` → returns **`409 bids_sealed`**.
4. **Verify Audit log leaks no prices:** As **`admin@example.com`**, open **Audit log** → filter by **`quotation.submitted`** → click **Details** → confirm only `rfq_code`, `vendor_code`, `revision_no`, and `item_count` appear.
5. **Preview unsealing after deadline:** In Adminer (`portal` → `rfqs`), update the RFQ's `deadline` to a past timestamp → refresh the internal RFQ detail page → **Submitted quotations** now displays the vendor name, delivery days, total, and expandable **Items**.

---

## R10 — Quotation Revisions & Server Clock

> **Requirement:** *Vendors can revise a quotation until the deadline, and every revision is kept. The server clock decides lateness.*

### How it has been achieved

- **Database & concurrency:** Reuses `quotations`, `quotation_revisions`, and `quotation_items` from migration `0006` (no extra migration required).
  - `submit_quotation` locks both the `rfqs` and `quotations` rows (`SELECT ... FOR UPDATE`) and inserts a brand-new `quotation_revisions` row with `revision_no = current_revision_no + 1`.
  - Old revisions are never overwritten or deleted.
  - Unique constraint `uq_quotation_revision_no` (`quotation_id`, `revision_no`) prevents duplicate revision numbers under simultaneous requests.
  - **Server clock:** lateness is evaluated strictly as `security.now() >= _normalize_utc(rfq.deadline)`. Any client-supplied timestamp (e.g. `submitted_at`) is ignored by the schema.
- **API endpoints ([repositories/rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/repositories/rfqs.py#L199-L253), [services/rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/rfqs.py#L360-L390), [routes/rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/rfqs.py#L110-L135)):**
  - `GET /api/v1/rfqs/{rfq_id}/quotation/revisions` *(vendor only)* — returns all revisions of the caller's own quotation newest-first in 2 queries (no N+1). Returns `404` if uninvited or no quotation yet.
  - `GET /api/v1/rfqs/{rfq_id}/quotations/{quotation_id}/revisions` *(internal only; `403` for vendors)*:
    - **Before deadline:** returns **`409 bids_sealed`** (prevents peeking at older revision prices).
    - **After deadline:** returns all revisions for that quotation (`404` if `quotation_id` does not belong to `rfq_id`).
- **Frontend ([RfqsView.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/RfqsView.jsx#L349-L767)):**
  - Reusable `RevisionHistoryList` displays `vN (Current)`, `vN-1`, …, total amount, delivery days, submission timestamp, notes, and expandable **Items** table.
  - Vendor view: **Revision history** appears beneath **Your quotation** and refreshes immediately after every update.
  - Internal view (after deadline only): **History** button on each quotation row lazy-loads and expands the full revision history across the full table width.
- **Automated tests ([test_r10_revisions.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r10_revisions.py)):**
  - `test_r10_every_revision_is_preserved_and_immutable`
  - `test_r10_server_clock_decides_lateness` (monkeypatches `security.now()` to `deadline - 1s` → `200`, and `deadline` with fake past `submitted_at` → `409 deadline_passed`)
  - `test_r10_internal_revision_history_sealed_until_deadline`
  - `test_r10_vendor_revision_history_is_isolated_and_mismatched_ids_404`

### How the user performs it in the portal

1. Sign in as an invited approved vendor → open an **Open** RFQ (before its deadline).
2. Submit an initial quotation (`v1`), then change a unit price, delivery days, or note and click **Update quotation** (`v2`).
3. Scroll to **Revision history** below the form → verify both **`v2 Current`** and **`v1`** are listed with their timestamps, totals, and expandable **Items**.
4. **Verify after-deadline lock & internal review:**
   - Move the RFQ's `deadline` to the past in Adminer → as the vendor, the submit/update form disappears (read-only summary remains), and calling `PUT /api/v1/rfqs/{rfq_id}/quotation` returns **`409 deadline_passed`**.
   - As **`procurement@example.com`**, open the RFQ → under **Submitted quotations**, click **History** on the vendor's row to inspect both `v2` and `v1`.

---

## R11 — Side-by-Side Comparison, Weighted Scoring & Award

> **Requirement:** *After the deadline, procurement compares quotations side by side and scores them on weighted price, delivery time and vendor rating. Awarding a bid other than the top score requires a written reason.*

### How it has been achieved

- **Database ([0007_r11_scoring_and_award.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0007_r11_scoring_and_award.py), [models.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/models.py)):**
  - `vendors.rating NUMERIC(3,2)` (`CHECK rating >= 1.00 AND rating <= 5.00`, neutral default **`3.00`**).
  - `rfq_status` check updated to `('draft', 'open', 'cancelled', 'awarded')`.
  - `rfqs` columns added: `awarded_quotation_id` (unique FK → `quotations.id`), `awarded_by` (FK → `users.id`, indexed), `awarded_at` (`TIMESTAMPTZ`), `award_reason` (`VARCHAR(500)`), `score_snapshot` (`JSONB`).
  - Default scoring weights seeded in `settings`: `rfq_weight_price = 60`, `rfq_weight_delivery = 25`, `rfq_weight_rating = 15` (configurable `0–100`; must sum to `100`).
- **Scoring formula ([services/rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/rfqs.py#L392-L598)):**
  - All calculations use `Decimal` quantized `ROUND_HALF_UP` to 2 decimal places (never float).
  - Uses each vendor's **latest revision** (`current_revision_no`):
    - **Price score:** `(lowest_total / vendor_total) × 100` *(if `lowest_total == 0`, zero bids get `100.00` and non-zero bids get `0.00`)*
    - **Delivery score:** `(fastest_days / vendor_days) × 100`
    - **Rating score:** `(vendor_rating / 5.00) × 100`
    - **Total score:** `(price_score × w_price + delivery_score × w_delivery + rating_score × w_rating) / 100`
  - Ties share the same `rank` (`1, 1, 3`) and all tied top bidders have `is_top_score: true`.
- **API endpoints ([routes/vendors.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/vendors.py), [routes/rfqs.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/rfqs.py), [routes/settings.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/settings.py)):**
  - `PATCH /api/v1/vendors/{vendor_id}/rating` *(procurement or admin)* — updates rating (`1.00–5.00`) and logs `vendor.rating_updated`.
  - `GET /api/v1/rfqs/{rfq_id}/comparison` *(internal only; `403` for vendors)*:
    - Before deadline → **`409 bids_sealed`**.
    - Invalid weight sum → **`422 invalid_scoring_weights`**.
    - After deadline → returns weights, ranked scorecard entries, and side-by-side line-item matrix with `is_lowest` per item.
  - `POST /api/v1/rfqs/{rfq_id}/award` *(procurement only; locked with `SELECT ... FOR UPDATE`)*:
    - Must be `open` (`409 invalid_transition`) and after deadline (`409 bids_sealed`).
    - Recomputes scores on the server (never trusts client scores).
    - If selected quotation is **not** `is_top_score` and `reason` is missing/blank → **`422 override_reason_required`**.
    - Sets `status = 'awarded'`, stores `awarded_quotation_id`, `awarded_by`, `awarded_at`, `award_reason`, and immutable **`score_snapshot`** (so future weight/rating edits don't alter historical award data), and logs `rfq.awarded`.
    - Vendors never receive `awarded_quotation_id`, `award_reason`, or `score_snapshot`.
- **Frontend ([InternalViews.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/InternalViews.jsx), [RfqsView.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/RfqsView.jsx#L770-L1014)):**
  - **Vendors → detail:** inline **Vendor rating** (`1.00–5.00`) editor for Procurement and Admin.
  - **Settings (Admin):** `rfq_weight_price`, `rfq_weight_delivery`, `rfq_weight_rating`.
  - **RFQs → detail (after deadline, internal):** full-width **Comparison and scoring** card showing weights, ranked scorecard, side-by-side line-item matrix (highlighting lowest unit price per line), inline **Award** confirmation (requiring written reason for rank `#2+`), and awarded summary banner.
  - **Audit log filter:** includes `vendor.rating_updated` and `rfq.awarded`.
- **Automated tests ([test_r11_comparison_award.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r11_comparison_award.py)):**
  - `test_r11_weighted_scoring_and_side_by_side_matrix`
  - `test_r11_award_top_score_without_reason_and_override_requires_reason`
  - `test_r11_ties_custom_weights_and_snapshot_stability`

### How the user performs it in the portal

1. **Set vendor ratings:** As **`procurement@example.com`** (or `admin@example.com`), open **Vendors** → pick each approved vendor → update **Vendor rating** (`1.00–5.00`) → click **Save**.
2. **Review or adjust weights (optional):** As **`admin@example.com`**, open **Settings** → adjust `rfq_weight_price`, `rfq_weight_delivery`, and `rfq_weight_rating` so they sum to `100` → click **Save**.
3. **Compare bids after deadline:**
   - Ensure an RFQ has bids from 2+ vendors and move its `deadline` to the past in Adminer (`portal` → `rfqs`).
   - Open the RFQ as **`procurement@example.com`** → scroll to **Comparison and scoring**.
   - Review each vendor's price score, delivery score, rating score, **total score**, **rank**, and the **Side-by-side line items** matrix.
4. **Award a bid:**
   - Click **Award** on a rank **#1** vendor → confirm without needing a reason, **or**
   - Click **Award** on a rank **#2+** vendor → try confirming with a blank reason (blocked!) → enter a written reason → click **Confirm award**.
5. **Confirm audit trail:** As **`admin@example.com`**, open **Audit log** → filter by **`rfq.awarded`** and **`vendor.rating_updated`**.

---

## Running the Automated Test Suite

```powershell
cd C:\Users\AryanRohan\Downloads\vendor-portal-v1\vendor-portal
docker compose exec -e DATABASE_URL=postgresql+psycopg://postgres:postgres@db:5432/portal_test api pytest -v --cov=app
```

Current result: **`48 passed, 0 failed`** (`93%` total coverage across `app/`).
