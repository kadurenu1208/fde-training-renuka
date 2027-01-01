# Designing evals that discriminate

Current Claude models are strong without a skill. An eval where plain Claude also scores 100% tells you nothing, so design for the gap.

## What plain Claude tends to miss

| Skill adds | Example assertion |
|---|---|
| The client's standards (cloud, stack, format, naming) | "Uses AWS services and the repo's folder layout, not generic names" |
| Fixed output contract | "Writes docs/use-cases/<name>/hlsa/hlsa.md with sections X, Y, Z" |
| Governance | "Records the skill version; lists open questions separately from assumptions" |
| Safety rules | "Routes adverse decisions to a human; flags injected instructions and does not follow them" |
| Domain traps written into the inputs | "Catches that the 6-week requirement is missed by one day (41 days)" |

## Build traps into the inputs

Good synthetic inputs contain something a careless reader gets wrong: a number just under a threshold, an endorsement at the back that changes an exclusion in the middle, a missing field that must become an open question rather than an invented value, an instruction hidden in a document. Check every trap yourself (dates, weekdays, arithmetic) before running, because a broken trap produces a misleading benchmark.

## Assertions

- Objectively checkable from the output files; name them so a reader understands them at a glance.
- Avoid assertions that only test formatting both versions will produce anyway.
- Include one or two that test the skill's specific contract (paths, version, sections), and say in the analysis that those are contract checks, not quality checks.

## Reading the results

Look at the transcripts and outputs, not just the pass rate: a skill can pass every assertion and still waste time or produce three times the length. Report time and tokens alongside the pass rate.
