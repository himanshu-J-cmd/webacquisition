# EC2 Deployment Guide

This document explains what changed for local headed-browser testing, what must be changed back for EC2 deployment, and how to run the Docker Compose stack on an EC2 host.

## Current Local Changes

The local Windows setup uses two important overrides:

- `orchestrator` runs in Docker.
- `browser-service` runs directly on the Windows host so `headed_browser=true` can open a visible Chromium window.
- Docker reaches the host browser service through `host.docker.internal`.
- Local egress rate limiting and target 429 hard blocking are disabled.

Local `.env` values:

```env
RATE_LIMIT_ENABLED=false
TARGET_429_BLOCK_ENABLED=false
DOMAIN_RATE_LIMITS={}

BROWSER_SERVICE_URL=http://host.docker.internal:8002
BROWSER_EGRESS_PROXY_URL=none

FIRECRAWL_URL=http://firecrawl:3002
ORCHESTRATOR_EGRESS_PROXY_URL=http://egress-proxy:8080
```

Do not use the local `BROWSER_SERVICE_URL=http://host.docker.internal:8002` value in EC2 deployment.

## Deployment Values

For EC2 or any Docker-based deployment, all services should point to Docker service DNS names.

Use these deployment values:

```env
BROWSER_SERVICE_URL=http://browser-service:8002
FIRECRAWL_URL=http://firecrawl:3002
ORCHESTRATOR_EGRESS_PROXY_URL=http://egress-proxy:8080
BROWSER_EGRESS_PROXY_URL=http://egress-proxy:8080

RATE_LIMIT_ENABLED=false
TARGET_429_BLOCK_ENABLED=false
DOMAIN_RATE_LIMITS={}
```

Why:

- `browser-service` is a container in deployment, not a Windows host process.
- `host.docker.internal` is only for local host-to-container debugging.
- `localhost` inside a container means that same container, not the EC2 host.
- Rate-limit switches are disabled so the platform does not create internal `430 Per-domain rate limit exceeded` responses or stale `domain_blocked:*` Redis keys.

Upstream sites can still return their own Cloudflare blocks, `403`, `429`, or `522` responses.

## Files To Check Before Deploying

### `.env`

On EC2, create `.env` from `.env.example`:

```bash
cp .env.example .env
```

Set at minimum:

```env
ADMIN_API_KEY=<long-random-admin-key>
ENVIRONMENT=production
LOG_LEVEL=INFO

BROWSER_SERVICE_URL=http://browser-service:8002
FIRECRAWL_URL=http://firecrawl:3002
ORCHESTRATOR_EGRESS_PROXY_URL=http://egress-proxy:8080
BROWSER_EGRESS_PROXY_URL=http://egress-proxy:8080

RATE_LIMIT_ENABLED=false
TARGET_429_BLOCK_ENABLED=false
DOMAIN_RATE_LIMITS={}
```

Optional:

```env
OPENAI_API_KEY=<only-if-enrich-uses-openai>
ANTHROPIC_API_KEY=<only-if-enrich-uses-anthropic>
```

Do not commit `.env`.

### `.env.deploy`

If using `deploy.sh`, create `.env.deploy` from `.env.deploy.example`:

```bash
cp .env.deploy.example .env.deploy
```

Set:

```env
AWS_ACCOUNT=<12-digit-account-id>
AWS_REGION=us-east-1
ADMIN_API_KEY=<long-random-admin-key>

BROWSER_SERVICE_URL=http://browser-service:8002
FIRECRAWL_URL=http://firecrawl:3002
ORCHESTRATOR_EGRESS_PROXY_URL=http://egress-proxy:8080
BROWSER_EGRESS_PROXY_URL=http://egress-proxy:8080

RATE_LIMIT_ENABLED=false
TARGET_429_BLOCK_ENABLED=false
DOMAIN_RATE_LIMITS={}
```

Do not commit `.env.deploy`.

### `docker-compose.yml`

