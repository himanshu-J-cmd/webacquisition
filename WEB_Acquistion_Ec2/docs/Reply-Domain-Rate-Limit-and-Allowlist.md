# Reply: Domain rate limits, action pacing, and allowlist design

**To:** David  
**Re:** Egress vs action-layer throttling; runtime domain config; single source of truth for per-domain policy  
**Status:** Design response / current intentional behavior  
**Date:** 2026-07-14

---

## Summary

Your mental model on units is largely right: egress meters **HTTP requests**, not clicks, and high burst values (40 / 60) mainly absorb SPA/XHR fan-out. That does **not** mean egress is the wrong place for volume control.

We intentionally keep **both**:

| Layer | Unit | Role |
|---|---|---|
| **Egress token bucket** (`DOMAIN_RATE_LIMITS`) | Outbound HTTP request (non-static) | Primary **volume / anti-429** guardrail for a domain across all traffic |
| **Orchestrator action spacing** (`min_action_interval_seconds`, default **5s**) | Browser action start → next action start | **Behavioral** pacing so the UI is driven more like a human |

Clicks are not the wrong abstraction for “look human”; **raw request rate** is still the right abstraction for “don’t trip the target’s limits.” Those goals differ, so one dial cannot replace the other.

On your config notes: deploy-time allowlist / rate limits are intentional today; `reload_allowlist()` exists but is unused. Collapsing per-domain policy into **one keyed source of truth** is a good improvement and does not conflict with keeping the allowlist as a lightweight authorization guardrail.

---

## 1. Where the throttle is applied — answer to the main question

### 1.1 What egress actually does

Configured in `infra/lib/config/domain-rate-limits.ts` (CDK → container `DOMAIN_RATE_LIMITS`) and mirrored in local `.env`.

Implementation:

- `egress_proxy/rate_limiter.py` — Redis token bucket, **1 token per request**
- `egress_proxy/addon.py` — consume on each outbound request; over limit → **HTTP 430**
- `egress_proxy/domain_rules.py` — static assets (images, CSS, JS, fonts, etc.) exempt from the bucket but still logged

Typical OEM tuning:

- Nissan-style: low rps / small burst (page-like traffic)
- Microcat / Superservice / Kia / Porsche-style: higher rps / burst **40–60** so a single navigation’s XHR spray does not self-throttle mid-action

Local `.env` already documents why bursts are high:

> Default 1 rps / burst 3 throttles SPA navigations → selector timeouts without this.

So yes: burst is largely **fan-out envelope**, not “40 human clicks.” That is expected for SPA backends.

### 1.2 What the orchestrator already does (correction to one detail)

You wrote that the action layer has per-page pacing but **no** per-click limit inside an action sequence.

There **is** in-sequence spacing today:

- `shared/action_runner.py` → `execute_sequence(..., min_interval_seconds=...)`
- Documented as anti-bot **click / action pacing**
- Wired from orchestrator settings: `min_action_interval_seconds` default **5.0** (`orchestrator/config.py`)
- Used on Crawl4AI scrape paths (`crawl4ai_client.py`, `browser_actions.py`)

Separately, discovery/crawl jobs can use `per_page_delay_ms` between pages.

So behavioral pacing already exists at the action layer. What egress cannot do — and never will — is know which XHRs belong to the same logical click. That part of your analysis is correct.

Caveats on action spacing:

- Interval applies between consecutive **actions** (click, wait, type, `js_eval`, …), not only “user clicks”
- OEM scripts often embed their own waits; effective pace is often wait-dominated
- Not every browser path passes the interval unless that code path wires `min_action_interval_seconds`

### 1.3 Why egress remains the primary volume control

From the **target’s** perspective, what usually matters for 429 / WAF / CDN rules is **request rate per IP (or similar)**, not Playwright click count.

Egress is the only layer that:

