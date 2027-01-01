# Governance: prompt registry, tests, approval, rollout

## Prompt registry

`registry.yaml` lists the approved version of each of the four skills. It is the single source of truth: a skill version that is not in the registry must not be used for real determinations. Each SKILL.md states its own version; the supervisor compares them at run time and writes both into the audit record.

## Versioning

Semantic versioning per skill, released with Git tags (`prior-auth-reviewer/v1.0.0`, `pa-criteria-recommender/v1.1.0`, ...):

- **Major**: output schema or recommendation values change.
- **Minor**: behaviour changes, such as a new decision rule.
- **Patch**: wording only.

## Change process

1. Branch and pull request. The PR description says what changes and which eval scenarios it affects.
2. Regression evals: `evals/evals.json` runs against the new version and the registered version. Nothing that passed may fail. Every bug becomes a new eval case.
3. Approval: CODEOWNERS for `skills/prior-auth-*` requires the skill owner and the UM clinical lead; changes to `pa-criteria-recommender` or `decision-rules.md` also need compliance.
4. Merge, tag, and bump `registry.yaml` in the same PR.
5. Roll out in shadow mode first: the new version reviews live requests silently, and its recommendations are compared with the current version and with the clinicians' final decisions. Then canary to a small share of requests.
6. Monitor: recommendation mix, agreement with clinician decisions, pend rate, turnaround time, cost per request, all by version. Roll back by restoring the previous tag and registry entry.

## Audit

Keep for every request: the audit record JSON, the specialist outputs, and the clinician's final decision, append-only, for the retention period the payer's regulators require.
