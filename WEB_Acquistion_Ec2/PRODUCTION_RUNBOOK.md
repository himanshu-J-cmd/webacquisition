# v.2.3 Production Runbook

## Overview

This runbook provides operational procedures for running the v.2.3 Scraping Platform Orchestrator in production, including deployment, scaling, monitoring, incident response, and troubleshooting.

## Deployment Checklist

### Pre-Deployment

- [ ] Review AWS_DEPLOYMENT.md for infra setup (CDK stacks, ECR, Secrets Manager)
- [ ] Verify Crawl4AI container is running and healthy: `curl http://crawl4ai:11235/health`
- [ ] Confirm Redis cluster is accessible and has capacity: `redis-cli INFO memory`
- [ ] Review security: CORS headers, API key validation, HTTPS enabled
- [ ] Set up monitoring: CloudWatch, Datadog, or equivalent
- [ ] Prepare incident response contacts (PagerDuty, Slack, etc.)

### Deployment Steps

1. **Build and Push Docker Image**
   ```bash
   aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin [ACCOUNT].dkr.ecr.us-east-1.amazonaws.com
   docker build -t crawl-orchestrator:2.3.0 .
   docker tag crawl-orchestrator:2.3.0 [ACCOUNT].dkr.ecr.us-east-1.amazonaws.com/crawl-orchestrator:2.3.0
   docker push [ACCOUNT].dkr.ecr.us-east-1.amazonaws.com/crawl-orchestrator:2.3.0
   ```

2. **Deploy with AWS CDK**
   ```bash
   cd infra
   cdk deploy CrawlOrchestrationStack --require-approval never
   ```

3. **Verify Deployment**
   ```bash
   curl https://api.example.com/health
   # Expected: {"status": "ok", "service": "orchestrator", "version": "2.3.0", ...}
   ```

4. **Smoke Test**
   ```bash
   # Small crawl to verify end-to-end functionality
   curl -X POST https://api.example.com/api/crawl \
     -H "Content-Type: application/json" \
     -d '{"seed_url":"https://example.com","max_pages":3}'
   ```

## Scaling Procedures

### Horizontal Scaling (Multiple Orchestrator Instances)

**Scenario:** Crawl throughput exceeds single instance capacity

**Action:**
```bash
# In CloudFormation or CDK, scale ECS desired count
aws ecs update-service \
  --cluster crawl-production \
  --service orchestrator-service \
  --desired-count 5  # Increase from current count
```

**Verification:**
```bash
aws ecs describe-services \
  --cluster crawl-production \
  --services orchestrator-service | jq '.services[0].runningCount'
```

**Considerations:**
- Orchestrator instances are stateless; scale freely
- Load balancer distributes requests round-robin
- Each instance gets own metrics in dashboard
- Sticky sessions recommended if client tracks job IDs

### Vertical Scaling (More Resources per Instance)

**Scenario:** Single instance CPU/memory at 80%+ utilization

**Action:**
```bash
# Edit ECS task definition to increase vCPU/memory
aws ecs register-task-definition \
  --family orchestrator-task \
  --cpu 1024 \
  --memory 2048 \
  --container-definitions '[...]'  # Updated container spec
```

**Considerations:**
- Requires rolling update (brief downtime)
- Cost increase per instance
- Check Crawl4AI capacity supports more concurrent tasks

### Crawl4AI Scaling

**Scenario:** Browser pool exhausted, pages waiting in queue

**Action:**
```bash
# Increase Crawl4AI container resources
docker run -d \
  -e MAX_CONCURRENT_TASKS=10 \
  -e HEADLESS=true \
  -p 11235:11235 \
  --shm-size=2g \
  unclai/crawl4ai:0.8.0
```

**Considerations:**
- `MAX_CONCURRENT_TASKS` limits simultaneous page fetches
- Shared memory (--shm-size) required for browser instances
- Each task uses ~200-300MB memory
- Monitor browser crashes: `curl http://crawl4ai:11235/health`

### Redis Scaling (Caching & State)

**Scenario:** Cache evictions increasing, job store lag