No deployment edit is required if `.env` has the deployment values above.

The compose file uses safe defaults:

```yaml
BROWSER_SERVICE_URL: "${BROWSER_SERVICE_URL:-http://browser-service:8002}"
FIRECRAWL_URL: "${FIRECRAWL_URL:-http://firecrawl:3002}"
EGRESS_PROXY_URL: "${ORCHESTRATOR_EGRESS_PROXY_URL:-http://egress-proxy:8080}"
EGRESS_PROXY_URL: "${BROWSER_EGRESS_PROXY_URL:-http://egress-proxy:8080}"
RATE_LIMIT_ENABLED: "${RATE_LIMIT_ENABLED:-false}"
TARGET_429_BLOCK_ENABLED: "${TARGET_429_BLOCK_ENABLED:-false}"
DOMAIN_RATE_LIMITS: "${DOMAIN_RATE_LIMITS:-{}}"
```

Check that EC2 `.env` does not override `BROWSER_SERVICE_URL` to `host.docker.internal`.

## EC2 Host Setup

Install Docker and Compose plugin:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg

echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"
```

Log out and back in, then verify:

```bash
docker --version
docker compose version
```

## Deploy With Docker Compose On EC2

From the project directory:

```bash
cd /path/to/WEB_Acquistion_Ec2
cp .env.example .env
```

Edit `.env` with deployment values, then start:

```bash
docker compose pull
docker compose up -d --build
```

Check services:

```bash
docker compose ps
```

Expected services:

- `platform-api`
- `orchestrator`
- `browser-service`
- `egress-proxy`
- `firecrawl`
- `firecrawl-playwright`
- `redis`
- `rabbitmq`
- `nuq-postgres`

## EC2 Security Group

Open inbound:

- `8000/tcp` from trusted IPs or load balancer only.
- `22/tcp` from your admin IP for SSH.

Do not expose these publicly:

- `8001` orchestrator
- `8002` browser-service
- `8080` egress-proxy
- `6379` redis
- `5672` rabbitmq
- `5432` postgres

In the current compose file only `platform-api:8000` and `egress-proxy:8080` are published. For production, prefer not to publish `8080` externally. If not needed for debugging, remove this from `egress-proxy`:

```yaml
ports:
  - "8080:8080"
```

Internal services can still reach `egress-proxy` through Docker networking.

## Validate Deployment

Health:

```bash
curl http://localhost:8000/health
```

Expected:

```json
{"status":"ok","service":"platform-api"}
```

Verify egress settings:

```bash
docker compose exec -T egress-proxy python -c "from egress_proxy.config import get_settings; s=get_settings(); print(s.rate_limit_enabled, s.target_429_block_enabled, s.domain_rate_limits)"
```

Expected:

```text
False False {}
```

Verify orchestrator service routing:

```bash
docker compose exec -T orchestrator python -c "import os; print(os.environ['BROWSER_SERVICE_URL']); print(os.environ['FIRECRAWL_URL']); print(os.environ['EGRESS_PROXY_URL'])"
```

Expected:

```text
http://browser-service:8002
http://firecrawl:3002
http://egress-proxy:8080
```

Smoke test scrape:

```bash
curl -X POST http://localhost:8000/scrape \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $ADMIN_API_KEY" \
  -d '{
    "url": "https://example.com/",
    "formats": ["markdown"],
    "cache_mode": "skip_all",
    "timeout_ms": 60000
  }'
