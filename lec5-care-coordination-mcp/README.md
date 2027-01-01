# Care-coordination MCP servers (lecture 5)

A runnable local slice of the care-coordination assistant design, built with the `mcp-builder` skill and the
MCP Python SDK (v2). It puts into code the controls from the use case's
[HLSA](../docs/use-cases/care-coordination-assistant/hlsa/hlsa.md),
[threat model](../docs/use-cases/care-coordination-assistant/security/threat-model.md) and
[implementation plan](../docs/use-cases/care-coordination-assistant/implementation-plan.md).
**All data is synthetic.** No real EHR, scheduling system, identity provider or cloud account is used.

## What is here

| Part | What it does | Requirements |
|---|---|---|
| `cca/ehr_server.py`: **EHR MCP server** | Read-only tools `ehr_list_patients`, `ehr_get_patient_summary`, `ehr_get_discharge_info`. Reads EHR A and B in parallel, labels every item with its source, flags conflicts (never resolves them), degrades when one EHR is down, returns note text as untrusted data. No write tool exists. | FR-02, FR-03, FR-14, FR-15, BR-02, BR-09 |
| `cca/scheduling_server.py`: **Scheduling MCP server** | `scheduling_find_slots` across systems X, Y, Z (parallel, per-system timeout, names unavailable systems). `scheduling_prepare_booking` / `scheduling_prepare_referral` only create a pending request. `scheduling_get_request_status`. | FR-04, FR-05, FR-15, BR-03, BR-10 |
| `approve.py`: **human approval** | The coordinator reviews the exact request in their terminal and approves or rejects it. Approval is signed and bound to the parameter hash, the approver, a 15-minute expiry and a one-time nonce. | BR-01, FR-06, FR-07, FR-08 |
| `cca/write_service.py`: **write tools** | Books or refers only with a valid approval, as the approver with their own token. Refuses forged, expired, reused, tampered or rejected approvals. A repeat returns the original confirmation. Not reachable by the model. | FR-06, FR-07, FR-13 |
| `cca/guard.py`, `audit.py`, `identity.py`, `resilience.py`, `untrusted.py`: **shared controls** | Per-user tokens from a vault (never in output), patient pinning, hash-chained audit log written for every call including refusals (fail closed), retries with backoff, circuit breaker. | FR-09, FR-10, BR-04, BR-05, NFR-04, NFR-05 |

The design choice that matters most: **the model has no tool that can book or refer.** Text injected into a
record (patient P003 carries an example) can at most get a request *prepared*; a person still has to approve it.

## Run it

Needs [uv](https://docs.astral.sh/uv/). From this folder:

```bash
uv sync
uv run pytest -q                      # 30 tests
```

Try a server in the MCP Inspector:

```bash
npx @modelcontextprotocol/inspector -e CCA_USER=coord.alice uv run python -m cca.ehr_server
```

Connect both servers to Claude Code by adding this to `.mcp.json` in the folder you run Claude Code from
(use the absolute path to this folder):

```json
{
  "mcpServers": {
    "ehr": {"command": "uv", "args": ["run", "--quiet", "--directory", "/ABS/PATH/lec5-care-coordination-mcp", "python", "-m", "cca.ehr_server"],
            "env": {"CCA_USER": "coord.alice"}},
    "scheduling": {"command": "uv", "args": ["run", "--quiet", "--directory", "/ABS/PATH/lec5-care-coordination-mcp", "python", "-m", "cca.scheduling_server"],
                   "env": {"CCA_USER": "coord.alice"}}
  }
}
```

Then ask, for example, *"P001 was discharged this week. What follow-ups does she need, and prepare the earliest
cardiology booking."* Approve what it prepared in a separate terminal:

```bash
CCA_USER=coord.alice uv run python approve.py list
CCA_USER=coord.alice uv run python approve.py approve wrq_...     # shows the request, asks "yes"
CCA_USER=coord.alice uv run python approve.py reject  wrq_... --reason "wrong clinic"
```

Runtime state (pending requests, bookings, referrals, audit log, approval key) goes to `state/`
(or `CCA_STATE_DIR`) and is git-ignored.

### Environment variables

| Variable | Purpose |
|---|---|
| `CCA_USER` | Coordinator the server acts for (`coord.alice`: P001–P004, `coord.bob`: P005–P006). |
| `CCA_STATE_DIR` | Where runtime state is written. Default `./state`. |
| `CCA_DOWN` | Simulate outages, e.g. `ehr_b,sched_z`. |
| `CCA_SLOW` | Simulate latency, e.g. `ehr_b:5` (the backend timeout is 2 s). |
| `CCA_APPROVAL_KEY` | Approval signing key. If unset, a random key is created in the state folder (mode 600). |

## What the tests prove

- **Capabilities:** the EHR server exposes only read-only tools, and the scheduling server has no direct write tool (plan T-020).
- **Reads:**
  - conflicting doses across the two EHRs are flagged, not resolved;
  - a patient off the coordinator's panel is refused and the refusal is audited;
  - a down or slow EHR gives a partial result that names the missing system;
  - the injected note is wrapped as untrusted text and flagged;
  - no token appears in output or the audit log;
  - the backend sees the coordinator's own identity.
- **Writes:**
  - preparing a request books nothing;
  - an approved booking happens exactly once, as the approver;
  - unapproved, forged, expired, replayed, cross-request, tampered and rejected approvals are all refused;
  - writes are audited with the request ID and both people.
- **Resilience and audit:**
  - the circuit breaker opens, then half-opens and recovers;
  - editing any audit record breaks the hash chain.

## What is simplified compared with the design

| Design | Here |
|---|---|
| Tool Gateway as a separate service, user taken from a verified sign-in assertion (SEC-07) | Each server owns the same checks in `Guard`; the user comes from `CCA_USER` because the server is started per coordinator |
| Per-user OAuth (SMART on FHIR) with tokens in AWS Secrets Manager | `data/vault.json` with fake tokens; backends accept only the matching user's token |
| KMS-signed approvals in an approval UI, second approver configurable (Q5) | HMAC-signed approvals from a CLI |
| Audit in S3 Object Lock with a hash chain | Local append-only JSONL with the same hash chain |
| Real EHR and scheduling adapters; referral target still open (Q3) | Synthetic JSON backends with fault injection |