**Action:**
```bash
# Scale ElastiCache cluster
aws elasticache modify-replication-group \
  --replication-group-id crawl-cache-prod \
  --cache-node-type cache.r6g.xlarge  # Larger instance
  --apply-immediately
```

**Monitoring:**
```bash
redis-cli INFO stats  # Evictions, hits, misses
redis-cli INFO memory  # Used memory, peak memory
```

## Monitoring & Alerting

### Key Metrics to Watch

**Orchestrator Health:**
```bash
# CPU utilization per instance
aws cloudwatch get-metric-statistics \
  --namespace AWS/ECS \
  --metric-name CPUUtilization \
  --dimensions Name=ServiceName,Value=orchestrator-service \
  --statistics Average \
  --start-time 2026-05-15T00:00:00Z \
  --end-time 2026-05-15T01:00:00Z \
  --period 300
```

**Crawl Performance:**
```bash
# Pages processed per minute (from dashboard)
curl https://api.example.com/api/monitor/health | jq .throughput_pages_per_min

# Cache hit rate
curl https://api.example.com/api/monitor/health | jq .cache_hit_rate
```

**Error Rates:**
```bash
# Recent errors count
curl https://api.example.com/api/monitor/errors | jq '.error_summary | length'
```

### Alert Thresholds

**Critical:**
- Orchestrator response time > 10s
- Crawl4AI health endpoint unreachable
- Redis connection failures
- Error rate > 10% of pages

**Warning:**
- CPU utilization > 80%
- Memory utilization > 80%
- Browser pool utilization > 80%
- Cache hit rate < 20%

### Dashboard Monitoring

**Access live dashboard:**
```
https://api.example.com/dashboard/
```

**Watch for:**
- Green status indicator → healthy
- Orange → 1 metric warning (approaching threshold)
- Red → 1 metric critical (exceeds threshold)
- Browser pool > 80% utilization → warning badge

## Incident Response

### Scenario 1: Crawl4AI Service Down

**Symptom:**
- All crawls returning 500 errors: "Connection refused to http://crawl4ai:11235"
- Dashboard shows 0% cache hit rate, 100% error rate

**Investigation:**
```bash
# Check Crawl4AI container status
docker ps | grep crawl4ai
docker logs [CONTAINER_ID] | tail -50

# Test connectivity
curl -i http://crawl4ai:11235/health
```

**Recovery:**
```bash
# Restart Crawl4AI
docker restart [CONTAINER_ID]

# Wait for startup (~5 seconds)
sleep 5 && curl http://crawl4ai:11235/health

# If restart fails, check logs for errors (OOM, GPU driver, etc.)
# Scale up memory or investigate root cause
```

**Impact:**
- In-flight crawls fail
- Queued URLs don't process
- Clients receive errors immediately (no retries automatic)

**Prevention:**
- Health check every 30s
- Auto-restart policy: `--restart on-failure:5`
- Monitor browser crash logs

### Scenario 2: Redis Connection Pool Exhausted

**Symptom:**
- Crawls timeout on lock acquisition
- Dashboard shows connection refused errors
- Logs: "redis.asyncio.ConnectionError: Connection pool is full"

**Investigation:**
```bash
# Check Redis pool status
redis-cli INFO clients
# Look for connected_clients approaching max_clients

# Check if keys are leaking
redis-cli KEYS "domain-lock:*" | wc -l
redis-cli KEYS "job:*" | wc -l
```

**Recovery:**
```bash
# Restart orchestrator to reset connection pool
aws ecs update-service \
  --cluster crawl-production \
  --service orchestrator-service \
  --force-new-deployment

# If that doesn't help, check Redis for stuck locks
redis-cli DEL "domain-lock:*"  # ⚠️ DANGEROUS: causes concurrent domain crawls

# Check domain_lock_ttl_seconds in config (should be 300)
```

**Prevention:**
- Monitor `redis_pool_overflow` metric
- Set `pool_size=20, pool_overflow=10` in config
- Ensure domain locks expire: check TTL on sample key

### Scenario 3: High Error Rate on Specific Domain

