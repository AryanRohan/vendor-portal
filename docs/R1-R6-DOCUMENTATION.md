# Vendor Portal — R1 to R6 Documentation

Complete implementation reference and user guide for **`R1` through `R6`** (plus supporting audit trail **`R21`**) in `vendor-portal-v1`.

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

## R1 — Sessions & Rotating Refresh Tokens

> **Requirement:** *Login issues a short-lived access token and a rotating refresh token. Reusing an old refresh token ends the whole session.*

### How it has been achieved

- **Database ([0001_initial.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0001_initial.py), [models.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/models.py)):**
  - `roles`: fixed lookup table (`admin`, `procurement`, `finance`, `vendor`).
  - `users`: stores lowercased unique `email`, bcrypt `password_hash`, `role` FK, and `is_active`.
  - `auth_sessions`: one row per login (`id`, `user_id`, `user_agent`, `created_at`, `last_refreshed_at`, `revoked_at`, `revoke_reason`).
  - `refresh_tokens`: stores **SHA-256 `token_hash` only** (raw refresh tokens are never persisted), `session_id` FK, `expires_at`, `used_at`.
- **Token design ([security.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/security.py), [config.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/config.py)):**
  - **Access token:** HS256 JWT containing `sub` (user ID), `sid` (session ID), `iat`, and `exp` (default **15 minutes**). Kept in JavaScript memory only (never `localStorage`).
  - **Refresh token:** cryptographically random opaque token (default **7 days**) stored in an `HttpOnly`, `SameSite=Strict` cookie scoped to `Path=/api/v1/auth`.
