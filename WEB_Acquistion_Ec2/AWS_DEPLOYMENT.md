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

## 2. Architecture Overview (v.2)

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
│  │ platform-api│───▶│ orchestrator │───▶│ crawl4ai (OSS)     │  │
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
│  ┌──────────────┐  ┌──────┐  ┌────────▼──────────────────────┐  │
│  │ ElastiCache  │  │ S3 L1│  │        Internet                │  │
│  │ Redis        │  │ S3 L2│  │ (target sites via NAT GW)     │  │
│  └──────────────┘  └──────┘  └────────────────────────────────┘  │
│                                                                  │
│  DynamoDB (locks + jobs)   Secrets Manager   CloudWatch         │
└──────────────────────────────────────────────────────────────────┘
```

**Security group rules (summary)**

| From | To | Port | Reason |
|---|---|---|---|
| ALB | platform-api | 8000 | Public traffic |
| platform-api | orchestrator | 8001 | Internal API |
| orchestrator | crawl4ai | 8000 | Scrape/crawl calls (v.2) |
| orchestrator | browser-service | 8002 | Action sequences |
| browser-service | egress-proxy | 8080 | All browser egress |
| crawl4ai | egress-proxy | 8080 | All Crawl4AI egress (v.2) |
| egress-proxy | Internet | 443/80 | Target sites (via NAT) |

No service is reachable from the internet except through the ALB → platform-api path.

---

## 3. Pre-Deployment Checklist

Complete every item before running `cdk deploy`.

- [ ] AWS CLI configured with correct profile and region
- [ ] Docker daemon running and logged in to ECR (`aws ecr get-login-password | docker login ...`)
- [ ] CDK bootstrapped in target account/region (see §4.1)
- [ ] `.env.deploy` file for production created from `.env.deploy.example`
- [ ] `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` available (at least one LLM provider)
- [ ] `ADMIN_API_KEY` generated and stored securely (seeded to Secrets Manager during deploy)
- [ ] Decided on `retainData` flag (`true` for prod, `false` for dev/staging)
- [ ] ElastiCache Redis configuration confirmed (dev uses container Redis, prod uses ElastiCache)
- [ ] Crawl4AI container image verified (`ghcr.io/unclecode/crawl4ai:latest` or pinned digest)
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

Each service (except Crawl4AI, which is pulled pre-built from GitHub Container Registry) is built from the repo root.

```bash
# Authenticate Docker to ECR
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
aws ecr get-login-password --region $AWS_REGION | \
  docker login --username AWS --password-stdin $ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com

# Create ECR repositories (one-time)
for svc in platform-api orchestrator browser-service egress-proxy; do
  aws ecr create-repository --repository-name scraper/$svc --region $AWS_REGION 2>/dev/null || true
done

# Build and push in-house services
REGISTRY=$ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com

for svc in platform_api orchestrator browser_service egress_proxy; do
  SERVICE_NAME=$(echo $svc | tr '_' '-')
  docker build -f ${svc}/Dockerfile -t scraper/${SERVICE_NAME}:latest .
  docker tag scraper/${SERVICE_NAME}:latest $REGISTRY/scraper/${SERVICE_NAME}:latest
  docker push $REGISTRY/scraper/${SERVICE_NAME}:latest
done
```

> **Note on Crawl4AI:** The Crawl4AI service is deployed directly from the upstream image (`ghcr.io/unclecode/crawl4ai:latest`). To pin to a specific release, update the image URI in `infra/lib/stacks/crawl4ai-stack.ts`.

> **Note on build automation:** CDK `ContainerImage.fromAsset()` in the stacks handles building in-house services automatically during `cdk deploy`. The manual steps above are optional if you want to pre-push images or use a CI/CD pipeline.

### 4.3 Configure Secrets Manager

The CDK deployment imports an existing Secrets Manager secret for API keys. Create it before deployment using the configured name `<stack-name>-api-keys`, for example `web-acquisition-platform-dev-api-keys`, then populate it:

```bash
# Create the secret first if it does not already exist
aws secretsmanager create-secret \
  --name web-acquisition-platform-dev-api-keys \
  --secret-string '{}'

