import { DomainRateLimitOptions } from '../constructs/l3/egress-proxy';

/**
 * Single per-domain policy (allow + egress rps/burst + action pacing + working-hours).
 * CDK still injects ALLOWED_DOMAINS / DOMAIN_RATE_LIMITS derived from this file so
 * orchestrator policy and egress token buckets keep the same env contract.
 */
export const ACTION_PACING_FLOOR_SECONDS = 5;
export const DEFAULT_MIN_ACTION_INTERVAL_SECONDS = 5;
export const DEFAULT_MAX_ACTION_INTERVAL_SECONDS = 7;

export interface WorkingHoursOverride {
  /** Explicit sign-off to run this domain outside the default IST/EST window. */
  allow_off_hours?: boolean;
  timezone?: string;
  purge_hour?: number;
  purge_minute?: number;
  resume_hour?: number;
  resume_minute?: number;
}

export interface OemDomainPolicy {
  /** When true, host/glob is on the SSRF allowlist. Rate-only hosts omit this. */
  allowed?: boolean;
  requests_per_second?: number;
  burst?: number;
  /**
   * Seconds between browser actions for this host (orchestrator session+domain clock).
   * `allow()` / allowlist stamp defaults to 5–7. Floor is 5 unless signed off.
   */
  min_action_interval_seconds?: number;
  max_action_interval_seconds?: number;
  delay_min_seconds?: number;
  delay_max_seconds?: number;
  /** Required to set min_action_interval_seconds below ACTION_PACING_FLOOR_SECONDS. */
  pacing_below_floor_signed_off?: boolean;
  working_hours_override?: WorkingHoursOverride;
}

const allow = (extra: OemDomainPolicy = {}): OemDomainPolicy => ({
  allowed: true,
  min_action_interval_seconds: DEFAULT_MIN_ACTION_INTERVAL_SECONDS,
  max_action_interval_seconds: DEFAULT_MAX_ACTION_INTERVAL_SECONDS,
  ...extra,
});

const allowRate = (rps: number, burst: number, extra: OemDomainPolicy = {}): OemDomainPolicy => allow({ requests_per_second: rps, burst, ...extra });

const rateOnly = (rps: number, burst: number): OemDomainPolicy => ({
  requests_per_second: rps,
  burst,
});

/**
 * One edit per OEM host. Wildcards are allowlist-only; exact hosts carry egress buckets.
 * Every `allowed: true` host is stamped with 5–7s action pacing unless it already sets min/max.
 */