- **Revocation & rotation ([services/auth.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/auth.py), [routes/auth.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/auth.py), [deps.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/deps.py)):**
  - `POST /api/v1/auth/login` — verifies email + bcrypt password + `is_active`, opens an `auth_sessions` row, issues token pair, logs `auth.login`.
  - `POST /api/v1/auth/register` — public vendor self-registration; **ignores any client-supplied role** (always assigns `vendor`), creates the linked `Vendor` + `User`, opens a session, logs `auth.register`.
  - `POST /api/v1/auth/refresh` — acquires a row lock (`SELECT ... FOR UPDATE`) on `refresh_tokens`:
    - If valid and unused: marks `used_at = now()`, updates `auth_sessions.last_refreshed_at`, inserts a brand-new `refresh_tokens` row, and returns a new access token + cookie.
    - If **`used_at` is already set (token reuse)**: immediately sets `auth_sessions.revoked_at = now()` with `revoke_reason = 'token_reuse'`, logs `auth.refresh_reuse_detected` in `audit_logs`, clears the cookie, and returns **`401 token_reused`**.
  - Every authenticated request verifies `auth_sessions.revoked_at IS NULL` and `users.is_active = true`, so revoked sessions stop working immediately even if the JWT has not expired yet.
  - `POST /api/v1/auth/logout` and `POST /api/v1/auth/logout-all` revoke the current session or all active sessions.
  - `GET /api/v1/auth/sessions` and `DELETE /api/v1/auth/sessions/{session_id}` let users view and revoke only their own sessions (`404` for other users' IDs).
  - `POST /api/v1/auth/change-password` updates the password and revokes every **other** active session (`revoke_reason = 'password_changed'`). Wrong current password returns `422 invalid_credentials` and counts toward `R3` lockout.
  - Deactivating a user via `PATCH /api/v1/users/{id}` (`is_active: false`) immediately revokes all their active sessions (`revoke_reason = 'deactivated'`).
- **Frontend concurrency protection ([api.js](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/api.js)):**
  - Uses `navigator.locks.request('vp-refresh', ...)` so simultaneous `401` responses share **one** refresh call instead of accidentally triggering false token-reuse revocation.
- **Automated tests ([test_r1_auth.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r1_auth.py)):**
  - `test_r1_login_issues_access_and_httponly_refresh_cookie`
  - `test_r1_refresh_token_rotates_and_reuse_ends_entire_session`
  - `test_r1_expired_refresh_token_rejected`
  - `test_r1_logout_and_logout_all_revoke_sessions`
  - `test_r1_session_list_and_revoke_own_only`
  - `test_r1_change_password_revokes_other_sessions`
  - `test_r1_register_always_vendor_and_opens_session`
  - `test_r1_deactivated_user_revoked_and_blocked`

### How the user performs it in the portal

1. **Sign in / Register:**
   - Open http://localhost:5173.
   - Use **Sign in** with your email and password, or switch to **Register** (company name, tax ID, full name, email, 10+ char password) to create a vendor account and sign in automatically.
2. **Manage active sign-ins:**
   - Sign in on two browsers (e.g. normal window + Incognito).
   - Open **Account** in the left sidebar → view both entries under **Active sign-ins**.
   - Click **Revoke** on another device, **Sign out** on the current device, or **Sign out all** to end every session.
3. **Change password:**
   - Open **Account** → enter **Current password** and **New password** → click **Update password**. Your current session stays open and all other devices are signed out.
4. **Verify token reuse detection (API / Swagger):**
   - Call `POST /api/v1/auth/login` and copy the `refresh_token` cookie value (`T1`).
   - Call `POST /api/v1/auth/refresh` (issues cookie `T2`).
   - Send cookie `T1` back to `POST /api/v1/auth/refresh` → API returns **`401 token_reused`**.
   - Now try `T2` or the old access token → both return **`401`**.
   - Log in as `admin@example.com` → **Audit log** → filter by `auth.refresh_reuse_detected`.

---

## R2 — Vendor Data Isolation

> **Requirement:** *A vendor user can never read or change another vendor's data, including by guessing an ID in the URL. The API returns `404`.*

### How it has been achieved

- **Database ([0002_vendors_r2.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0002_vendors_r2.py), [models.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/models.py)):**
  - `users.vendor_id` FK → `vendors.id` (indexed).
  - PostgreSQL constraint `CHECK ((role = 'vendor') = (vendor_id IS NOT NULL))` (`user_vendor_link`) guarantees every vendor login is tied to exactly one vendor and internal staff never are.
  - Every vendor-owned table (`vendor_contacts`, `vendor_bank_details`, `vendor_documents`, `vendor_status_history`) carries an indexed `vendor_id` FK.
- **Centralized query filter ([repositories/vendors.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/repositories/vendors.py)):**
  - All vendor-owned queries pass through one shared helper:
    ```python
    def scoped(query, user: User, vendor_column):
        if user.role == "vendor":
            return query.where(vendor_column == user.vendor_id)
        return query
    ```
  - Missing records and records belonging to another vendor return the **exact same `404 not_found` response** (prevents existence probing).
- **Role separation ([routes/vendors.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/vendors.py)):**
  - Vendor users can only call `/me` endpoints and scoped reads/downloads for their own ID.
  - Internal endpoints (`/summary`, `/bank-changes/pending`, `/{id}/decision`, `/{id}/bank-changes/{changeId}/approve|reject`) enforce `require(...)` (`403` for vendor).
- **Automated tests ([test_r2_isolation.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r2_isolation.py)):**
  - `test_r2_vendor_list_returns_only_own_vendor`
  - `test_r2_vendor_gets_404_on_every_other_vendor_resource` (checks detail, history, document download, contact edit/delete, document delete, bank change cancel)
  - `test_r2_internal_roles_can_view_all_vendors`
  - `test_r2_duplicate_tax_id_returns_409`
  - `test_r2_db_enforces_vendor_user_link`
  - `test_r2_audit_log_records_vendor_create_and_update`

### How the user performs it in the portal

1. **In the UI:**
   - Register **Vendor A** and **Vendor B** on http://localhost:5173.
   - Logged in as **Vendor A**, you only see **Onboarding / Company profile** for Vendor A — there is no vendor directory or search.
   - Logged in as **Admin**, **Procurement**, or **Finance**, open **Vendors** to view all registered vendors.
2. **Direct URL / ID guessing check (Swagger UI):**
   - Find **Vendor B's** UUID in Adminer (`vendors` table).
   - Open http://localhost:8000/docs, call `POST /api/v1/auth/login` as **Vendor A**, click **Authorize**, and paste Vendor A's `access_token`.
   - Call `GET /api/v1/vendors` → returns **only Vendor A**.
   - Call `GET /api/v1/vendors/{vendor-b-id}` → returns **`404 Vendor not found`**.
   - Call `GET /api/v1/vendors/{vendor-b-id}/history` → **`404`**.
   - Call `GET /api/v1/vendors/{vendor-b-id}/documents/{vendor-b-doc-id}/download` → **`404`**.
   - Call `DELETE /api/v1/vendors/me/contacts/{vendor-b-contact-id}` → **`404`**.

---

## R3 — Account Lockout

> **Requirement:** *Five failed logins within 15 minutes lock the account for 15 minutes.*

### How it has been achieved

- **Database ([0003_r3_to_r6.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0003_r3_to_r6.py)):**
  - `users.locked_until` (`TIMESTAMPTZ`, nullable).
  - `login_failures` (`id`, `user_id` FK indexed, `at`).
  - `settings` (JSONB key-value table): `login_max_failures` (`5`), `login_window_minutes` (`15`), `login_lockout_minutes` (`15`).
- **Backend enforcement ([services/auth.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/auth.py), [services/users.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/users.py), [routes/settings.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/settings.py)):**
  - Both `login` and `change_password` acquire a row lock (`SELECT ... FOR UPDATE`) on `users`, so **parallel password guesses are serialized and all counted**.
  - Unknown emails run a dummy bcrypt verification to keep timing consistent.
  - Only failures inside `now() - login_window_minutes` count.
  - On the 5th failure within 15 minutes: sets `locked_until = now() + 15 min`, clears `login_failures`, and logs `user.locked` in `audit_logs`.
  - While `locked_until > now()`, even the **correct password** returns **`423 account_locked`**.
  - Successful login (after lockout expires) clears `login_failures` and resets `locked_until`.
  - **Admin unlock:** `POST /api/v1/users/{id}/unlock` clears `locked_until` and `login_failures` and logs `user.unlocked`.
  - **Admin settings:** `GET /api/v1/settings` and `PATCH /api/v1/settings/{key}` update thresholds live (with validation: integer ranges `1–20` / `1–1440`) and log `setting.updated`.
- **Automated tests ([test_r3_lockout.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r3_lockout.py), [test_review_fixes.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_review_fixes.py)):**
  - `test_r3_five_failures_lock_account_for_15_minutes`
  - `test_r3_parallel_guesses_are_all_counted`
  - `test_r3_old_failures_outside_window_do_not_lock`
  - `test_r3_admin_unlock_and_settings`
  - `test_r3_password_guessing_through_change_password_locks`

### How the user performs it in the portal

1. **Trigger lockout:** On http://localhost:5173, enter a valid account's email and a **wrong password 5 times** (each returns *"Email or password is incorrect"*).
2. **Confirm lock:** On the 6th attempt — even with the **correct password** — sign-in is blocked with *"Too many failed attempts. Try again later"* (HTTP `423`).
3. **Wait or unlock as Admin:**
   - Either wait 15 minutes (automatic unlock), or sign in as **`admin@example.com`**.
   - Open **Users** → the locked account displays **`Locked until <timestamp>`** → click **Unlock**.
   - The user can sign in immediately again.
4. **Configure thresholds (Admin):**
   - Open **Settings** → adjust `login_max_failures`, `login_window_minutes`, or `login_lockout_minutes` → click **Save**. Changes take effect immediately without restarting Docker.

---

## R4 — Multi-Step Vendor Registration (Draft & Resume)

> **Requirement:** *Registration is a multi-step form (company, contacts, tax, bank, documents) that saves drafts and resumes.*

### How it has been achieved

- **Database ([0003_r3_to_r6.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0003_r3_to_r6.py), [0004_tax_id_any_case.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0004_tax_id_any_case.py)):**
  - `vendors`: expanded with `legal_name`, `business_type`, `category`, `website`, `address`, `city`, `state`, `postal_code`, `country`, `tax_country`, `tax_registered_name`, `onboarding_step` (`CHECK` in `company | contacts | tax | bank | documents`).
  - Unique case-insensitive index `ix_vendors_tax_id_upper` on `upper(tax_id)` (prevents `abc-1` and `ABC-1` duplicates).
  - `vendor_contacts`: multiple contacts per vendor with partial unique index `ix_vendor_contacts_one_primary` ensuring **at most 1 primary contact**.
  - `vendor_bank_details`: draft bank record saved with `status = 'active'`.
  - `vendor_documents`: metadata (`doc_type`, `is_mandatory`, `document_number`, `filename`, `content_type`, `size_bytes` `CHECK 1..10485760`, unique `storage_key`, `issued_at`, `expires_at`).
- **File storage & validation ([storage.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/storage.py)):**
  - Abstract `Storage` interface backed by `LocalStorage` (`backend/uploads/`) with path-traversal protection (`target.resolve().is_relative_to(self.root)`).
  - Validates extension (`.pdf`, `.jpg`, `.jpeg`, `.png`), MIME type, **magic bytes** (`%PDF-`, `\xff\xd8\xff`, `\x89PNG\r\n\x1a\n`), non-empty body, and `<= 10 MB`.
  - Cleans up the disk file if the DB commit fails.
- **Validation & completeness rules ([services/vendors.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/vendors.py)):**
  - `GET /api/v1/vendors/me` returns the full profile, contacts, bank details, documents, status history, `missing` checklist map, and `mandatory_doc_types`.
  - `PATCH /api/v1/vendors/me` allows saving **partial** fields and `onboarding_step` while `status == 'draft'` (`409` otherwise). Blank/whitespace values are rejected (`422`).
  - Contacts CRUD (`POST/PATCH/DELETE /api/v1/vendors/me/contacts`): first contact auto-becomes primary; promoting another contact unsets the previous one; unsetting the only primary returns `409 primary_required`; deleting the primary promotes a remaining contact.
  - Documents (`POST /api/v1/vendors/me/documents`, `DELETE /api/v1/vendors/me/documents/{id}`, `GET /api/v1/vendors/{id}/documents/{doc_id}/download`):
    - **Server decides `is_mandatory`** strictly from `settings.mandatory_doc_types` (vendors cannot override it).
    - Rejects `expires_at < issued_at` (`422`).
    - Allowed while `draft` or `approved` (for renewals); delete allowed only in `draft`.
  - `PUT /api/v1/vendors/me/bank` saves or updates the draft bank record (`409` once vendor leaves `draft`).
  - `POST /api/v1/vendors/me/submit` verifies all required items (`name`, `legal_name`, `country`, ≥1 contact, `tax_id`, `tax_country`, bank record, and **non-expired** mandatory documents from `settings`) → returns `422 incomplete_profile` with exact missing keys, or transitions `draft → submitted`.
- **Frontend ([VendorOnboarding.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/VendorOnboarding.jsx)):**
  - 5-step horizontal stepper (**Company → Contacts → Tax → Bank → Documents**) with green completion dots and a live **Submission checklist** panel with direct **Complete / Edit** links.
  - **Submit application** stays disabled until all checklist items are complete.
- **Automated tests ([test_r4_r6_onboarding.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r4_r6_onboarding.py), [test_review_fixes.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_review_fixes.py)):**
  - `test_r4_draft_save_resume_contacts_and_submit`
  - `test_r4_upload_validation_and_download`
  - `test_r4_expired_mandatory_document_cannot_be_submitted`
  - `test_r4_vendor_cannot_decide_what_is_mandatory`
  - `test_r4_expiry_before_issue_date_is_refused`
  - `test_r4_there_is_always_one_primary_contact`
  - `test_r4_blank_values_are_refused`
  - `test_r4_tax_id_is_unique_regardless_of_capitals`

### How the user performs it in the portal

1. **Register** a new vendor account on http://localhost:5173 — you land straight on the **Vendor onboarding** 5-step wizard.
2. Fill **Company** (Display name, Legal name, Business type, Category, Website, Country, Address) → click **Save and continue**.
3. **Test resume:** Click **Sign out**, then **Sign in** again with the same email & password → the wizard resumes directly on **Contacts** with your Company fields preserved.
4. On **Contacts**: add one or more contacts (try adding a second marked **Primary** — the primary label moves cleanly). Use **Edit** / **Remove** as needed, then click **Continue to Tax**.
5. On **Tax**: confirm **Tax ID**, enter **Tax country** and **Registered tax name** → click **Save and continue**.
6. On **Bank**: enter **Bank name**, **Account holder**, **Account number**, **Routing / IFSC code**, and optional **SWIFT code** → click **Save bank details** → **Continue to Documents**.
7. On **Documents**: select **Tax certificate** (and optional doc number, issued date, expiry date), choose a valid **PDF, JPG, or PNG (`<= 10 MB`)** → click **Upload document**. Verify **Download** and **Delete** work.
8. Check the **Submission checklist** on the right shows all 5 green dots → click **Submit application**. Status changes to **Submitted** and editing locks.

---

## R5 — Controlled Vendor Status Lifecycle

> **Requirement:** *Vendor status moves only through Draft, Submitted, Under review, then Approved or Rejected. A reviewer can send it back with a reason. An approved vendor can be suspended.*

### How it has been achieved

- **Database ([0002_vendors_r2.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0002_vendors_r2.py), [0003_r3_to_r6.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0003_r3_to_r6.py)):**
  - `vendors.status` enforced with `CHECK (status IN ('draft', 'submitted', 'under_review', 'approved', 'rejected', 'suspended'))`.
  - `vendors.rejection_reason`, `submitted_at`, `reviewed_at`, `reviewed_by`, `suspended_at`.
  - `vendor_status_history`: dedicated timeline table (`from_status`, `to_status`, `reason`, `changed_by`, `changed_at`).
- **Centralized state machine ([services/vendors.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/vendors.py)):**

  | Current status | Action | Next status | Role | Reason required? |
  | --- | --- | --- | --- | --- |
  | `draft` | `submit` | `submitted` | `vendor` | No |
  | `submitted` | `start_review` | `under_review` | `procurement` | No |
  | `under_review` | `approve` | `approved` | `procurement` | No |
  | `under_review` | `reject` | `rejected` | `procurement` | **Yes** |
  | `under_review` | `send_back` | `draft` | `procurement` | **Yes** |
  | `approved` | `suspend` | `suspended` | `procurement` | **Yes** |
  | `suspended` | `reinstate` | `approved` | `procurement` | **Yes** |

  - `POST /api/v1/vendors/{id}/decision` locks the vendor row (`FOR UPDATE`):
    - Any transition not in the table returns **`409 invalid_transition`**.
    - Wrong role returns **`403 forbidden`**.
    - Missing reason when required returns **`422 reason_required`**.
    - `approve` re-runs completeness validation (including ensuring mandatory documents have **not expired** since submission; otherwise **`422 incomplete_profile`**).
    - `rejected` is terminal (cannot edit, resubmit, or approve).
    - Every transition writes **`vendor_status_history` + `audit_logs`** inside the same transaction.
- **Frontend ([InternalViews.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/InternalViews.jsx)):**
  - **Vendors** queue with status filter tabs + live counts + search.
  - **Vendor Detail** shows only the valid action buttons for the vendor's current status (Procurement only), plus the **Status history** timeline showing actor name, timestamp, and reason.
  - On the vendor side, send-back / rejection / suspension reasons render in a prominent **Reviewer note** banner.
- **Automated tests ([test_r4_r6_onboarding.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r4_r6_onboarding.py), [test_review_fixes.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_review_fixes.py)):**
  - `test_r5_status_machine_send_back_suspend_reinstate`
  - `test_r5_cannot_approve_once_a_mandatory_document_expired`

### How the user performs it in the portal

1. Sign in as **`procurement@example.com`** (`SEED_PASSWORD`).
2. On **Vendors**, filter by **Submitted** → click the vendor row.
3. Review company details, tax details, contacts, bank details (masked with eye toggle), and click **Download** on uploaded documents.
4. Click **Start review** → status moves to **Under review**.
5. **Send back flow:** Enter a reason in **Review note or reason** → click **Send back**. Vendor returns to **Draft**; when the vendor logs back in, they see the note, fix the issue, and click **Submit application** again.
6. **Approve flow:** Click **Start review** → click **Approve**. Status becomes **Approved**.
7. **Reject flow:** From **Under review**, enter a reason → click **Reject** (terminal — vendor is locked).
8. **Suspend / Reinstate flow:** On an **Approved** vendor, enter a reason → click **Suspend vendor**. Later, enter a reason → click **Reinstate vendor**.
9. Check the **Status history** card on the right to verify every transition is recorded with user, timestamp, and reason.

---

## R6 — Dual-Approval Bank Detail Changes

> **Requirement:** *Changing bank details on an approved vendor needs approval by a second internal user. The old details stay active until then.*

### How it has been achieved

- **Database ([0003_r3_to_r6.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/migrations/versions/0003_r3_to_r6.py)):**
  - `vendor_bank_details` (`status` `CHECK IN ('pending', 'active', 'superseded', 'rejected')`, `requested_by`, `approved_by`, `requested_at`, `reviewed_at`, `review_note`).
  - **Two PostgreSQL partial unique indexes** guarantee integrity even under concurrent requests:
    - `ix_vendor_bank_one_active` (`vendor_id WHERE status = 'active'`) — at most **1 active** bank record per vendor.
    - `ix_vendor_bank_one_pending` (`vendor_id WHERE status = 'pending'`) — at most **1 pending** change request per vendor.
- **API & rules ([services/vendors.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/services/vendors.py#L446-L544), [routes/vendors.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/app/routes/vendors.py#L160-L197)):**
  - Direct edits (`PUT /api/v1/vendors/me/bank`) are blocked (**`409 not_allowed`**) once the vendor leaves `draft`.
  - **Request change** (allowed only when `vendor.status == 'approved'`):
    - Vendor: `POST /api/v1/vendors/me/bank-changes`
    - Internal (`procurement`, `finance`, `admin`): `POST /api/v1/vendors/{id}/bank-changes`
    - Inserts a `pending` row; **existing `active` record stays untouched**. Duplicate/parallel pending request returns **`409 pending_change_exists`**.
  - **Approve** (`POST /api/v1/vendors/{id}/bank-changes/{change_id}/approve`):
    - Internal only (`403` for vendors).
    - Requires `vendor.status == 'approved'` (`409` if suspended).
    - **Four-eyes check:** if `requested_by == current_user.id`, returns **`409 self_approval_not_allowed`**.
    - Locks vendor and bank rows (`FOR UPDATE`), marks old `active` → `superseded` (flushed first to satisfy unique index), promotes `pending` → `active`, and records `vendor.bank_change_approved` in `audit_logs` (account number masked to last 4 digits).
  - **Reject** (`POST /api/v1/vendors/{id}/bank-changes/{change_id}/reject`): same second-user check, requires `reason`, marks `pending` → `rejected`, leaves old `active` bank untouched.
  - **Cancel** (`DELETE /api/v1/vendors/{id}/bank-changes/{change_id}`): only the original requester can cancel their pending request.
  - **Pending queue:** `GET /api/v1/vendors/bank-changes/pending` (internal only) returns side-by-side current active vs requested replacement details.
- **Frontend ([InternalViews.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/InternalViews.jsx), [VendorOnboarding.jsx](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/frontend/src/VendorOnboarding.jsx)):**
  - Account numbers are masked by default (`••••9012`) with an eye toggle to reveal/hide.
  - Dedicated **Bank approvals** tab (with live sidebar count badge) shows side-by-side **Current active account** vs **Requested replacement**.
  - The requester only sees *"Awaiting another internal user"* and **Cancel request**; any other internal user sees **Approve change** and **Reject**.
- **Automated tests ([test_r4_r6_onboarding.py](file:///C:/Users/AryanRohan/Downloads/vendor-portal-v1/vendor-portal/backend/tests/test_r4_r6_onboarding.py)):**
  - `test_r6_dual_approval_and_parallel_pending_constraint` (tests direct PUT blocked, parallel requests yielding `[201, 409]`, self-approve blocked, vendor blocked, 2nd internal user promotes & supersedes, and DB partial unique index rejecting two active records).

### How the user performs it in the portal

1. **Request a bank change (on an `Approved` vendor):**
   - **As Procurement** (`procurement@example.com`): open **Vendors** → click the approved vendor → under **Bank details**, fill **Request bank detail change** → click **Submit request**.
   - *(Alternatively, as the **Vendor**: open **Company profile** → under **Bank details**, fill **Request bank detail change** → click **Submit request**.)*
2. **Confirm old bank stays active:**
   - The original bank record remains **`Active`**.
   - The sidebar **Bank approvals** badge increments to `1`.
   - If you initiated the request as `procurement@example.com`, opening **Bank approvals** shows **Awaiting another internal user** and only **Cancel request** (you cannot approve it yourself).
3. **Approve as a second internal user:**
   - Sign out and sign in as **`finance@example.com`** (or **`admin@example.com`**).
   - Open **Bank approvals** (default landing page for Finance).
   - Compare **Current active account** vs **Requested replacement** (click the eye icon to reveal full account numbers if needed).
   - Enter an optional note and click **Approve change** *(or enter a reason and click **Reject**)*.
4. **Confirm activation:**
   - On the vendor's **Company profile** (and in **Vendors → Bank details**), the new bank account is now **`Active`**, and the previous one is preserved as **`Superseded`**.

---

## Supporting Audit Log (`R21`)

All state changes and security events across `R1`–`R6` are recorded atomically in `audit_logs` via `audit.record()` inside the same transaction as the change.

- **Database guarantee:** PostgreSQL trigger `audit_no_change` rejects every `UPDATE`, `DELETE`, and `TRUNCATE` on `audit_logs` with `ERROR: audit_logs is append-only`.
- **How to view:** Sign in as `admin@example.com` → **Audit log** → filter by action → click **Details** to inspect `old_value` and `new_value` JSON.
- **How to verify immutability:** In Adminer (http://localhost:8080 → **SQL command**), run `DELETE FROM audit_logs;` — PostgreSQL blocks it.

---

## Running the Automated Test Suite

```powershell
cd C:\Users\AryanRohan\Downloads\vendor-portal-v1\vendor-portal
docker compose exec -e DATABASE_URL=postgresql+psycopg://postgres:postgres@db:5432/portal_test api pytest -v --cov=app
```

Current result: **`31 passed, 0 failed`** (`91%` total coverage).