# Update the secret with real values
aws secretsmanager put-secret-value \
  --secret-id web-acquisition-platform-dev-api-keys \
  --secret-string '{
    "anthropic_api_key": "sk-ant-...",
    "openai_api_key": "sk-...",
    "admin_api_key": "your-strong-admin-key-here"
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
3. `ScrapingPlatform-prod-ElastiCache` — Managed Redis cluster
4. `ScrapingPlatform-prod-Cluster` — ECS cluster
5. `ScrapingPlatform-prod-EgressProxy` — mitmproxy Fargate service
6. `ScrapingPlatform-prod-BrowserService` — Playwright Fargate service
7. `ScrapingPlatform-prod-Crawl4AI` — Crawl4AI Fargate service (v.2)
8. `ScrapingPlatform-prod-Orchestrator` — Core logic Fargate service
9. `ScrapingPlatform-prod-PlatformApi` — Public API + ALB

Full deployment takes approximately **10–15 minutes**.

**Outputs to record** (printed at end of deploy):

```
ScrapingPlatform-prod-PlatformApi.PlatformApiUrl = http://ScrapingPlatform-prod-xxxx.us-east-1.elb.amazonaws.com
ScrapingPlatform-prod-Data.L1BucketName = 123456789012-scraper-l1-cache
ScrapingPlatform-prod-Data.L2BucketName = 123456789012-scraper-l2-cache
ScrapingPlatform-prod-Data.LocksTableName = scraper-domain-locks
ScrapingPlatform-prod-Data.JobsTableName = scraper-jobs
ScrapingPlatform-prod-ElastiCache.RedisEndpoint = scrapingplatform-cache.xxx.ng.0001.use1.cache.amazonaws.com:6379
```

Record the **ElastiCache Redis endpoint** — you'll need it for health checks and manual operations.

### 4.5 Seed Initial API Key

**In v.2, this step is automated:** The Platform API bootstrap process reads `ADMIN_API_KEY` from Secrets Manager and auto-seeds it to Redis on first startup.

To verify the key was seeded, run this health check in §4.6 and inspect logs:

```bash
aws logs tail /scraper/platform-api --follow --since 5m
```

Look for a line like:
```
INFO | Admin API key seeded from Secrets Manager
```

**If you need to manually seed or update keys**, use the admin endpoint:

```bash
# Create or update an API key with a quota
curl -X POST http://ALB_URL/admin/keys \
  -H "X-API-Key: CURRENT_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"api_key": "your-new-key", "quota": 1000000}'
```

Or via Redis directly (requires network access to ElastiCache or an ECS Exec session):

```bash
redis-cli -h YOUR_ELASTICACHE_ENDPOINT HSET "apikey:YOUR_NEW_KEY" quota 1000000 used 0 is_admin 1
```

### 4.6 Verify Health

```bash
ALB_URL=http://ScrapingPlatform-prod-xxxx.us-east-1.elb.amazonaws.com

# Platform API health
curl $ALB_URL/health
# Expected: {"status":"ok","service":"platform-api"}

# Crawl4AI health (internal endpoint via service discovery or bastion)
# From within ECS cluster:
curl http://crawl4ai.scraper.local:8000/monitor/health
# Expected: {"status":"healthy","cpu":45.2,"memory":1234,"browsers":{"available":3,"in_use":0}}

# Full scrape test
curl -X POST $ALB_URL/scrape \
  -H "X-API-Key: YOUR_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com", "formats": ["markdown"]}'
```

