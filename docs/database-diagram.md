# Database Diagram — Vendor Portal (Week 1 / Migration `0004`)

Schema matching PostgreSQL 16 database `portal` at Alembic revision **`0004 (head)`** (`12` application tables + `alembic_version`).

## Entity-Relationship Diagram

```mermaid
erDiagram
    roles {
        varchar code PK
        varchar label
        varchar description
    }

    users {
        uuid id PK
        varchar email UK
        varchar name
        varchar password_hash
        varchar role FK
        uuid vendor_id FK "nullable, required iff role=vendor"
        boolean is_active
        timestamptz locked_until
        timestamptz created_at
        timestamptz updated_at
    }

    auth_sessions {
        uuid id PK
        uuid user_id FK
        varchar user_agent
        timestamptz created_at
        timestamptz last_refreshed_at
        timestamptz revoked_at
        varchar revoke_reason
    }

    refresh_tokens {
        varchar token_hash PK "SHA-256 hash only"
        uuid session_id FK
        timestamptz created_at
        timestamptz expires_at
        timestamptz used_at
    }

    login_failures {
        int id PK
        uuid user_id FK
        timestamptz at
    }

    vendors {
        uuid id PK
        varchar vendor_code UK "VND-0001 via sequence"
        varchar name
        varchar legal_name
        varchar business_type
        varchar category
        varchar website
        varchar address
        varchar city
        varchar state
        varchar postal_code
        varchar country
        varchar tax_id UK "also unique on upper(tax_id)"
        varchar tax_country
        varchar tax_registered_name
        varchar status "CHECK enum"
        varchar onboarding_step "CHECK enum"
        varchar rejection_reason
        timestamptz submitted_at
        timestamptz reviewed_at
        uuid reviewed_by FK
        timestamptz suspended_at
        timestamptz created_at
        timestamptz updated_at
    }

    vendor_contacts {
        uuid id PK
        uuid vendor_id FK
        varchar name
        varchar email
        varchar phone
        varchar role_title
        boolean is_primary "max 1 true per vendor"
        timestamptz created_at
        timestamptz updated_at
    }

    vendor_bank_details {
        uuid id PK
        uuid vendor_id FK
        varchar bank_name
        varchar account_holder
        varchar account_number
        varchar routing_code
        varchar swift_code
        varchar status "pending|active|superseded|rejected"
        uuid requested_by FK
        uuid approved_by FK
        timestamptz requested_at
        timestamptz reviewed_at
        varchar review_note
    }

    vendor_documents {
        uuid id PK
        uuid vendor_id FK
        varchar doc_type "CHECK enum"
        boolean is_mandatory
        varchar document_number
        varchar filename
        varchar content_type
        int size_bytes "CHECK 1..10485760"
        varchar storage_key UK
        date issued_at
        date expires_at
        uuid uploaded_by FK
        timestamptz uploaded_at
    }

    vendor_status_history {
        int id PK
        uuid vendor_id FK
        varchar from_status
        varchar to_status
        varchar reason
        uuid changed_by FK
        timestamptz changed_at
    }

    settings {
        varchar key PK
        jsonb value
        varchar description
        uuid updated_by FK
        timestamptz updated_at
    }

    audit_logs {
        int id PK
        timestamptz at
        uuid user_id FK
        varchar action
        varchar entity
        uuid entity_id
        jsonb old_value
        jsonb new_value
    }

    roles ||--o{ users : "assigns"
    vendors ||--o| users : "links vendor login"
    users ||--o{ auth_sessions : "opens"
    auth_sessions ||--o{ refresh_tokens : "rotates"
    users ||--o{ login_failures : "records"

    vendors ||--o{ vendor_contacts : "has"
    vendors ||--o{ vendor_bank_details : "has"
    vendors ||--o{ vendor_documents : "uploads"
    vendors ||--o{ vendor_status_history : "logs"

    users ||--o{ vendors : "reviewed_by"
    users ||--o{ vendor_bank_details : "requested_by / approved_by"
    users ||--o{ vendor_documents : "uploaded_by"
    users ||--o{ vendor_status_history : "changed_by"
    users ||--o{ settings : "updated_by"
    users ||--o{ audit_logs : "actor"
```

## Key Database Constraints & Indexes

| Table | Constraint / Index | Purpose |
| --- | --- | --- |
| `users` | `CHECK ((role = 'vendor') = (vendor_id IS NOT NULL))` | Vendor logins always link to one vendor; internal staff never do (`R2`). |
| `vendors` | `ix_vendors_tax_id_upper` (`UNIQUE` on `upper(tax_id)`) | Blocks duplicate tax IDs regardless of capitalization (`R4`, migration `0004`). |
| `vendors` | `vendor_status`, `vendor_onboarding_step` `CHECK` | Restricts status and wizard step to valid enums (`R4`, `R5`). |
| `vendor_contacts` | `ix_vendor_contacts_one_primary` (`WHERE is_primary = true`) | Guarantees at most **1 primary contact** per vendor (`R4`). |
| `vendor_bank_details` | `ix_vendor_bank_one_active` (`WHERE status = 'active'`) | Guarantees at most **1 active bank account** per vendor (`R6`). |
| `vendor_bank_details` | `ix_vendor_bank_one_pending` (`WHERE status = 'pending'`) | Guarantees at most **1 pending change request** per vendor even under concurrency (`R6`). |
| `vendor_documents` | `vendor_doc_size` (`CHECK size_bytes > 0 AND size_bytes <= 10485760`) | Enforces 10 MB upload ceiling at DB level (`R4`). |
| `vendor_documents` | `ix_vendor_documents_expires_at` | Supports future expiry scanning (`R7`). |
| `audit_logs` | Trigger `audit_no_change` (`BEFORE UPDATE OR DELETE OR TRUNCATE`) | Makes audit history strictly append-only (`R21`). |

## Migrations

1. `0001_initial.py` — `roles`, `users`, `auth_sessions`, `refresh_tokens`, `audit_logs` + append-only trigger (`R1`, `R21`)
2. `0002_vendors_r2.py` — `vendor_code_seq`, `vendors`, `users.vendor_id` + `user_vendor_link` (`R2`)
3. `0003_r3_to_r6.py` — `login_failures`, `settings`, expanded `vendors`, `vendor_contacts`, `vendor_bank_details`, `vendor_documents`, `vendor_status_history` (`R3–R6`)
4. `0004_tax_id_any_case.py` — case-insensitive unique index on `upper(tax_id)` (`R4`)
