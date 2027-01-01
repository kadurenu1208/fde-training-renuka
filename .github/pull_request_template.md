## Skill change

- Skill(s) and new version(s):
- Type: major (schema/output) / minor (behaviour) / patch (wording)
- What changes and why:

## Checklist

- [ ] Version bumped in SKILL.md and CHANGELOG.md (and `registry.yaml` for prior-auth skills)
- [ ] Regression evals run against the previous tag: nothing that passed now fails (paste the benchmark summary)
- [ ] New eval case added for the bug or behaviour this fixes
- [ ] Only synthetic or de-identified data in `evals/`
- [ ] Domain owner approved (claims SME / UM clinical lead); compliance approved if decision rules changed
- [ ] Rollout plan: shadow or canary, and how to roll back (previous tag)