**Health check interpretation:**
- `status: healthy` — Crawl4AI is running normally
- `browsers.available` — idle browser contexts in pool
- `browsers.in_use` — active browser contexts (should be < MAX_CONCURRENT_TASKS)
- High `in_use` suggests backpressure; consider increasing Crawl4AI capacity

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
| `REDIS_URL` | (ElastiCache endpoint) | Redis connection string |
| `CRAWL4AI_URL` | (service discovery DNS) | Internal Crawl4AI service URL (v.2) |
| `BROWSER_SERVICE_URL` | (service discovery DNS) | Internal Browser Service URL |
| `HTML_CONVERTER_BACKEND` | `crawl4ai` | HTML extraction backend: `crawl4ai`, `trafilatura`, or `readability` |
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
crawl4ai.scraper.local         → Crawl4AI service (v.2)
```

### Egress path

All internet-bound traffic from ECS services flows:

```
ECS Task → NAT Gateway → Internet Gateway → Target Site
         (private subnet)   (public subnet)
```

Browser Service and Crawl4AI route through the Egress Proxy, which is itself in the private subnet and uses the NAT Gateway. This enables per-domain rate limiting and 429 detection.

---

## 7. IAM Permissions Matrix

Each ECS task role follows the principle of least privilege.

| Service | S3 L1 | S3 L2 | DynamoDB Locks | DynamoDB Jobs | Secrets Manager | ElastiCache | ECR Pull | CloudWatch Logs |
|---|---|---|---|---|---|---|---|---|
| platform-api | — | — | — | — | Read | Read | ✓ | ✓ |
| orchestrator | R/W | R/W | R/W | R/W | Read | R/W | ✓ | ✓ |
| browser-service | — | — | — | — | — | Read | ✓ | ✓ |
| egress-proxy | — | — | — | — | — | R/W | ✓ | ✓ |
| crawl4ai | — | — | — | — | — | — | ✓ | ✓ |

All task execution roles additionally need `AmazonECSTaskExecutionRolePolicy` (ECR pull + CloudWatch Logs).

---

## 8. Scaling & Capacity Planning

### Baseline Fargate sizing

| Service | CPU | Memory | Notes | Scaling trigger |
|---|---|---|---|---|
| platform-api | 0.25 vCPU | 512 MB | — | Request count |
| orchestrator | 0.5 vCPU | 1 GB | — | CPU / active crawl jobs |
| browser-service | 1 vCPU | 2 GB | — | Session count |
| egress-proxy | 0.25 vCPU | 512 MB | — | Request throughput |
| crawl4ai | 1 vCPU | 2 GB | shm=1GB; ~2–3 concurrent browsers | Browser pool utilization |

**Crawl4AI Sizing Reference:**
- Browser pool: ~270 MB permanent + ~180 MB per active browser
- **Dev/Staging:** 1 vCPU / 2 GB (shm=1GB) → 2–3 concurrent
- **Prod (canary):** 2 vCPU / 4 GB (shm=2GB) → 5–6 concurrent
- **Prod (standard):** 4 vCPU / 8 GB (shm=3GB) → 10+ concurrent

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

Edit lifecycle rules in `infra/lib/stacks/data-stack.ts`.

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
| crawl4ai | `/scraper/crawl4ai` |

### Key metrics to watch

| Metric | Service | Alert threshold |
|---|---|---|
| CPU utilization | All | > 80% for 3 periods |
| Memory utilization | All | > 80% for 3 periods |
| 5xx error rate | platform-api ALB | > 5% of requests |
| 429 detections | egress-proxy logs | Any occurrence |
| Domain lock conflicts (409) | orchestrator | > 10/hour |
| Cache hit rate | orchestrator | < 30% (L1) |

CDK auto-creates CPU and memory alarms for `platform-api` and `orchestrator` via the `ServiceAlarms` construct in `infra/lib/constructs/cloudwatch-alarms.ts`.

### Monitoring Crawl4AI

Access the Crawl4AI monitoring dashboard from within the VPC or via ECS Exec:

```bash
# From a bastion or ECS Exec session in the cluster
curl http://crawl4ai.scraper.local:8000/monitor/health
curl http://crawl4ai.scraper.local:8000/monitor/requests
```

**Health endpoint response:**
```json
{
  "status": "healthy",
  "cpu": 45.2,
  "memory": 1234,
  "browsers": {
    "available": 3,
    "in_use": 1
  }
}
```

**Metrics to watch:**
- `browsers.in_use` > 80% of pool → consider auto-scaling
- `memory` > 80% allocation → increase ECS task memory
- `status: unhealthy` → check Crawl4AI logs for extraction errors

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

**Crawl4AI extraction errors:**
```
fields @timestamp, level, error_message
| filter @logStream = "/scraper/crawl4ai"
| filter level = "ERROR"
| stats count() as errors by error_message
| sort errors desc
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

