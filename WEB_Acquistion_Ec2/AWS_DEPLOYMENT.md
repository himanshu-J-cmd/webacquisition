# AWS Deployment Guide — Scraping Platform

## Contents

1. [Prerequisites](#1-prerequisites)
2. [Architecture Overview](#2-architecture-overview)
3. [Pre-Deployment Checklist](#3-pre-deployment-checklist)
4. [Step-by-Step Deployment](#4-step-by-step-deployment)
   - 4.1 Bootstrap AWS Account
   - 4.2 Build & Push Docker Images
   - 4.3 Configure Secrets Manager
   - 4.4 Deploy Infrastructure
   - 4.5 Seed Initial API Key
   - 4.6 Verify Health
5. [Environment Configuration Reference](#5-environment-configuration-reference)
6. [Network Topology](#6-network-topology)
7. [IAM Permissions Matrix](#7-iam-permissions-matrix)
8. [Scaling & Capacity Planning](#8-scaling--capacity-planning)
9. [Monitoring & Alerts](#9-monitoring--alerts)
10. [Updating the Stack](#10-updating-the-stack)
11. [Teardown](#11-teardown)
12. [Troubleshooting](#12-troubleshooting)

---

## 1. Prerequisites

### Local toolchain

| Tool | Minimum version | Install |
|---|---|---|
| AWS CLI | 2.15+ | `brew install awscli` / [official installer](https://docs.aws.amazon.com/cli/latest/userguide/install-cliv2.html) |
| AWS CDK | 2.173+ | `npm install -g aws-cdk` |
| Node.js | 20 LTS | `brew install node` |
| Docker | 24+ | [Docker Desktop](https://www.docker.com/products/docker-desktop/) |
| Python | 3.12+ | `brew install python@3.12` |

### AWS account requirements

- An AWS account with admin-level IAM credentials (or least-privilege equivalent — see §7)
- AWS CDK bootstrapped in the target region (done once per account/region)
- ECR private registry access enabled

### Credentials setup

```bash
# Configure named profile (recommended over default)
aws configure --profile scraper-prod

# Verify access
aws sts get-caller-identity --profile scraper-prod
```

Set the profile for all CDK operations:

```bash
export AWS_PROFILE=scraper-prod
export AWS_REGION=us-east-1   # or your target region
```

---

## 2. Architecture Overview

```
Internet
    │
    ▼
┌──────────────────────────────────────────────┐
│  Application Load Balancer (public)          │
│  Port 80 → platform-api:8000                 │
└──────────────────┬───────────────────────────┘
                   │ private subnet only from here
                   ▼
┌──────────────────────────────────────────────────────────────────┐
│  VPC  (2 AZs, private + public subnets, 1 NAT Gateway)          │
│                                                                  │
│  ┌─────────────┐    ┌──────────────┐    ┌────────────────────┐  │
│  │ platform-api│───▶│ orchestrator │───▶│ firecrawl (OSS)    │  │
│  │  ECS/Fargate│    │  ECS/Fargate │    │  ECS/Fargate       │  │
│  └─────────────┘    └──────┬───────┘    └────────────────────┘  │
│                            │                        │            │
│                     ┌──────▼───────┐               │            │
│                     │browser-service│              │            │
│                     │  ECS/Fargate │               │            │
│                     └──────┬───────┘               │            │
│                            │                        │            │
│                     ┌──────▼────────────────────────▼─────────┐ │
│                     │          egress-proxy (mitmproxy)        │ │
│                     │              ECS/Fargate                 │ │
│                     └──────────────────┬────────────────────── ┘ │
│                                        │                         │
│  ┌──────────┐  ┌──────────┐  ┌─────── ▼──────────────────────┐  │
│  │ Redis    │  │  S3 L1   │  │           Internet             │  │
│  │ElastiCache│  │  S3 L2   │  │  (target sites via NAT GW)    │  │
│  └──────────┘  └──────────┘  └────────────────────────────────┘  │
│                                                                  │
│  DynamoDB (locks + jobs)   Secrets Manager   CloudWatch         │
└──────────────────────────────────────────────────────────────────┘
```

**Security group rules (summary)**

| From | To | Port | Reason |
|---|---|---|---|
| ALB | platform-api | 8000 | Public traffic |
| platform-api | orchestrator | 8001 | Internal API |
| orchestrator | firecrawl | 3002 | Scrape/crawl calls |
| orchestrator | browser-service | 8002 | Action sequences |
| browser-service | egress-proxy | 8080 | All browser egress |
| firecrawl | egress-proxy | 8080 | All Firecrawl egress |
| egress-proxy | Internet | 443/80 | Target sites (via NAT) |

No service is reachable from the internet except through the ALB → platform-api path.

---

## 3. Pre-Deployment Checklist

Complete every item before running `cdk deploy`.

- [ ] AWS CLI configured with correct profile and region
- [ ] Docker daemon running and logged in to ECR (`aws ecr get-login-password | docker login ...`)
- [ ] CDK bootstrapped in target account/region (see §4.1)
- [ ] `.env` file for production created from `.env.example`
- [ ] `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` available (at least one LLM provider)
- [ ] Decided on `retainData` flag (`true` for prod, `false` for dev/staging)
- [ ] ElastiCache Redis endpoint confirmed (or ECS-hosted Redis noted)
- [ ] Domain name / SSL certificate ARN (optional, for HTTPS ALB)
- [ ] CDK context values set: `env` (`dev` or `prod`), account, region

---

## 4. Step-by-Step Deployment

### 4.1 Bootstrap AWS Account

This is a **one-time operation** per account + region.

```bash
cd infra
npm install
npx cdk bootstrap aws://ACCOUNT_ID/us-east-1
```

Expected output:
```
✅  Environment aws://123456789012/us-east-1 bootstrapped.
```

### 4.2 Build & Push Docker Images

Each service is built from the repo root (so `shared/` is available as a sibling directory during build).

```bash
# Authenticate Docker to ECR
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
aws ecr get-login-password --region $AWS_REGION | \
  docker login --username AWS --password-stdin $ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com

# Create ECR repositories (one-time)
for svc in platform-api orchestrator browser-service egress-proxy; do
  aws ecr create-repository --repository-name scraper/$svc --region $AWS_REGION 2>/dev/null || true
done

# Build and push each service
REGISTRY=$ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com

for svc in platform_api orchestrator browser_service egress_proxy; do
  SERVICE_NAME=$(echo $svc | tr '_' '-')
  docker build -f ${svc}/Dockerfile -t scraper/${SERVICE_NAME}:latest .
  docker tag scraper/${SERVICE_NAME}:latest $REGISTRY/scraper/${SERVICE_NAME}:latest
  docker push $REGISTRY/scraper/${SERVICE_NAME}:latest
done
```

> **Note:** CDK `ContainerImage.fromAsset()` in the stacks handles this automatically during `cdk deploy`. The manual steps above are only needed if you want to pre-push images or use a CI/CD pipeline.

### 4.3 Configure Secrets Manager

The CDK deployment creates a Secrets Manager secret at `scraper/platform`. After deployment, populate it:

```bash
# After initial deploy — update the secret with real values
aws secretsmanager put-secret-value \
  --secret-id scraper/platform \
  --secret-string '{
    "ANTHROPIC_API_KEY": "sk-ant-...",
    "OPENAI_API_KEY": "sk-...",
    "ADMIN_API_KEY": "your-strong-admin-key-here"
  }'
```

Services read from Secrets Manager at startup via the `USE_SECRETS_MANAGER=true` environment variable.

### 4.4 Deploy Infrastructure

```bash
cd infra

# Synthesize to review what will be created (dry run)
npx cdk synth --context env=prod

# Deploy all stacks (order is enforced by addDependency() in app.ts)
npx cdk deploy --all --context env=prod --require-approval never
```

CDK deploys in this order (enforced by stack dependencies):

1. `ScrapingPlatform-prod-Networking` — VPC, subnets, NAT gateway
2. `ScrapingPlatform-prod-Data` — S3 buckets, DynamoDB tables, Secrets Manager
3. `ScrapingPlatform-prod-Cluster` — ECS cluster
4. `ScrapingPlatform-prod-EgressProxy` — mitmproxy Fargate service
5. `ScrapingPlatform-prod-BrowserService` — Playwright Fargate service
6. `ScrapingPlatform-prod-Orchestrator` — Core logic Fargate service
7. `ScrapingPlatform-prod-PlatformApi` — Public API + ALB

Full deployment takes approximately **10–15 minutes**.

**Outputs to record** (printed at end of deploy):

```
ScrapingPlatform-prod-PlatformApi.PlatformApiUrl = http://ScrapingPlatform-prod-xxxx.us-east-1.elb.amazonaws.com
ScrapingPlatform-prod-Data.L1BucketName = 123456789012-scraper-l1-cache
ScrapingPlatform-prod-Data.L2BucketName = 123456789012-scraper-l2-cache
ScrapingPlatform-prod-Data.LocksTableName = scraper-domain-locks
ScrapingPlatform-prod-Data.JobsTableName = scraper-jobs
```

### 4.5 Seed Initial API Key

After deployment, the Platform API needs at least one API key in Redis before it can serve requests.

```bash
# Connect to the running platform-api container via ECS Exec
CLUSTER=ScrapingPlatform-prod
TASK_ARN=$(aws ecs list-tasks --cluster $CLUSTER --service-name platform-api \
  --query 'taskArns[0]' --output text)

# If using ElastiCache Redis — run this from within a task or bastion
aws ecs execute-command \
  --cluster $CLUSTER \
  --task $TASK_ARN \
  --container platform-api \
  --interactive \
  --command "python -c \"
import asyncio, redis.asyncio as r
async def seed():
    client = r.from_url('redis://your-elasticache-endpoint:6379/0')
    await client.hset('apikey:YOUR_ADMIN_KEY', mapping={'quota': 1000000, 'used': 0})
    print('Key seeded')
asyncio.run(seed())
\""
```

Alternatively, add the key directly in Redis using the ElastiCache console or a bastion host:

```bash
redis-cli -h YOUR_ELASTICACHE_ENDPOINT HSET "apikey:YOUR_ADMIN_KEY" quota 1000000 used 0
```

### 4.6 Verify Health

```bash
ALB_URL=http://ScrapingPlatform-prod-xxxx.us-east-1.elb.amazonaws.com

# Platform API health
curl $ALB_URL/health
# Expected: {"status":"ok","service":"platform-api"}

# Full scrape test
curl -X POST $ALB_URL/scrape \
  -H "X-API-Key: YOUR_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com", "formats": ["markdown"]}'
```

---

## 5. Environment Configuration Reference

All environment variables are injected into ECS task definitions by CDK. Override by editing the relevant stack file in `infra/lib/stacks/` and redeploying.

### Platform API

| Variable | Default | Description |
|---|---|---|
| `REDIS_URL` | (ElastiCache endpoint) | Redis connection string |
| `ORCHESTRATOR_URL` | (service discovery DNS) | Internal orchestrator URL |
| `DEFAULT_QUOTA` | `10000` | Requests per API key |
| `ADMIN_API_KEYS` | (from Secrets Manager) | JSON array of admin keys |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |

### Orchestrator

| Variable | Default | Description |
|---|---|---|
| `FIRECRAWL_URL` | (service discovery DNS) | Internal Firecrawl URL |
| `BROWSER_SERVICE_URL` | (service discovery DNS) | Internal Browser Service URL |
| `CACHE_BACKEND` | `s3` | `s3` (prod) or `local_fs` (dev) |
| `S3_L1_BUCKET` | (CDK output) | L1 scrape cache bucket |
| `S3_L2_BUCKET` | (CDK output) | L2 LLM response cache bucket |
| `USE_DYNAMODB` | `true` | Use DynamoDB for locks/jobs |
| `DOMAIN_LOCK_TTL_SECONDS` | `3600` | Lock auto-expiry |
| `ANTHROPIC_API_KEY` | (Secrets Manager) | Anthropic API key |
| `OPENAI_API_KEY` | (Secrets Manager) | OpenAI API key |

### Browser Service

| Variable | Default | Description |
|---|---|---|
| `EGRESS_PROXY_URL` | (service discovery DNS) | mitmproxy endpoint |
| `MAX_SESSIONS` | `3` | Max concurrent browser contexts |
| `SESSION_MAX_DURATION_SECONDS` | `600` | 10-minute hard limit |
| `SESSION_INACTIVITY_TIMEOUT_SECONDS` | `300` | 5-minute idle timeout |

### Egress Proxy

| Variable | Default | Description |
|---|---|---|
| `REDIS_URL` | (ElastiCache endpoint) | Token bucket storage |
| `DOMAIN_RATE_LIMITS` | `{}` | JSON per-domain limits |

**Example `DOMAIN_RATE_LIMITS`:**
```json
{
  "cars.example.com": {"requests_per_second": 0.5, "burst": 2},
  "dealer.example.com": {"requests_per_second": 1.0, "burst": 5}
}
```

---

## 6. Network Topology

### VPC CIDR allocations

| Subnet | CIDR | Purpose |
|---|---|---|
| public-us-east-1a | 10.0.0.0/24 | ALB, NAT gateway |
| public-us-east-1b | 10.0.1.0/24 | ALB (second AZ) |
| private-us-east-1a | 10.0.2.0/24 | All ECS services |
| private-us-east-1b | 10.0.3.0/24 | All ECS services |

### Service Discovery

All services communicate via AWS Cloud Map service discovery DNS names:

```
platform-api.scraper.local     → Platform API
orchestrator.scraper.local     → Orchestrator
browser-service.scraper.local  → Browser Service
egress-proxy.scraper.local     → Egress Proxy
firecrawl.scraper.local        → Firecrawl
```

### Egress path

All internet-bound traffic from ECS services flows:

```
ECS Task → NAT Gateway → Internet Gateway → Target Site
         (private subnet)   (public subnet)
```

Browser Service and Firecrawl route through the Egress Proxy, which is itself in the private subnet and uses the NAT Gateway.

---

## 7. IAM Permissions Matrix

Each ECS task role follows the principle of least privilege.

| Service | S3 L1 | S3 L2 | DynamoDB Locks | DynamoDB Jobs | Secrets Manager | ECR Pull | CloudWatch Logs |
|---|---|---|---|---|---|---|---|
| platform-api | — | — | — | — | Read | ✓ | ✓ |
| orchestrator | R/W | R/W | R/W | R/W | Read | ✓ | ✓ |
| browser-service | — | — | — | — | — | ✓ | ✓ |
| egress-proxy | — | — | — | — | — | ✓ | ✓ |
| firecrawl | — | — | — | — | — | ✓ | ✓ |

All task execution roles additionally need `AmazonECSTaskExecutionRolePolicy` (ECR pull + CloudWatch Logs).

---

## 8. Scaling & Capacity Planning

### Baseline Fargate sizing

| Service | CPU | Memory | Typical scaling trigger |
|---|---|---|---|
| platform-api | 0.25 vCPU | 512 MB | Request count |
| orchestrator | 0.5 vCPU | 1 GB | CPU / active jobs |
| browser-service | 1 vCPU | 2 GB | Session count |
| egress-proxy | 0.25 vCPU | 512 MB | Request throughput |
| firecrawl | 0.5 vCPU | 1 GB | CPU |

### Auto-scaling

Add auto-scaling to any service in its CDK stack. Example for orchestrator:

```typescript
const scaling = this.serviceConstruct.service.autoScaleTaskCount({
  minCapacity: 1,
  maxCapacity: 5,
});

scaling.scaleOnCpuUtilization('CpuScaling', {
  targetUtilizationPercent: 70,
  scaleInCooldown: cdk.Duration.seconds(60),
  scaleOutCooldown: cdk.Duration.seconds(30),
});
```

### Browser Service sizing note

Each Playwright browser context uses ~200 MB. With `MAX_SESSIONS=3`, allocate at minimum 1 vCPU / 1.5 GB. For production crawls, recommend `MAX_SESSIONS=5` with 2 vCPU / 4 GB.

### S3 cache TTLs

| Bucket | Default TTL | Recommended prod TTL |
|---|---|---|
| L1 (scrape cache) | 7 days | 1–3 days (automotive data freshness) |
| L2 (LLM cache) | 30 days | 30 days |

Edit lifecycle rules in `infra/lib/stacks/data_stack.ts`.

### ElastiCache Redis sizing

- Use `cache.t4g.small` for dev/staging (1 GB RAM)
- Use `cache.r7g.large` for production with heavy crawl volume (13 GB RAM)
- Enable Multi-AZ replication for production

---

## 9. Monitoring & Alerts

### CloudWatch Log Groups

All services write structured JSON logs to CloudWatch:

| Service | Log Group |
|---|---|
| platform-api | `/scraper/platform-api` |
| orchestrator | `/scraper/orchestrator` |
| browser-service | `/scraper/browser-service` |
| egress-proxy | `/scraper/egress-proxy` |
| firecrawl | `/scraper/firecrawl` |

### Key metrics to watch

| Metric | Service | Alert threshold |
|---|---|---|
| CPU utilization | All | > 80% for 3 periods |
| Memory utilization | All | > 80% for 3 periods |
| 5xx error rate | platform-api ALB | > 5% of requests |
| 429 detections | egress-proxy logs | Any occurrence |
| Domain lock conflicts (409) | orchestrator | > 10/hour |
| Cache hit rate | orchestrator | < 30% (L1) |

CDK auto-creates CPU and memory alarms for `platform-api` and `orchestrator` via the `ServiceAlarms` construct in `infra/lib/constructs/cloudwatch_alarms.ts`.

### Useful CloudWatch Insights queries

**Count 429 detections by domain (last 24h):**
```
fields @timestamp, msg, domain
| filter msg like "429 detected"
| stats count() by domain
| sort count desc
```

**Scrape error rate by status code:**
```
fields @timestamp, level, code
| filter level = "ERROR"
| stats count() as errors by code
| sort errors desc
```

**Average scrape latency (last 1h):**
```
fields @timestamp, duration_ms
| filter msg like "scrape complete"
| stats avg(duration_ms) by bin(5m)
```

---

## 10. Updating the Stack

### Updating application code

```bash
# 1. Build and push updated images (CI/CD should do this automatically)
docker build -f orchestrator/Dockerfile -t scraper/orchestrator:latest .
docker tag scraper/orchestrator:latest $REGISTRY/scraper/orchestrator:latest
docker push $REGISTRY/scraper/orchestrator:latest

# 2. Force ECS to pull the new image
aws ecs update-service \
  --cluster ScrapingPlatform-prod \
  --service orchestrator \
  --force-new-deployment
```

### Updating CDK infrastructure

```bash
cd infra
npx cdk diff --context env=prod      # review changes first
npx cdk deploy --all --context env=prod
```

### Updating Firecrawl version

Firecrawl is consumed as an unmodified upstream image. To upgrade:

1. Check the [Firecrawl releases](https://github.com/mendableai/firecrawl/releases) for breaking changes
2. Update the image tag in `infra/bin/app.ts`:
   ```typescript
   // Change from:
   image: ecs.ContainerImage.fromRegistry('ghcr.io/mendableai/firecrawl:latest')
   // To a pinned digest:
   image: ecs.ContainerImage.fromRegistry('ghcr.io/mendableai/firecrawl:v1.x.x@sha256:...')
   ```
3. Test in dev/staging first
4. Deploy: `npx cdk deploy ScrapingPlatform-prod-Cluster --context env=prod`

**Policy:** Never apply patches to Firecrawl source. If a Firecrawl bug blocks work, options are:
- Work around it in platform code (Orchestrator)
- Contribute a fix upstream
- Create a separately-licensed fork repository with AGPL §13 source offered

### Pinning Firecrawl to a specific digest (recommended)

```bash
# Get the current digest
docker pull ghcr.io/mendableai/firecrawl:latest
docker inspect ghcr.io/mendableai/firecrawl:latest --format='{{index .RepoDigests 0}}'
# → ghcr.io/mendableai/firecrawl@sha256:abc123...
```

Add this digest to CDK and document the upgrade date in a `CHANGELOG.md`.

---

## 11. Teardown

```bash
cd infra

# Destroy all stacks (non-retained resources only)
npx cdk destroy --all --context env=prod --force
```

**What is retained** (when `retainData: true` in prod):
- S3 L1 and L2 cache buckets
- DynamoDB `scraper-domain-locks` and `scraper-jobs` tables
- Secrets Manager secret `scraper/platform`

To permanently delete retained resources after teardown:

```bash
# Delete retained S3 buckets (empties and deletes)
aws s3 rb s3://$(aws sts get-caller-identity --query Account --output text)-scraper-l1-cache --force
aws s3 rb s3://$(aws sts get-caller-identity --query Account --output text)-scraper-l2-cache --force

# Delete retained DynamoDB tables
aws dynamodb delete-table --table-name scraper-domain-locks
aws dynamodb delete-table --table-name scraper-jobs

# Delete secret
aws secretsmanager delete-secret --secret-id scraper/platform --force-delete-without-recovery
```

---

## 12. Troubleshooting

### Service fails health check and keeps restarting

```bash
# Get the stopped task's logs
aws ecs describe-tasks \
  --cluster ScrapingPlatform-prod \
  --tasks $(aws ecs list-tasks --cluster ScrapingPlatform-prod \
    --service-name orchestrator --desired-status STOPPED \
    --query 'taskArns[0]' --output text)

# Or stream live logs
aws logs tail /scraper/orchestrator --follow
```

### 503 on all /scrape requests

1. Check Firecrawl service is running:
   ```bash
   aws ecs describe-services \
     --cluster ScrapingPlatform-prod \
     --services firecrawl \
     --query 'services[0].{running:runningCount,desired:desiredCount,status:status}'
   ```
2. Check orchestrator can reach Firecrawl — the security group on `firecrawl` allows ingress only from the `orchestrator` SG. Verify both SG IDs in the console.

### 429 hard stop — platform not recovering

The egress proxy sets a 5-minute block on the domain in Redis. After the TTL expires, traffic automatically resumes. To manually clear:

```bash
redis-cli -h ELASTICACHE_ENDPOINT DEL "domain_blocked:target-domain.com"
```

### Domain lock stuck (409 on all new jobs)

```bash
# Via admin endpoint (requires admin API key)
curl -X POST http://ALB_URL/admin/locks/target-domain.com/release \
  -H "X-API-Key: YOUR_ADMIN_KEY"
```

Or directly in Redis:
```bash
redis-cli -h ELASTICACHE_ENDPOINT DEL "domainlock:target-domain.com"
```

### ECS Exec not working (for debugging)

Ensure `enableExecuteCommand: true` is set in the ECS service (it is in all CDK stacks here) and the task role has `ssmmessages:*` permissions. If missing, add to the IAM role and force a new deployment.

### Checking cache hit rates

```bash
# List recent L1 cache entries
aws s3 ls s3://ACCOUNT_ID-scraper-l1-cache/ --recursive | head -20

# Count L2 (LLM) cache by provider
aws s3 ls s3://ACCOUNT_ID-scraper-l2-cache/ --recursive | \
  awk '{print $4}' | cut -d'/' -f1 | sort | uniq -c
```
