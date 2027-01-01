# Use-case document chain: contracts

Each use case lives in `docs/use-cases/<use-case-name>/` (kebab-case). Each skill reads the documents before it and writes exactly its own files, so any skill can be rerun on its own.

| Order | Skill | Reads | Writes | Model |
|---|---|---|---|---|
| 1 | requirements-doc-generator | plain-text brief, source document or Jira/Confluence (Atlassian MCP) | `requirement.md` | Opus |
| 2 | hlsa-generator | `requirement.md` | `hlsa/hlsa.md`, `hlsa/hlsa.drawio`, Mermaid inside `hlsa.md` | Opus |
| 3 | security-architecture-generator | `requirement.md`, `hlsa/` | `security/threat-model.md` | Opus |
| 4 | api-spec-generator | `requirement.md`, `hlsa/`, `security/` (optional) | `api-spec/openapi.yaml`, `api-spec/README.md` | Opus |
| 5 | implementation-plan-generator | all of the above | `implementation-plan.md` | Opus |
| 6 | developer / tester / DevOps skills | the plan | `apps/<name>/`, `qe/`, `.github/`, `deploy/` | Sonnet |

## Shared conventions

- **IDs carry through the chain**: requirements use `FR-nn` (functional), `NFR-nn` (non-functional), `BR-nn` (business rules); later documents reference those IDs rather than restating the requirement, so traceability survives edits.
- **Open questions** are listed in each document's own section and never silently turned into assumptions. If a skill must assume something to continue, it writes it under "Assumptions" with the reason.
- Every generated document starts with a header block: title, use case, source documents with their versions or dates, the generating skill and its version, date.
- A skill that finds its upstream document missing stops and says which skill to run first, instead of inventing the upstream content.
