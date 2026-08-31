export const CRAWL4AI_PORT = 11235;
export const PLATFORM_API_PORT = 8000;
export const ORCHESTRATOR_PORT = 8001;
export const BROWSER_SERVICE_PORT = 8002;
export const EGRESS_PROXY_PORT = 8080;
export const REDIS_PORT = 6379;

export const SERVICE_CONNECT_SCRAPE_TIMEOUT_SECONDS = 600;

export interface NamedCidr {
  name: string;
  cidr: string;
}

export const INTERNAL_CLIENT_CIDRS: NamedCidr[] = [
  { name: 'Scraper Troy', cidr: '10.121.160.0/20' },
  { name: 'ZPA', cidr: '10.48.2.64/26' },
  { name: 'ZPA', cidr: '10.26.2.64/26' },
  { name: 'ZPA', cidr: '10.245.8.192/26' },
  { name: 'ZPA', cidr: '10.125.8.192/26' },
  { name: 'ZPA', cidr: '10.125.8.176/28' },
];
