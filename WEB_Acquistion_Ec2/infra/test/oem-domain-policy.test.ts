import {
  ACTION_PACING_FLOOR_SECONDS,
  DEFAULT_MAX_ACTION_INTERVAL_SECONDS,
  DEFAULT_MIN_ACTION_INTERVAL_SECONDS,
  OEM_DOMAIN_POLICIES,
  deriveAllowedDomains,
  deriveDomainRateLimits,
} from '../lib/config/oem-domain-policy';

test('derived allowlist includes Kia glob and excludes rate-only Microsoft login', () => {
  const allowed = deriveAllowedDomains();
  expect(allowed).toContain('kiatechinfo.snapon.com');
  expect(allowed).toContain('*.snapon.com');
  expect(allowed).toContain('www.partslink24.com');
  expect(allowed).toContain('porsche.com');
  expect(allowed).toContain('ppn.porsche.com');
  expect(allowed).toContain('*.porsche.com');
  expect(allowed).toContain('ui.pab.porsche.com');
  expect(allowed).toContain('api.pab.porsche.com');
  expect(allowed).toContain('*.pab.porsche.com');
  expect(allowed).not.toContain('login.microsoftonline.com');
});

test('derived rate limits keep Nissan SPA-safe burst and omit allow-only wildcards', () => {
  const limits = deriveDomainRateLimits();
  expect(limits['nissan.oempartsonline.com']).toEqual({
    requests_per_second: 0.5,
    burst: 2,
  });
  expect(limits['kiatechinfo.snapon.com']).toEqual({
    requests_per_second: 5,
    burst: 40,
  });
  expect(limits['*.snapon.com']).toBeUndefined();
  expect(limits['porsche.com']).toEqual({ requests_per_second: 5, burst: 60 });
  expect(limits['*.porsche.com']).toEqual({ requests_per_second: 5, burst: 60 });
  expect(limits['*.pab.porsche.com']).toEqual({ requests_per_second: 5, burst: 60 });
  expect(limits['www.partslink24.com']).toEqual({ requests_per_second: 10, burst: 60 });
  expect(limits['partslink24.com']).toEqual({ requests_per_second: 10, burst: 60 });
  expect(limits['*.partslink24.com']).toEqual({ requests_per_second: 10, burst: 60 });
  expect(limits['login.microsoftonline.com']).toEqual({
    requests_per_second: 10,
    burst: 60,
  });
});

test('every allowlisted host has 5–7s action pacing unless overridden', () => {
  expect(ACTION_PACING_FLOOR_SECONDS).toBe(5);
  expect(DEFAULT_MIN_ACTION_INTERVAL_SECONDS).toBe(5);
  expect(DEFAULT_MAX_ACTION_INTERVAL_SECONDS).toBe(7);
  expect(OEM_DOMAIN_POLICIES['kiatechinfo.snapon.com']).toMatchObject({
    min_action_interval_seconds: 5,
    max_action_interval_seconds: 7,
    pacing_below_floor_signed_off: true,
  });
  expect(OEM_DOMAIN_POLICIES['*.bmwgroup.com']).toMatchObject({
    min_action_interval_seconds: 6,
    max_action_interval_seconds: 8,
  });
  expect(OEM_DOMAIN_POLICIES['nissan.oempartsonline.com']).toMatchObject({
    min_action_interval_seconds: 3,
    max_action_interval_seconds: 5,
    pacing_below_floor_signed_off: true,
  });
  const overridden = new Set(['kiatechinfo.snapon.com', '*.bmwgroup.com', 'nissan.oempartsonline.com']);
  for (const host of deriveAllowedDomains()) {
    if (overridden.has(host)) {
      continue;
    }
    expect(OEM_DOMAIN_POLICIES[host].min_action_interval_seconds).toBe(5);
    expect(OEM_DOMAIN_POLICIES[host].max_action_interval_seconds).toBe(7);
  }
  expect(OEM_DOMAIN_POLICIES['login.microsoftonline.com'].min_action_interval_seconds).toBeUndefined();
  expect(OEM_DOMAIN_POLICIES['login.microsoftonline.com'].max_action_interval_seconds).toBeUndefined();
});
