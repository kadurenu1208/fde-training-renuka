# API conventions

| Topic | Convention | Why |
|---|---|---|
| Versioning | `/v1/...` in the path; breaking changes mean `/v2` | Callers upgrade deliberately |
| Naming | Plural nouns, kebab-case paths, camelCase JSON fields | Predictable |
| Auth | OAuth2 (authorization code for users, client credentials for services); scopes like `appointments:read`, `appointments:write` | Least privilege; read/write separation |
| Acting user | Calls carry the end user's identity, not a shared admin | Audit and per-user authorisation |
| Writes | `Idempotency-Key` header required on POST that creates or triggers something; same key returns the same result | Safe retries, no double bookings or payments |
| Async AI work | `202 Accepted` + `Location` of a status resource; states such as `queued`, `running`, `pending_approval`, `completed`, `failed` | Model calls can be slow; approvals are part of the state |
| Errors | `application/problem+json` (RFC 9457) with `type`, `title`, `status`, `detail`, `traceId`; no stack traces or internal hostnames | Consistent, safe errors |
| Pagination | Cursor-based: `limit`, `cursor`; response `nextCursor` | Stable under inserts |
| Sensitive data | Never in paths or query strings (they end up in logs); use the body or opaque IDs | PHI/PII protection |
| Health | `GET /health` (no auth) returns `{"status":"ok"}` | Runtime contract for the platform |
| Rate limits | Document `429` with `Retry-After` | Callers back off correctly |
| Traceability | `x-requirement-ids: [FR-03, SEC-02]` on each operation | Links the contract to the requirements |
| Examples | Synthetic only | No real data in specs |