1. Sees **all** outbound HTTP for a domain (page loads + dynamic XHR/API under each click)
2. Shares one Redis bucket across **sessions / jobs / workers** hitting the same host
3. Rejects **before** the request reaches the OEM (**430**), separate from target-side hard stop (**531** after upstream 429/WAF)

If we treated click-rate as the only primary control and loosened egress to “almost unlimited,” one heavy fan-out click (or two concurrent sessions) could still trip the site while the action timer looks fine.

### 1.4 Why action-layer pacing still matters (and is not a duplicate)

Egress does **not** encode “drive the UI like a person.”

A polite request budget can still look robotic if the action loop fires selectors as fast as the network allows. Action spacing addresses **interaction tempo**. Egress addresses **aggregate request volume**.

So:

- **Click / navigation rate** → action layer (already: `min_action_interval_seconds`; OEM scripts can tighten further)
- **Raw request ceiling / anti-429 safety net** → egress bucket (coarse, per-domain, shared)

Your instinct that egress should stay a **coarse volume guardrail** rather than a perfect “human interaction” meter is correct. We are not claiming burst 60 ≈ 60 real interactions. We are claiming egress must remain a real domain-wide request budget because that is what targets meter.

### 1.5 Where you could still be “wrong” (the pushbacks you asked for)

**A. Raw request rate is exactly what matters for staying under radar**  
Often yes for WAF/CDN/API gateway rules. In that framing, egress is the right primary *volume* control; clicks alone are an incomplete proxy.

**B. Fan-out can be stable enough that the bucket is a good-enough proxy**  
If one Microcat click reliably costs ~N billable requests, then  
`burst ≈ N × allowed_click_burst` and `rps ≈ N × allowed_clicks_per_second`  
makes the bucket a calibrated envelope for interaction rate without egress understanding clicks. High bursts are then intentional calibration, not accidental duplication.

**C. Adding a second “primary click limiter” without clarifying roles**  
Can create opaque double-tuning (which dial fixed 430? which fixed 531?). Prefer clarifying ownership over stacking identical semantics.

**Conclusion on design:** intentional dual control, different units. No change required to “move rate limiting off egress.” Optional future work is tuning / measurement (reqs-per-click per OEM), not replacing egress with clicks.

---

## 2. Mental model diagram

```
Logical click / navigation (orchestrator knows this)
        │
        │  min_action_interval_seconds (~5s between action starts)
        ▼
Browser / OEM JS fan-out (many XHR/API calls)
        │
        ▼
Egress proxy (cannot group by click)
        │  1 token / non-static request
        │  DOMAIN_RATE_LIMITS per domain (Redis)
        ▼
OEM origin / WAF
        │
        ├─ platform over budget     → 430 (self-throttle)
        └─ target 429 / WAF signal  → 531 + domain_blocked
```

---

## 3. Note 1 — Not runtime-configurable (allow list & rate limits)

### 3.1 Current behavior (confirmed)

Both are **deploy-time / startup-time**:

1. Edited in TS config (`allowed-domains.ts`, `domain-rate-limits.ts`)
2. Injected as ECS task env vars at **CDK deploy** (`ALLOWED_DOMAINS`, `DOMAIN_RATE_LIMITS`)
3. Read once when the container starts (orchestrator policy engine; egress `RateLimiter.configure_domain` in addon init)

Changing a domain or limit today means: **edit → redeploy → task restart**.

### 3.2 `reload_allowlist()` 

`PolicyEngine.reload_allowlist()` in `orchestrator/enterprise/policy_engine.py` can swap the in-memory allowlist without process restart, but **nothing in the API / admin path calls it**. Egress rate limits have no equivalent hot-reload path at all.

So: hot-reload was sketched for allowlist only; it is incomplete product surface, not a live ops capability.

### 3.3 Is “change without redeploy” something we want?

**Recommended stance for now:** keep deploy-time config as the default.

Reasons:

