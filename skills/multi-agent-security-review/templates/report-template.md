# Security review: <system name>

| | |
|---|---|
| Date | <YYYY-MM-DD> |
| Reviewer | <name / "Claude (multi-agent-security-review skill)"> |
| Scope | <paths, docs, commit> |
| Method | Code and design review against the MAS threat catalogue (OWASP LLM Top 10 2025, OWASP Agentic AI threats); <tests or scripts run, if any> |

## 1. Executive summary

<3-5 sentences: what the system does, overall risk posture, the one or two things to fix first.>

| Critical | High | Medium | Low | Info |
|---|---|---|---|---|
| n | n | n | n | n |

## 2. System overview

### Components

| Component | Type (LLM / deterministic) | Decides | Tools / APIs | Data | Actions reversible? |
|---|---|---|---|---|---|

### Architecture and trust boundaries

```mermaid
flowchart LR
  %% mark trust boundaries with subgraphs or dashed edges
```

### Untrusted inputs and side-effecting actions

| Untrusted input | Reaches | Gate(s) before action |
|---|---|---|

## 3. Findings

| ID | Title | Severity | Status | Threat | Location |
|---|---|---|---|---|---|
| F-01 | | | Confirmed / Plausible | MAS-xx | file:line |

### F-01 <title>

- **Severity**: <Critical/High/Medium/Low/Info>, with the reason (impact x likelihood, adjustments)
- **Status**: Confirmed / Plausible
- **Threat**: MAS-xx (OWASP LLMxx / Txx)
- **Evidence**: `path/file.py:line`, with a short quote or description
- **Scenario**: how an attacker or a normal failure triggers it, step by step
- **Impact**: what goes wrong (money, data, integrity, availability)
- **Recommendation**: the concrete change and where it goes
- **Effort**: S / M / L

## 4. Controls already in place

| Control | Where | Threats it mitigates |
|---|---|---|

## 5. Catalogue coverage

| Threat | Result (Finding / Mitigated / N/A) | Note |
|---|---|---|
| MAS-01 ... MAS-20 | | |

## 6. Future state

<Risks that appear when the system changes, for example when deterministic agents become LLM agents, when agents move to separate services, or when MCP servers are added.>

## 7. Out of scope and hand-offs

<Code-level issues noted for SAST/SCA (Snyk, Semgrep) or a general code review; things not reviewed.>

## 8. Remediation plan

| Priority | Finding(s) | Action | Owner | Effort |
|---|---|---|---|---|

---

### Severity rubric

| Severity | Meaning |
|---|---|
| Critical | Direct loss of money or data, or unsafe action, reachable by an external party with little effort |
| High | Serious impact, reachable under realistic conditions, or any irreversible autonomous action without a gate |
| Medium | Real impact but needs unusual conditions, or limited impact that is easy to reach |
| Low | Defence-in-depth gap, small impact |
| Info | Observation or good practice, no direct risk |

Raise one level for irreversible or autonomous actions with no human in the loop. Lower one level when only a trusted operator can reach it.
