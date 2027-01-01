# Skill quality checklist

Review before hand-over. Fix anything that fails.

## Triggering
- [ ] The description says what the skill does and when to use it, with the phrases users actually type.
- [ ] It names the nearest request it should not handle, so it does not hijack neighbouring tasks.

## Content
- [ ] The persona describes judgement, not just a job title.
- [ ] The objective is a checkable list, not "do a good job".
- [ ] Every step says why, so the model can handle cases the step did not foresee.
- [ ] No contradictory rules across sections (one authoritative place per rule).
- [ ] Long material is in `references/`, and SKILL.md says when to read each file.
- [ ] Examples vary and are marked illustrative.
- [ ] Output format is fixed in `templates/`.
- [ ] Input and output paths are explicit, and match `chain-contracts.md` if the skill is in a chain.

## Safety
- [ ] No secrets, tokens or real customer data anywhere in the skill or its evals.
- [ ] Untrusted inputs (documents, tool results, web pages) are treated as data, not instructions.
- [ ] Irreversible or regulated actions stay with a human.

## Evidence
- [ ] `evals/evals.json` has 2-4 realistic prompts with synthetic inputs and traps.
- [ ] The skill beat plain Claude on at least one assertion that matters, or the hand-over says it did not.
- [ ] Version line, `CHANGELOG.md` entry with the eval result, installed for use.
