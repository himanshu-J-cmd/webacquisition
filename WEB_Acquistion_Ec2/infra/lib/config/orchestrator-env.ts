/**
 * Orchestrator container env vars shared between ECS and docker-compose parity.
 * Secrets (JWT, passwords, API keys) remain CDK secrets / local .env only.
 */
export const ORCHESTRATOR_BROWSER_ENV: Record<string, string> = {
  HTML_CONVERTER_BACKEND: 'crawl4ai',
  CRAWL4AI_BROWSER_MODE: 'default',
  CRAWL4AI_HEADLESS: 'true',
  CRAWL4AI_ENABLE_STEALTH: 'false',
  CRAWL4AI_ISOLATED_SESSIONS: 'true',
  CRAWL4AI_MAX_BROWSER_SESSIONS: '25',
  CRAWL4AI_MAX_CONCURRENT_SCRAPES: '25',
  SCRAPE_SESSION_TTL_SECONDS: '72000',
  // Hot Redis audit retention — keep short; long history belongs in SIEM/S3 if required.
  AUDIT_RETENTION_DAYS: '90',
  ACQUISITION_WINDOW_ENABLED: 'true',
  ACQUISITION_WINDOW_TIMEZONE: 'Asia/Kolkata',
  ACQUISITION_WINDOW_PURGE_HOUR: '1',
  ACQUISITION_WINDOW_PURGE_MINUTE: '30',
  ACQUISITION_WINDOW_RESUME_HOUR: '9',
  ACQUISITION_WINDOW_RESUME_MINUTE: '0',
  EGRESS_PROXY_RETRY_ATTEMPTS: '2',
  EGRESS_PROXY_RETRY_DELAY_SECONDS: '2.0',
  EGRESS_PROXY_HEALTH_TIMEOUT_SECONDS: '5.0',
  // Used when mitmproxy CA is mounted (docker volume or ECS EFS) at this path.
  MITMPROXY_CA_CERT: '/mitmproxy-certs/mitmproxy-ca-cert.pem',
};