### Updating Crawl4AI version

Crawl4AI is consumed as an unmodified upstream image (v0.8.0). To upgrade:

1. Check the [Crawl4AI releases](https://github.com/unclecode/crawl4ai/releases) for breaking changes or improvements
2. Update the image tag in BOTH locations:
   - `docker-compose.yml` → `image: ghcr.io/unclecode/crawl4ai:X.Y.Z`
   - `infra/lib/stacks/crawl4ai-stack.ts` → same tag
3. Update environment variables if upstream defaults change (e.g., `MAX_CONCURRENT_TASKS`)
4. Test in dev/staging first: `docker-compose up` or `cdk deploy --env dev`
5. Deploy to prod: `npx cdk deploy ScrapingPlatform-prod-Crawl4AI --context env=prod`

**Example upgrade:**
```typescript
// infra/lib/stacks/crawl4ai-stack.ts
const image = ecs.ContainerImage.fromRegistry(
  'ghcr.io/unclecode/crawl4ai:0.9.0',  // upgrade to v0.9.0
);
```

**Note:** Crawl4AI is Apache-2.0 licensed and permissive. No restrictions on local modifications if upstream features are insufficient.

### Pinning Crawl4AI to a digest (recommended for production)

For production stability, pin to a specific digest instead of a tag:

```bash
# Get the current digest for the version
docker pull ghcr.io/unclecode/crawl4ai:0.8.0
docker inspect ghcr.io/unclecode/crawl4ai:0.8.0 --format='{{index .RepoDigests 0}}'
# → ghcr.io/unclecode/crawl4ai@sha256:abc123def456...
```

Update both files with the digest:
```typescript
// infra/lib/stacks/crawl4ai-stack.ts
const image = ecs.ContainerImage.fromRegistry(
  'ghcr.io/unclecode/crawl4ai@sha256:abc123def456...',
);
```

Document the pinned version and upgrade date in a `CHANGELOG.md`.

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
- Secrets Manager secret `<stack-name>-api-keys`

To permanently delete retained resources after teardown:

```bash
# Delete retained S3 buckets (empties and deletes)
aws s3 rb s3://$(aws sts get-caller-identity --query Account --output text)-scraper-l1-cache --force
aws s3 rb s3://$(aws sts get-caller-identity --query Account --output text)-scraper-l2-cache --force

# Delete retained DynamoDB tables
aws dynamodb delete-table --table-name scraper-domain-locks
aws dynamodb delete-table --table-name scraper-jobs

# Delete secret
aws secretsmanager delete-secret --secret-id web-acquisition-platform-dev-api-keys --force-delete-without-recovery
```

---

## 11. Deploying v.2.1 Features

The v.2.1 release adds three new features: webhooks, streaming, and real-time monitoring. All are enabled by default and require no additional AWS resources beyond the base deployment.

### Webhook Delivery Configuration

Webhooks require that your client webhook endpoints are:
1. HTTPS with valid TLS certificate
2. Accessible from the Orchestrator instance (VPC egress rule allows HTTPS)
3. Capable of receiving POST requests with JSON body

**No AWS configuration needed** — webhooks are delivered directly from the Orchestrator service.

**To verify webhook capability in production:**

```bash
# The orchestrator should be able to reach your endpoint
aws ec2 describe-security-groups \
  --group-ids sg-orchestrator \
  --query 'SecurityGroups[0].IpPermissions[?ToPort==`443`]'
```

If your webhook endpoint is on a different port or protocol, update the security group:

```bash
aws ec2 authorize-security-group-egress \
  --group-id sg-orchestrator \
  --protocol tcp \
  --port 8443 \
  --cidr 0.0.0.0/0  # Replace with your webhook endpoint's CIDR
```

### Streaming API Configuration

Streaming responses require that your load balancer **does NOT buffer responses**. This is configured automatically in the CDK stacks, but verify:

**In ALB target group settings:**

```bash
aws elbv2 describe-target-group-attributes \
  --target-group-arn arn:aws:elasticloadbalancing:...
```

Ensure these attributes are set:
- `deregistration_delay.timeout_seconds: 30`
- `stickiness.enabled: true` (for streaming session affinity)

The CDK stack sets these automatically, but if manually deployed, add to your ALB config.

### Monitoring Dashboard Deployment

The dashboard (HTML + JavaScript) is served as static assets from the Orchestrator. No separate deployment needed.

**To access the dashboard:**

```
https://api.example.com/dashboard/
```

The dashboard auto-connects to the WebSocket endpoint at `/api/monitor/ws`.

**For CloudFront caching:** Dashboard assets can be cached with a short TTL (~60s):

```bash
# In your CloudFront distribution, add cache behavior:
# Path: /dashboard/*
# TTL: 60 seconds
# Allowed methods: GET, HEAD
```

### S3 Results Bucket Configuration

Async crawls store results in S3 with pre-signed URLs (24-hour expiry).

**Bucket requirements:**

```bash
# Bucket must allow PutObject and GetObject
aws s3api put-bucket-cors \
  --bucket ACCOUNT_ID-scraper-results \
  --cors-configuration '{
    "CORSRules": [{
      "AllowedOrigins": ["https://*.example.com"],
      "AllowedMethods": ["GET"],
      "AllowedHeaders": ["*"],
      "MaxAgeSeconds": 3000
    }]
  }'
```

**Lifecycle policy to clean old results (optional):**

```bash
aws s3api put-bucket-lifecycle-configuration \
  --bucket ACCOUNT_ID-scraper-results \
  --lifecycle-configuration '{
    "Rules": [{
      "Id": "delete-old-results",
      "Status": "Enabled",
      "Expiration": { "Days": 30 },
      "Prefix": "crawl-"
    }]
  }'
```

### CloudWatch Monitoring for v.2.1

Add custom metrics to track v.2.1 features:

**Webhook delivery metrics:**

```bash
aws cloudwatch put-metric-alarm \
  --alarm-name webhook-delivery-failure \
  --alarm-description "Alert if webhooks fail to deliver" \
  --metric-name WebhookDeliveryFailures \
  --namespace Scraper/Webhooks \
  --statistic Sum \
  --period 300 \
  --threshold 5 \
  --comparison-operator GreaterThanThreshold
```

**Streaming connection metrics:**

```bash
aws cloudwatch put-metric-alarm \
  --alarm-name streaming-disconnects \
  --alarm-description "Alert on streaming client disconnections" \
  --metric-name StreamingDisconnects \
  --namespace Scraper/Streaming \
  --statistic Sum \
  --period 300 \
  --threshold 10 \
  --comparison-operator GreaterThanThreshold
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

1. Check Crawl4AI service is running:
   ```bash
   aws ecs describe-services \
     --cluster ScrapingPlatform-prod \
     --services crawl4ai \
     --query 'services[0].{running:runningCount,desired:desiredCount,status:status}'
   ```
2. Check orchestrator can reach Crawl4AI — the security group on `crawl4ai` allows ingress only from the `orchestrator` SG. Verify both SG IDs in the console. The Crawl4AI service should listen on port 8000.
3. Verify Crawl4AI logs for extraction errors:
   ```bash
   aws logs tail /scraper/crawl4ai --follow
   ```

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