const RAW_OEM_DOMAIN_POLICIES: Record<string, OemDomainPolicy> = {
  'kiatechinfo.snapon.com': allowRate(5, 40, {
    min_action_interval_seconds: 5,
    max_action_interval_seconds: 7,
    pacing_below_floor_signed_off: true,
  }),
  '*.snapon.com': allow(),
  'nissan.oempartsonline.com': allowRate(0.5, 2, {
    min_action_interval_seconds: 3,
    max_action_interval_seconds: 5,
    pacing_below_floor_signed_off: true,
  }),
  '*.oempartsonline.com': allow(),
  'snaponepc.com': allowRate(5, 40),
  '*.snaponepc.com': allow(),
  'porsche.com': allowRate(5, 60),
  'ppn.porsche.com': allowRate(5, 60),
  '*.porsche.com': allowRate(5, 60),
  'ui.pab.porsche.com': allowRate(5, 60),
  'api.pab.porsche.com': allowRate(5, 60),
  'cdn.ui.porsche.com': allowRate(5, 60),
  '*.pab.porsche.com': allowRate(5, 60),
  'ws.gfs.porsche.com': allowRate(5, 60),
  'pcss.porsche.com': allowRate(5, 60),
  'techinfo.subaru.com': allowRate(5, 40),
  '*.subaru.com': allow(),
  'mitsubishitechinfo.com': allowRate(5, 60),
  '*.mitsubishitechinfo.com': allow(),
  'mazdaserviceinfo.com': allow(),
  '*.mazdaserviceinfo.com': allow(),
  'portal.mazdausa.com': allowRate(5, 60),
  '*.mazdausa.com': allow(),
  'minitechinfo.bmwgroup.com': allow(),
  'bmwtechinfo.bmwgroup.com': allow(),
  '*.bmwgroup.com': allow({
    min_action_interval_seconds: 6,
    max_action_interval_seconds: 8,
  }),
  'hyundaitechinfo.com': allow(),
  '*.hyundaitechinfo.com': allow(),
  'genesistechinfo.com': allow(),
  '*.genesistechinfo.com': allow(),
  '*.superservice.com': allow(),
  'www.ecat.dealerconnection.com': allowRate(5, 40),
  '*.dealerconnection.com': allow(),
  'partslink24.com': allowRate(10, 60),
  'www.partslink24.com': allowRate(10, 60),
  '*.partslink24.com': allowRate(10, 60),
  'authenticator.pingone.eu': allow(),
  '*.pingone.eu': allow(),
  'xentry.mercedes-benz.com': allowRate(5, 40),
  'startekinfo.com': allowRate(5, 40),
  '*.startekinfo.com': allow(),

  // Egress buckets for hosts that are not themselves crawl allowlist entries.
  'media.superservice.com': rateOnly(5, 60),
  'microcat-america.superservice.com': rateOnly(5, 60),
  'login.superservice.com': rateOnly(5, 60),
  'www.mitsubishitechinfo.com': rateOnly(5, 60),
  'corp.sts.ford.com': rateOnly(5, 40),
  'www.faust.idp.ford.com': rateOnly(5, 40),
  'login.microsoftonline.com': rateOnly(10, 60),
  'wwwapi.ecat.dealerconnection.com': rateOnly(10, 60),
  'am.mazdaserviceinfo.com': rateOnly(5, 60),
  'www.mazdaserviceinfo.com': rateOnly(5, 60),
};

/** Apply 5–7s click pacing to every allowlisted host/glob (not rate-only egress hosts). */
export function stampAllowlistActionPacing(policies: Record<string, OemDomainPolicy>): Record<string, OemDomainPolicy> {
  const stamped: Record<string, OemDomainPolicy> = {};
  for (const [host, policy] of Object.entries(policies)) {
    if (policy.allowed === true) {
      stamped[host] = {
        ...policy,
        min_action_interval_seconds: policy.min_action_interval_seconds ?? DEFAULT_MIN_ACTION_INTERVAL_SECONDS,
        max_action_interval_seconds: policy.max_action_interval_seconds ?? DEFAULT_MAX_ACTION_INTERVAL_SECONDS,
      };
    } else {
      stamped[host] = { ...policy };
    }
  }
  return stamped;
}

export const OEM_DOMAIN_POLICIES = stampAllowlistActionPacing(RAW_OEM_DOMAIN_POLICIES);

export function deriveAllowedDomains(policies: Record<string, OemDomainPolicy> = OEM_DOMAIN_POLICIES): string[] {
  return Object.entries(policies)
    .filter(([, policy]) => policy.allowed === true)
    .map(([host]) => host);
}

export function deriveDomainRateLimits(policies: Record<string, OemDomainPolicy> = OEM_DOMAIN_POLICIES): Record<string, DomainRateLimitOptions> {
  const limits: Record<string, DomainRateLimitOptions> = {};
  for (const [host, policy] of Object.entries(policies)) {
    if (policy.requests_per_second == null || policy.burst == null) {
      continue;
    }
    limits[host] = {
      requests_per_second: policy.requests_per_second,
      burst: policy.burst,
    };
  }
  return limits;
}

export const OEM_ALLOWED_DOMAINS = deriveAllowedDomains();
export const OEM_DOMAIN_RATE_LIMITS = deriveDomainRateLimits();
