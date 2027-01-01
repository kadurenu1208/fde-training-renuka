# Claims Data MCP server (lab) — commercial-claims-triage

Lecture 6 homework: take an MCP server from requirement to a running, hardened container. This is the
**Claims Data MCP server** from the commercial-claims-triage design. It fronts the legacy claims system (a SQLite
stand-in seeded with synthetic data) for four platform services, masks high-risk identifiers before anything
leaves it, and gates write-back behind a preview and a single-use approval token.

Document chain it implements (all in `docs/use-cases/commercial-claims-triage/`):

| Step | Document | Used for |
|---|---|---|
| Requirement | `requirement.md` | FR/BR/NFR IDs |
| HLSA | `hlsa/hlsa.md` (ADR-02 MCP in front of the legacy adapter, ADR-03 masking at the boundary, ADR-04 two-step write-back) | component and decisions |
| Threat model | `security/threat-model.md` section 6.2, SEC-06 to SEC-24 | what the server must enforce, and the test for each |
| API spec | `api-spec/README.md` section 6 | the tool contract; the nine JSON Schemas in `cdm/schemas/` are extracted from it verbatim |
| Plan | `implementation-plan.md` milestone M1, T-006 to T-035 | task IDs in every module's `Implements:` line |

## Tools and who may call them

| Tool | intake | triage-graph | review-approval | jobs | Notes |
|---|---|---|---|---|---|
| `list_new_claims` | ✔ | | | ✔ | since ≤ 7 days back, cursor paging, no PII |
| `get_claim` | | ✔ | | | `routing` view (no names/contacts, role labels) or `full` view; computed flags and features |
| `list_documents` | | ✔ | | | masked file names; availability: withheld for card data, size, type |
| `get_document_text` | | ✔ | | | ≤ 50 pages; each page in an `untrusted` envelope; low-OCR or masking failure → `[PAGE_WITHHELD]` |
| `get_prior_claims` | | ✔ | | | same policy / same insured; dates, line, status, paid band only |
| `get_claim_dates` | | | | ✔ | batch of ≤ 100 for the deadline tracker |
| `route_to_manual_queue` | | ✔ | | ✔ | changes the queue only; idempotent per claim and run; no approval (H-Q2) |
| `prepare_writeback` | | | ✔ | | verifies the approver assertion, validates the payload, returns a preview and a `cwt_` token |
| `commit_writeback` | | | ✔ | | token + fresh assertion only; writes the stored payload; replay returns the original receipt |

`tools/list` shows each caller only its own tools; anything else is `FORBIDDEN`, audited and counted.

## How a call is processed (`cdm/server.py`)

caller from the bearer JWT → allow-list (default deny) → per-caller rate limit → JSON Schema validation
(`additionalProperties: false`, errors name the field and rule, never the value) → handler → outbound masking pass over
every string → 1 MB cap → audit row **in the same SQLite transaction** as the call's effects → commit. If the audit
insert fails, everything rolls back and the caller gets `AUDIT_UNAVAILABLE`.

Masking (`cdm/masking.py`) follows the threat model's SEC-11 rules: normalise a shadow copy (NFKC, zero-width and bidi
removed, line breaks inside digit runs, OCR look-alikes next to a keyword), typed fields, keyword context, patterns
with Luhn/ABA/IBAN checksums, deliberate over-masking of bare 9-digit runs, and typed placeholders (`[SSN_1]`,
`[TIN_2]`, `[BANK_ACCT_1]`, `[ROUTING_1]`, `[CARD_1]`) numbered from the claim's structured fields so the same value
has the same placeholder in every tool. It is one-way: no map is stored and no last-4 is ever shown.

## Run it

```bash
./scripts/init_secrets.sh                 # once: random lab signing keys in ./secrets (git-ignored)
docker compose up --build -d
curl http://127.0.0.1:8000/health         # {"status":"ok"}
./scripts/container_check.sh              # SEC-22/SEC-23 checks against the running container
uv run python scripts/demo.py             # end-to-end flow over Streamable HTTP with real caller tokens
uv run python scripts/mint_token.py caller triage-graph      # a token for your own client (10 min)
docker compose down -v                    # stop and delete the data volume (fresh seed next start)
```

