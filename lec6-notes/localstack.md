# LocalStack: short notes (lecture 6)

## What it is

A single container (`localstack/localstack`, port 4566) that emulates AWS service APIs locally: S3, SQS, SNS, DynamoDB, Lambda, Secrets Manager, KMS, IAM, STS, CloudWatch Logs, Step Functions and more. Code and tools talk to it exactly as to AWS, only the endpoint changes.

- CLI: `awslocal ...` (wrapper around `aws --endpoint-url http://localhost:4566`).
- SDKs: set `AWS_ENDPOINT_URL=http://localhost:4566` (boto3 and the AWS CLI honour it), dummy credentials (`test`/`test`), a region.
- Startup hooks: scripts in `/etc/localstack/init/ready.d/` run when services are ready, to create buckets, queues and secrets. They must be executable (see the invoice run notes: a `100644` script silently never runs).
- `SERVICES=s3,secretsmanager,kms` limits what starts, which speeds up boot.

## Where it fits

| Layer | Local | Cloud |
|---|---|---|
| App code | same image | same image |
| AWS calls | LocalStack endpoint | real endpoint (env var only) |
| Infra | Terraform env `aws-local` with the AWS provider pointed at LocalStack (or `tflocal`) | `dev` / `test` / `prod` envs, same modules |
| Tests | Testcontainers starts LocalStack per test run (integration tests) | e2e against the deployed env |

The course layout: `infra/modules/<component>/<cloud>` holds the reusable module, `infra/environments/aws-local` wires it to LocalStack. The point is that the module is exercised locally before any real account is touched.

## Limits vs real AWS

- IAM policies are not enforced by default (community edition): a missing permission passes locally and fails in AWS. Test least-privilege in a real dev account.
- Some services and features are Pro-only or partial (e.g. parts of EKS, RDS engines, Bedrock, advanced Lambda features). Check the coverage page before relying on one.
- No real latency, throttling, quotas, eventual consistency or regional failure: resilience behaviour must still be tested in the cloud.
- State is lost on restart unless persistence is enabled.
- Bedrock/LLM calls are not emulated usefully; stub the model separately (the invoice stack uses WireMock for the Claude API).

## When to use it

Fast feedback for code and Terraform that touch AWS, CI integration tests without cloud credentials, and demos without cost. Not a substitute for a real-account dev environment for IAM, networking and performance.
