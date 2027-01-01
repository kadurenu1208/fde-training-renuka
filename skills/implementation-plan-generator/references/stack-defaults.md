# Stack defaults (course standard)

Override when the client, requirement or HLSA says otherwise, and record why.

| Area | Default |
|---|---|
| Language | Python 3.12, FastAPI, Pydantic |
| Build | Gradle (Kotlin build logic) driving uv; ruff, mypy, pytest with coverage ≥ 80% |
| Repo | Monorepo: `apps/<name>/` (src, tests/unit, Dockerfile), `qe/{itest,e2e,nft,ab-testing}/<name>/`, `deploy/<name>/`, `.github/workflows/` |
| Runtime contract | Port 8000, `GET /health`, config from environment variables, JSON logs to stdout, non-root container, image tagged with the git SHA |
| Models | Opus for design and hard reasoning, Sonnet for implementation agents, Haiku for high-volume extraction; through the client's LLM gateway |
| Infrastructure | Terraform on AWS; EKS for portability |
| CI / CD | GitHub Actions / Argo CD |
| Local | Docker Compose with AWS emulation (LocalStack-style), Testcontainers, WireMock for external APIs |
| Tracking | Beads tasks mirror the plan's T-nnn IDs |
| Traceability | Module docstrings end with `Implements: T-nnn, FR-nn`; tests use `@pytest.mark.covers("FR-nn")` |