Connect any MCP client to `http://127.0.0.1:8000/mcp` with `Authorization: Bearer <token>`; for example
`npx @modelcontextprotocol/inspector` with a header. Audit records go to stdout as JSON lines (`docker compose logs`).

**This machine only:** the snap-installed Docker on kernel 7.0 cannot start *any* container that has
`no-new-privileges` (even a stock `python:3.12-slim` exits with `operation not permitted`). The compose file keeps the
setting (SEC-23); for a local run here, drop it with an override on stdin:

```bash
printf 'services:\n  claims-data-mcp:\n    security_opt: !reset []\n' | docker compose -f compose.yaml -f - up --build -d
```

## Tests

```bash
uv sync
uv run pytest -q                 # 124 tests, about 70 s (most of it the 200-iteration property test)
uv run pytest -q -m masking      # SEC-14 release gate only
```

| File | What it proves |
|---|---|
| `test_contract.py` | exactly nine tools across the four callers; 4 × 9 allow-list matrix with audit and metric; annotations; injection/fuzz inputs rejected without echo and DB unchanged; every read output validates against its schema |
| `test_masking.py` | 272-case positive corpus 100% masked with the right category; 132 negatives (phones, dates, amounts, ZIP+4, claim/policy numbers) 100% preserved; consistent numbering across tools; fail-closed on masking error and low OCR; no raw value or last-4 from any caller's tools; 200-iteration property test with an independent detector |
| `test_writeback.py` | happy path; token stored only as a hash; replay; expiry by clock injection; wrong approver; wrong caller binding; tampered stored payload; legacy change between prepare and commit; revoke on re-prepare; concurrent double commit writes once; retry with 1 s/4 s backoff; `WRITE_FAILED` after 3; bad payloads (extra field, HTML, over-length, raw SSN, bank account, bad assignment); five kinds of invalid approver assertion |
| `test_operations.py` | unknown and protected columns never returned; prior-claims summaries; manual-queue routing changes only the queue and is idempotent; audit row per call, append-only, no raw values, fails closed; rate limit; legacy outage; withheld documents; untrusted escaped envelope; signing keys never in output, logs or DB; DB file 0600; fixtures use only synthetic ranges (SEC-24) |
| `test_http.py` | real HTTP on a local port: `/health` without a token; 401 `{"error":"unauthenticated"}` and an audit row for missing, expired, wrong-audience, bad-signature, unknown-client, over-long and malformed tokens; foreign `Origin` → 403; `tools/list` filtered by the token |

## Where this differs from the documents

| # | Item | What the lab does |
|---|---|---|
| L-1 | SEC-22 TLS 1.2+ (plan T-012 suggested a self-signed cert in the lab) | Not done: plain HTTP bound to `127.0.0.1` and the Compose network. TLS belongs to the mesh (mTLS) in prod |
| L-2 | SEC-23 image scan (Trivy/Grype) and SBOM | Not run: no scanner installed on this machine. Base images are digest-pinned; deps come from the hash-pinned `uv.lock` |
| L-3 | API spec `list_documents` `mime_type` enum has no value for an unsupported file | Local schema adds `application/octet-stream` for `withheld_unsupported_type` documents; spec should be updated |
| L-4 | SEC-17 "shared token store" (G-6) | SQLite, single writer: calls are serialised with one lock. Fine for the lab, not for several replicas |
| L-5 | SEC-20 "1 MB response" | Enforced, but unreachable with the per-call 200,000-character text cap, so there is no test for it |
| L-6 | Canonical JSON for the payload hash (RFC 8785) | Sorted keys, no whitespace; equal to RFC 8785 for this payload (strings and a string array, no numbers) |
| L-7 | 401 body | The SDK's OAuth error body is replaced with `{"error":"unauthenticated"}`; its `WWW-Authenticate` header stays |
| L-8 | T-035 lab CI workflow | Not added; `uv run pytest` is the gate for now |
| L-9 | `no-new-privileges` | In `compose.yaml`; dropped only for the local run on this machine (see above) |

Synthetic data only (SEC-24): SSNs 987-65-4320..4329, TIN/EIN/ITIN values starting with 9, published test card
numbers, generated ABA and IBAN values, and "Example" names.
