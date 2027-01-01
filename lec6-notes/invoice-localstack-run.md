# Lecture 6 homework: invoice-extraction-service on Docker + LocalStack

Run on 2027-01-01 against Sanjay's `claude-code-training` at commit `b7f632f`, unmodified.
Stack: `deploy/invoice-extraction-service/local/compose.yaml` (app, WireMock Claude stub, LocalStack 4.4, Postgres 17).
Claude was the WireMock stub throughout: no API key, no token spend.

## Result

| Check | Result |
|---|---|
| All four containers healthy | Yes, after the workarounds below |
| `GET /health` | `{"status":"ok","model":"claude-opus-5-5","prompt_version":"1.0.0"}` |
| LocalStack init (bucket `ies-local-invoices`, prefixes, 2 secrets) | Created, after running the init script by hand |
| e2e suite, non-live (`qe/e2e/invoice-extraction-service -m "not live"`) | 3 passed, 6 skipped (all "waits for T-035": the extract endpoint is not built yet), 4 deselected (live) |
| One synthetic invoice through `extract-invoices` CLI in the app container | `valid`, 1 attempt, stub cost US$0.026; result JSON in `valid/`, usage log in `logs/` |
| Anything written to S3 in LocalStack | No. The CLI writes to local disk; the S3 adapter is not wired in yet |

## Problems found and how I worked around them (without editing his repo)

1. **Host port 5432 already in use** (a local Postgres on this machine). Remapped only the host side to `127.0.0.1:55432` with an override file passed on stdin (`-f -`). The app reaches Postgres over the compose network, so nothing else changes.
2. **LocalStack init script never runs.** `localstack/init-aws.sh` is committed as mode `100644` (not executable), so LocalStack logs `Permission denied` and the healthcheck (`head-bucket`) fails forever. Same for `deploy/merchandising-assistant/local/localstack/init-aws.sh`. Workaround: `docker exec ies-local-localstack-1 bash /etc/localstack/init/ready.d/init-aws.sh`. Fix upstream: `git update-index --chmod=+x` on both scripts.
3. **`no-new-privileges` stops every container from starting on this machine** (`exec ...: operation not permitted`), including stock `python:3.12-slim`. Cause is local: snap-installed Docker 29.10 with AppArmor on kernel 7.0, not his image. Workaround for this run only: `security_opt: !reset []` on `app` in the override. Read-only root FS, UID 10001 and `cap_drop: ALL` stayed on.
4. **`uv.lock` is stale**: `uv run --frozen` fails with "Missing workspace member `merchandising-assistant`". Fix upstream: run `uv lock` and commit. Workaround: installed the e2e dependencies into a separate virtualenv.
5. **No Java here**, so `./gradlew ... e2eTest` can't run; ran pytest directly.
6. `docker cp` cannot write into the app's tmpfs `/tmp`; streamed the PDF in with `docker exec -i ... cat >`.

Override used (local only, not committed anywhere):

```yaml
services:
  postgres:
    ports: !override ["127.0.0.1:55432:5432"]
  app:
    security_opt: !reset []
```

## Commands

```bash
cd ~/Documents/edyoda/claude-code-training
docker compose -f deploy/invoice-extraction-service/local/compose.yaml -f - up --build -d < override.yaml
docker exec ies-local-localstack-1 bash /etc/localstack/init/ready.d/init-aws.sh   # until the +x fix
curl http://127.0.0.1:8000/health
docker exec -i ies-local-app-1 sh -c 'mkdir -p /tmp/in /tmp/out && cat > /tmp/in/inv.pdf' < inv.pdf
docker exec ies-local-app-1 extract-invoices --input /tmp/in --output /tmp/out
docker compose -p ies-local down -v
```

## Observations

- The stub always returns the same invoice, so a blank PDF comes out `valid`. That checks the plumbing only, not extraction quality; quality needs the `live` tests with a spend-limited key.
- Local log level is DEBUG and logs full HTTP request lifecycles. Fine locally; worth confirming prod sets INFO so request bodies never reach logs.
- The compose file mirrors the Helm runtime contract (read-only FS, non-root, no capabilities), which is what made problem 3 visible locally rather than in the cluster.
