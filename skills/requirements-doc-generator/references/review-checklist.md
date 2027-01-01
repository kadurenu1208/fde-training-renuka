# Pre-save checklist

- [ ] Every source statement appears in the traceability table and maps to at least one requirement, or is explicitly out of scope.
- [ ] Contradictions in the source (for example "real time" vs "nightly batch") are open questions, not silently resolved.
- [ ] No [ASSUMED] content in strict mode. In fill-gaps mode every [ASSUMED] item is also listed in Assumptions.
- [ ] Vague words (fast, accurate, secure, scalable, 100%) are replaced by a number plus a measurement method, or turned into an open question. "100% accuracy" for an AI component is never accepted as an NFR: propose a threshold and a human-review path instead.
- [ ] Each personal, health or payment data type has a sensitivity class, and the regulation it triggers is named.
- [ ] For AI use cases: what the model decides, what a human decides, what is never automated.
- [ ] Each integration states read or write; write operations to systems of record name their approval step.
- [ ] IDs unique and sequential (FR-01..., BR-01..., NFR-01...).
- [ ] Header records the source, the mode and the skill version.
