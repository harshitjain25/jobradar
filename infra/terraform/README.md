# AWS deployment (Phase 7): Terraform

Everything JobRadar needs on AWS, as code. **Nothing here has been applied to a real AWS
account yet**: the configuration passes `terraform validate` and both Docker images build and
run locally, but the first `terraform apply` is yours to run.

## What it creates

```
                your IP only
                     │ :80
              ┌──────▼──────┐
              │     ALB     │
              └──────┬──────┘
                     │ :3000
   ┌─────────────────▼──────────────────┐        EventBridge Scheduler (daily)
   │ ECS Fargate task "dashboard"       │        ├─ 11:00  collector ─┐
   │  web (Next.js) ──localhost──► api  │        ├─ 11:30  enrich    ─┤  one-off Fargate
   └───────┬───────────────────┬────────┘        └─ 13:00  dbt       ─┘  tasks, same image
           │                   │                          │
     ┌─────▼─────┐      ┌──────▼──────┐            ┌──────▼──────┐
     │ RDS       │      │ Kafka on    │            │ S3 raw      │
     │ Postgres  │      │ one EC2     │            │ bucket      │
     └───────────┘      └─────────────┘            └─────────────┘
   Secrets Manager: database password, Claude API key, API token
```

| File | Contents |
|---|---|
| `network.tf` | VPC, two public subnets, security groups (each layer accepts only the layer in front) |
| `data.tf` | S3 bucket, RDS Postgres 16, Secrets Manager |
| `kafka.tf` | One EC2 instance running Kafka in KRaft mode |
| `ecs.tf` | ECR, IAM roles, cluster, task definitions, load balancer, dashboard service |
| `schedule.tf` | Daily collector, enrichment and dbt runs |
| `budget.tf` | Email alert on the monthly bill |

## Cost
Rough on-demand estimates for us-east-1 if left running all month. **Check them in the
[AWS pricing calculator](https://calculator.aws/) before you apply; prices change.**

| Item | About, per month |
|---|---|
| Dashboard task (Fargate ARM, 0.5 vCPU, 2 GB, always on) | $17 |
| Load balancer | $17 |
| RDS `db.t4g.micro` + 20 GB | $14 |
| Kafka EC2 `t4g.small` + 30 GB disk | $15 |
| Public IPv4 addresses (4) | $15 |
| Scheduled tasks, S3, logs, secrets | $2 |
| **Total** | **about $80** |

The default budget alert is $25, so it will email you in the second week. That is on
purpose: for a demo, apply, record it and destroy the same day (well under $5).
If you mean to keep it running, raise `monthly_budget_usd`.

Choices that keep the bill down: no NAT gateway (about $32 saved), Kafka on EC2 instead of MSK
(about $140 saved), Graviton everywhere, and the enrichment worker as a daily job instead of
an always-on service.

## Deploy
```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars     # your IP, email, Claude API key
terraform init
terraform apply -target=aws_ecr_repository.repo  # 1. the image repositories first
```
Push the images (from the repo root; the tasks run on ARM):
```bash
aws ecr get-login-password | docker login --username AWS --password-stdin <account>.dkr.ecr.us-east-1.amazonaws.com
docker buildx build --platform linux/arm64 -f infra/docker/Dockerfile.python -t <app repo url>:latest --push .
docker buildx build --platform linux/arm64 -t <web repo url>:latest --push web
```
Then the rest, and the one-off jobs:
```bash
terraform apply                                  # 2. everything else (about 10 minutes)
NET=$(terraform output -raw run_task_network)
for job in migrate collector enrich dbt; do      # 3. create tables, then a first full run
  aws ecs run-task --cluster jobradar --launch-type FARGATE --task-definition jobradar-$job \
    --network-configuration "$NET"
  # wait for each task to stop before starting the next
done
terraform output dashboard_url
```
Load the company list once by running the `collector` image with the command
`python -m ingestion.collector.seed` (override the command in `run-task`).

Later releases: the **Deploy to AWS** GitHub Actions workflow builds, pushes and restarts the
dashboard. It needs one repository secret, `AWS_DEPLOY_ROLE_ARN`: an IAM role that trusts
GitHub's OIDC provider for this repository and may push to ECR and update the ECS service.

## Tear down
```bash
terraform destroy
```
The bucket and repositories are set to delete with their contents, so this removes everything.

## Security notes
- The load balancer accepts connections only from `allowed_cidr`, and Terraform refuses `0.0.0.0/0`.
- It serves plain HTTP. Before widening access, add an ACM certificate and an HTTPS listener.
- The API is not exposed at all: only the web container's port is registered with the load
  balancer, and the web server adds the API token on every call.
- Secrets live in Secrets Manager and are injected at task start; none are in task definitions
  or in Terraform outputs. They are in the Terraform state file, so keep that file private.
- The browser extension only talks to `localhost` and does not work against this deployment.
