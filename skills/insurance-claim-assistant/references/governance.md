# Versioning and governance

Claims is a regulated domain: a change to this skill can change coverage decisions, so it is released like software.

## Repository layout

```text
skills/insurance-claim-assistant/
  SKILL.md                 persona, objective, steps (the system prompt)
  CHANGELOG.md             one entry per version
  references/              schema, rules, strategies (reviewed like code)
  templates/               input and output formats
  examples/                few-shot examples
  evals/
    evals.json             regression scenarios with assertions
    files/                 synthetic policies and claims (never real customer data)
```

## Semantic versioning

| Change | Bump | Example |
|---|---|---|
| Output schema or decision values change | Major | add a decision value, rename a field |
| Behaviour changes | Minor | new escalation trigger; new rule for duplicate claims |
| Wording only | Patch | clearer step text, typo |

Release with a Git tag, `insurance-claim-assistant/vX.Y.Z`, not a copy of the folder. Every answer records `skill_version`, so any decision can be traced to the exact prompt that produced it.

## Change process

1. **Draft** on a branch, with a pull request that explains the change and its expected effect.
2. **Test**: run `evals/evals.json` with the new version and the last released version. No assertion that passed before may fail (regression gate). Add a new scenario for every bug fixed.
3. **Review and approve**: the skill owner and a claims subject-matter expert approve the PR (CODEOWNERS). Major versions also need compliance sign-off.
4. **Deploy gradually**: canary, starting with a small group of adjusters or a share of claims, or a shadow run where the new version answers silently and its decisions are compared with the live version before switching.
5. **Monitor**: decision mix, escalation rate, adjuster override rate, cost and latency per claim, all broken down by `skill_version`.
6. **Roll back** by redeploying the previous tag.

## Audit

For every answer keep: claim reference, skill version, model ID, input document hashes, the JSON answer, and the adjuster's final decision. Store it append-only for the regulatory retention period.