- Domain approval is a **policy / authorization** decision (who we are allowed to hit). That should be reviewable in git and tied to a deploy, not a silent Redis edit.
- Rate limits are safety-critical; a mistaken live raise can create real target 429s across the fleet.
- We’ve been tuning reactively, but that argues for **faster config iteration and less file drift** (see §4), not necessarily hot-reload in production.

**If we later want runtime changes**, prefer an explicit, auditable path (admin API + Redis + audit log) for *both* allowlist and rate limits, with egress and orchestrator reading the same store — not only wiring the orphan `reload_allowlist()` method. That is a separate project; not required to answer the throttling question.

---

## 4. Note 2 — Three hand-synced places → single source of truth

### 4.1 Current duplication (confirmed)

The same OEM domains effectively live in:

1. `infra/lib/config/allowed-domains.ts` → `ALLOWED_DOMAINS`
2. `infra/lib/config/domain-rate-limits.ts` → `DOMAIN_RATE_LIMITS`
3. `web-acquisition-platform/.env` (local/dev parity; both TS files say “keep in sync with `.env`”)

Failure modes you called out are real:

- Allow domain, forget rate entry → falls back to egress defaults (~1 rps / burst 3) → SPA selectors time out / flaky 430s
- Rate-limit domain, forget allow entry → policy blocks before useful work

### 4.2 Proposed improvement (aligned with your ask)

Collapse **per-domain policy** into one structure keyed by domain, for example:

```ts
// Conceptual — single source of truth
{
  "microcat-america.superservice.com": {
    allowed: true,                    // or implied by presence + wildcards
    requests_per_second: 5,
    burst: 60
  },
  "*.superservice.com": {
    allowed: true,
    requests_per_second: 5,
    burst: 60
  }
}
```

Deploy / local tooling would derive:

- Orchestrator `ALLOWED_DOMAINS`
- Egress `DOMAIN_RATE_LIMITS`
- Optional generated `.env` snippet for local orchestrator

**Goals (matching your Important note):**

- Keep the allowlist — it is a common-sense guardrail against accidentally hitting unauthorized sites
- Do **not** make it process-heavy: adding an approved site should be **one edit in one place**
- Reduce silent drift between allow and rate entries

This is additive hygiene; it does not change the egress-vs-action throttle split in §1.

---

## 5. Direct answers to your “where I could be wrong” prompts

| Hypothesis | Our take |
|---|---|
| Target cares about raw request rate → egress is right, clicks wrong for volume | **Agreed for volume / anti-429.** Clicks remain right for human-like pacing. |
| Fan-out stable enough that bucket is good-enough proxy | **Often yes if tuned from measured reqs/click.** Bursts of 40/60 are that proxy in practice, not “40 interactions.” |
| Instinct: click limit at action layer; egress coarse guardrail | **Agreed on roles.** Action layer already has ~5s spacing; egress stays the domain-wide request budget. We should not duplicate a second identical “primary” control without measurement. |

---

## 6. What we are *not* changing (for this thread)

- Not removing or demoting egress per-domain rate limiting
- Not treating burst 40/60 as a bug; they are SPA fan-out envelopes
- Not replacing egress with click-only limits
- Not making the allowlist optional in production — it stays a simple approved-domain check

## 7. Optional follow-ups (if the team wants them later)

1. Measure **billable requests per logical action** per OEM; document suggested `burst` / `rps` as `fanout × allowed interactions`
2. Clarify in runbooks: **430** = platform request budget; **action interval** = UI pacing; **531** = target already blocked us
3. Implement **single keyed domain policy** (§4) to eliminate allow/rate/`.env` drift
4. Only if ops demands it: auditable hot-reload for domain policy (broader than dead `reload_allowlist()`)

---

## 8. One-liner for the team

**Egress answers “how hard may we hit this domain (all HTTP)?”**  
**Orchestrator ~5s answers “how fast may we drive the next UI action?”**  
Both are intentional. High bursts absorb Microcat-style fan-out; they are not a claim that we allow 40 human clicks. Allowlist stays; making add-a-domain a single-source edit is the right config improvement.