**Symptom:**
- Dashboard shows 50% error rate for pages from `example.com`
- Other domains working fine
- Error type: mostly "timeout" and "extraction"

**Investigation:**
```bash
# Check recent errors
curl https://api.example.com/api/monitor/errors | jq .error_summary

# Check Crawl4AI logs for domain-specific issues
docker logs crawl4ai | grep example.com

# Test manual fetch from Crawl4AI
curl -X POST http://crawl4ai:11235/scrape \
  -H "Content-Type: application/json" \
  -d '{"urls":["https://example.com"]}'
```

**Recovery:**
```bash
# If domain has rate limiting, increase per_domain_delay_ms
# In next crawl request:
{
  "seed_url": "https://example.com",
  "per_domain_delay_ms": 3000  # Increase from 1000
}

# If domain blocks user-agent, check Crawl4AI user agent
# If extraction failing, check if page structure changed
```

**Prevention:**
- Monitor error rates by domain
- Alert on domain-specific error spike (> 30%)
- Review site Terms of Service for rate limits

### Scenario 4: Webhook Delivery Failures

**Symptom:**
- Async crawls completing but webhooks not received
- Dashboard shows "Webhook delivery failed for {job_id}"
- Logs: "Failed to deliver webhook after 5 retries"

**Investigation:**
```bash
# Check webhook handler logs
docker logs orchestrator | grep "webhook"

# Verify webhook endpoint is accessible
curl -X POST https://webhook.example.com/callback \
  -H "Content-Type: application/json" \
  -d '{"test":"payload"}'

# Check if webhook URL is in job record
redis-cli GET "job:crawl-abc123"
```

**Recovery:**
```bash
# If webhook endpoint is down, it will retry with exponential backoff
# Message queued to DLQ for manual retry

# Check DLQ queue
redis-cli LLEN "webhook-dlq"

# Manually retry a webhook (if endpoint is fixed)
redis-cli LPOP "webhook-dlq"  # Get message
# Re-send to endpoint

# If webhook secret is wrong, client signature verification fails
# Verify secret matches in request vs. config
```

**Prevention:**
- Webhook endpoint should be HTTPS with TLS certificate
- Configure timeout > 5 seconds (accounts for retries)
- Implement webhook signature verification (see USER_GUIDE.md)
- Monitor DLQ size regularly

### Scenario 5: Streaming Response Interrupted

**Symptom:**
- Client receives partial NDJSON response
- Last line is NOT the summary (incomplete crawl)
- Happens ~1-2 hours into large crawl

**Investigation:**
```bash
# Check orchestrator logs for errors
docker logs orchestrator | grep "Streaming error" | tail -20

# Check client connection logs (network interruptions)
# Look for: firewall timeouts, load balancer limits, browser crashes

# Test with smaller crawl (max_pages=10)
curl -X POST https://api.example.com/api/crawl \
  -H "Content-Type: application/json" \
  -d '{"seed_url":"https://example.com","stream":true,"max_pages":10}' -N
```

**Recovery:**
```bash
# If interrupted mid-stream:
# 1. Client detects no final summary line
# 2. Retry with same seed_url (will re-process URLs)
# 3. Or mark specific failed URLs and retry individually

# Check for connection timeout on load balancer
# In nginx: increase proxy_read_timeout to 1h (large crawls)
location /api/crawl {
    proxy_read_timeout 3600s;
}
```

**Prevention:**
- Monitor streaming duration by browser session
- Alert if stream takes > 1 hour (unusual)
- Check firewall rules: inactive connection timeout

## Performance Tuning

### Crawl Throughput Optimization

**Current bottleneck:** Crawl4AI browser pool size

**To increase throughput:**
1. Increase `MAX_CONCURRENT_TASKS` in Crawl4AI
2. Increase `--shm-size` in Docker (for more browsers)
3. Scale orchestrator instances horizontally

**Typical throughput:**
- Single orchestrator, 5 concurrent tasks: 10-20 pages/min
- Single orchestrator, 10 concurrent tasks: 20-40 pages/min
- 5 orchestrators, 5 tasks each: 50-100 pages/min

### Cache Hit Rate Optimization