```

## Headed Browser In Deployment

Do not use `headed_browser=true` on normal EC2 Docker deployment unless you configure a display server or VNC. Linux containers do not have a visible desktop by default.

Use this in deployment:

```json
"headed_browser": false,
"stealth": true
```

Use `headed_browser=true` only for local Windows debugging where `browser-service` runs on the host.

## Local Windows Headed Debugging

Local `.env` can override Docker routing:

```env
BROWSER_SERVICE_URL=http://host.docker.internal:8002
BROWSER_EGRESS_PROXY_URL=none
RATE_LIMIT_ENABLED=false
TARGET_429_BLOCK_ENABLED=false
```

Start host browser-service:

```powershell
$env:PYTHONPATH = (Get-Location).Path
$env:EGRESS_PROXY_URL = "none"
.\.venv-browser\Scripts\python.exe -m uvicorn browser_service.main:app --host 0.0.0.0 --port 8002
```

Restart Docker services so `orchestrator` picks up `.env`:

```powershell
docker compose up -d orchestrator platform-api
```

For deployment, remove these local overrides or replace them with Docker service DNS names.

## Rate Limit And Blocking Controls

The egress proxy has two controls:

- `RATE_LIMIT_ENABLED`: enables platform token-bucket rate limiting.
- `TARGET_429_BLOCK_ENABLED`: converts upstream `429` into platform hard blocks and stores `domain_blocked:*` keys in Redis.
- Empty `DOMAIN_RATE_LIMITS={}` means no domains are throttled, even when `RATE_LIMIT_ENABLED=true`.

Recommended defaults:

```env
RATE_LIMIT_ENABLED=false
TARGET_429_BLOCK_ENABLED=false
DOMAIN_RATE_LIMITS={}
```

If you intentionally want platform throttling:

```env
RATE_LIMIT_ENABLED=true
DOMAIN_RATE_LIMITS={"example.com":{"requests_per_second":0.5,"burst":2}}
```

To intentionally apply one global limit to all domains:

```env
RATE_LIMIT_ENABLED=true
DOMAIN_RATE_LIMITS={"*":{"requests_per_second":5,"burst":20}}
```

Clear stale local keys if needed:

```bash
docker exec web_acquistion_ec2-redis-1 redis-cli --scan --pattern "ratelimit:*" | xargs -r -n1 docker exec web_acquistion_ec2-redis-1 redis-cli DEL
docker exec web_acquistion_ec2-redis-1 redis-cli --scan --pattern "domain_blocked:*" | xargs -r -n1 docker exec web_acquistion_ec2-redis-1 redis-cli DEL
```

PowerShell equivalent:

```powershell
docker exec web_acquistion_ec2-redis-1 redis-cli --scan --pattern "ratelimit:*" | ForEach-Object { docker exec web_acquistion_ec2-redis-1 redis-cli DEL $_ }
docker exec web_acquistion_ec2-redis-1 redis-cli --scan --pattern "domain_blocked:*" | ForEach-Object { docker exec web_acquistion_ec2-redis-1 redis-cli DEL $_ }
```

## Common Deployment Mistakes

- Do not deploy with `BROWSER_SERVICE_URL=http://host.docker.internal:8002`.
- Do not deploy with `BROWSER_EGRESS_PROXY_URL=none` unless you intentionally want browser traffic to bypass the proxy.
- Do not set `headed_browser=true` for production API tests unless display/VNC is configured.
- Do not commit `.env`, `.env.deploy`, API keys, or cloud credentials.
- Do not expose internal ports publicly.

## Deployment Checklist

- [ ] `.env` or `.env.deploy` has deployment DNS values, not local Windows values.
- [ ] `ADMIN_API_KEY` is strong and not the local fallback.
- [ ] `RATE_LIMIT_ENABLED=false` unless platform throttling is required.
- [ ] `TARGET_429_BLOCK_ENABLED=false` unless hard-stop behavior is required.
- [ ] `BROWSER_EGRESS_PROXY_URL=http://egress-proxy:8080` for deployment.
- [ ] `BROWSER_SERVICE_URL=http://browser-service:8002` for deployment.
- [ ] `FIRECRAWL_URL=http://firecrawl:3002`.
- [ ] `ORCHESTRATOR_EGRESS_PROXY_URL=http://egress-proxy:8080`.
- [ ] EC2 security group exposes only required public ports.
- [ ] `docker compose ps` shows every service `Up`.
- [ ] `/health` and `/scrape` smoke tests pass.
