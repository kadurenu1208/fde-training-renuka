# Default AWS building blocks

Defaults, not rules: follow the requirement or the client's standards when they differ, and say why in an ADR.

| Need | Default | Notes |
|---|---|---|
| Containerised services | EKS (Kubernetes) | The course stack prefers Kubernetes for portability across clouds; ECS Fargate is simpler if portability does not matter |
| API entry | API Gateway or ALB + WAF | OAuth2/OIDC via Cognito or the client's IdP |
| LLM access | Claude via the client's LLM gateway (Claude API, Amazon Bedrock or Claude Platform on AWS) | Gateway handles PII/secret scanning, rate limits, logging |
| Relational data | Aurora PostgreSQL | Encrypt with KMS |
| Documents / files | S3 (SSE-KMS, versioning, lifecycle rules) | |
| Vector search | OpenSearch Serverless or Aurora pgvector | |
| Queues / async | SQS; EventBridge for events | Use a human-review queue for HITL |
| Workflow orchestration | Step Functions, or the agent framework in a container | |
| Secrets | Secrets Manager (per-user OAuth tokens in a vault) | Never in prompts, code or logs |
| Keys | KMS | |
| Observability | CloudWatch + OpenTelemetry traces; Grafana dashboards | Include token cost and quality metrics |
| CI/CD | GitHub Actions (CI), Argo CD (CD) | |
| IaC | Terraform modules | |
| Regulated data (PHI) | Services covered by the AWS BAA; BAA with the LLM provider | Check eligibility per service |