**Current:** 30-40% cache hit rate on repeat crawls

**To improve:**
1. Increase L2 cache TTL (Redis expiration)
2. Monitor cache evictions: `redis-cli INFO stats | grep evictions`
3. Consider persistent cache (S3 with versioning)

### Memory Usage Optimization

**Monitor:**
```bash
# Orchestrator memory per instance
docker stats orchestrator | grep MEMORY

# Redis memory usage
redis-cli INFO memory | grep used_memory_human

# Crawl4AI memory (browser instances)
docker stats crawl4ai | grep MEMORY
```

**To reduce:**
1. Reduce MonitoringHandler.history deque size (currently 120 entries)
2. Reduce error deque size (currently 20 entries)
3. Stream results instead of buffering (use `stream=true`)

## Maintenance

### Daily Tasks

- [ ] Check orchestrator health endpoint
- [ ] Review error log (dashboard recent_errors)
- [ ] Verify webhook delivery success rate

### Weekly Tasks

- [ ] Check Redis memory usage and evictions
- [ ] Review slowest pages (timeout logs)
- [ ] Check S3 results bucket size and cleanup old results
- [ ] Update Crawl4AI to latest patch release if critical fixes available

### Monthly Tasks

- [ ] Review and optimize error-prone domains
- [ ] Capacity planning: throughput trends, resource utilization
- [ ] Security audit: API logs, webhook signatures
- [ ] Disaster recovery drill: restore from backup, failover test

### Quarterly Tasks

- [ ] Crawl4AI major version review (0.8.0 → 0.9.0)
- [ ] Performance benchmarking: throughput, latency, resource usage
- [ ] Documentation review and updates
- [ ] Plan for next release (v.2.2 roadmap)

## Rollback Procedures

### If Deployment Fails

```bash
# Rollback to previous ECS task definition
aws ecs update-service \
  --cluster crawl-production \
  --service orchestrator-service \
  --task-definition orchestrator-task:123  # Previous version

# Wait for rollout
aws ecs wait services-stable \
  --cluster crawl-production \
  --services orchestrator-service
```

### If v.2.1 Features Introduce Regressions

```bash
# Disable streaming/webhook temporarily
# Edit config: STREAMING_ENABLED=false, WEBHOOKS_ENABLED=false

# Deploy v.2.0 (compatible)
docker pull [ACCOUNT].dkr.ecr.us-east-1.amazonaws.com/crawl-orchestrator:2.0.0
aws ecs update-service --task-definition orchestrator-task:v2_0_0
```

### If Database Corruption

```bash
# Redis: restore from snapshot
aws elasticache describe-snapshots --replication-group-id crawl-cache-prod
aws elasticache restore-cache-cluster \
  --cache-cluster-id crawl-cache-restored \
  --snapshot-name crawl-prod-snapshot-20260515

# S3: restore results from versioning
aws s3api list-object-versions --bucket crawl-results | jq '.Versions | sort_by(.LastModified) | last'
```

## On-Call Guide

**When Paged:**
1. Open dashboard: https://api.example.com/dashboard/
2. Check status indicator color
3. Review recent errors
4. Check orchestrator logs: `docker logs orchestrator | tail -50`

**Common Quick Fixes:**
- Red status → restart orchestrator: `docker restart orchestrator`
- WebSocket disconnected → refresh dashboard browser tab
- 100% error rate → check Crawl4AI health endpoint
- Slow response → check CPU/memory on monitoring dashboard

**When to Escalate:**
- Multiple orchestrator instances down
- Redis cluster down
- Crawl4AI service unrecoverable
- Data loss suspected

## Support Contacts

- **Engineering Team:** #crawl-platform Slack
- **DevOps:** devops@example.com
- **PagerDuty:** https://example.pagerduty.com
- **Status Page:** https://status.example.com

## Related Documentation

- [AWS Deployment Guide](AWS_DEPLOYMENT.md)
- [User API Guide](USER_GUIDE.md)
- [Streaming Implementation](STREAMING_IMPLEMENTATION.md)
- [Dashboard Implementation](DASHBOARD_IMPLEMENTATION.md)
