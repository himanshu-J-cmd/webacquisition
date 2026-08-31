# Action HTML content cache (`cache_context`)

## Purpose

Framework L1 stores **entire scrape HTML as-is** (plus `action_results`) keyed by an opaque OEM `cache_context`. Client checkpoints / metadata files are unchanged.

Storage layout (S3 or local):

```
{oem}/{cache_period}/{make}/{model}/{year}/{engine}/{group}/{path…}/{node_id}_{step_id}.json
```

Example (dev bucket):

```
s3://web-acquisition-platform-dev-l1-cache/kia/jul-2026/Kia/CARNIVAL(KA4)/2022/G 3.5 GDI LAMBDA III/SHOP/Engine/Fuel/Injector/S_1234_visit.json
```

Each `.json` object contains plaintext HTML in the `html` field plus `fetched_at`, `source_url`, and `action_results`.

## Encryption (two layers — only one applies to L1)

| Layer | L1 snapshot cache | Notes |
|---|---|---|
| **App envelope encryption** (`StorageSecurity`, `_encrypted_cache` JSON) | **Off** | `APP_ENVELOPE_ENCRYPTION_ENABLED=false` in ECS; L1 is constructed without `storage_security` |
| **S3 bucket encryption (at rest)** | **SSE-S3 (AES256)** | L1 bucket uses `S3_MANAGED` in CDK — readable with `s3:GetObject` only (no CMK decrypt) |
| L2 enrich cache | SSE-KMS bucket + optional app envelope | Unchanged |

Do not enable app envelope encryption for L1 — that wraps the JSON payload and makes content opaque in the console even when path keys are correct.

## S3 buckets (CDK)

| Environment | L1 bucket |
|---|---|
| **dev** | `web-acquisition-platform-dev-l1-cache` |
| **prod** | `web-acquisition-platform-prod-l1-cache` |

ECS orchestrator receives `S3_L1_BUCKET` from CDK automatically (`CACHE_BACKEND=s3`). No access keys in cloud — IAM task role.

## Request fields

```json
{
  "url": "https://…",
  "formats": ["html"],
  "cache_mode": "normal",
  "cache_context": {
    "oem": "kia",
    "cache_period": "jul-2026",
    "make": "Kia",
    "model": "CARNIVAL(KA4)",
    "year": "2022",
    "engine": "G 3.5 GDI LAMBDA III",
    "group": "SHOP",
    "step_id": "visit",
    "path": ["Engine", "Fuel", "Injector"],
    "node_id": "S_1234"
  },
  "cache_ttl_seconds": null,
  "actions": [ … ]
}
```

| Field | Behavior |
|---|---|
| `cache_context` | When set, L1 key = readable path from context (action scripts ignored). Isolates subcategory loops with identical selectors. |
| `cache_period` | Month-year folder, e.g. `jul-2026` (no day). Auto-filled from UTC if omitted. |
| `path` | TOC tree segments only (e.g. `Engine/Fuel/Injector`). Vehicle identity belongs in `make`/`model`/`year`/`engine`/`group` — duplicates in `path` are ignored. |
| omit `cache_context` | Legacy key = sha256(`url + params + action_hash`) |
| `cache_ttl_seconds` | Optional per-request TTL; default **90 days** (`L1_CACHE_TTL_SECONDS`) |
| L1 encryption | **Always off** — plaintext HTML on disk/S3 |

## Flow (`cache_mode=normal`)

1. Lookup L1 by key  
2. Hit on a **live session action** scrape (`session_id` + `actions` + `skip_navigation`) → **ignored** (browser still runs; HTML is rewritten to L1). This keeps SPA tree/nav in sync while still archiving every step.  
3. Hit otherwise → return cached document (no browser)  
4. Miss → run session/actions → store full HTML + `action_results` + `fetched_at`

| Mode | Read L1 | Write L1 | Notes |
|---|---|---|---|
| `normal` | yes* | yes | *Live session actions use write-through (see above) |
| `write_only` | no | yes | Always live; always archive |
| `cache_only` | yes (required) | no | Replay without browser |
| `skip_all` / `skip_l1` | no | no | Login / JS inject only |

## Kia client

- Category nav, fetch-engines, tree visit, leaf/panel → `cache_mode: normal` + `cache_context` (everything archived)  
- Login / JS bootstrap / nav probes → `skip_all` (must mutate live tab; not content)  
- Disk checkpoint (`done_paths`, metadata) unchanged  

## Verify path keys (after deploy)

1. CloudWatch orchestrator logs should show `L1 cache SET ... key=kia/jul-2026/...` (not 64-char hex).
2. A `cache_only` miss should reference the same path prefix, e.g.  
   `Cache miss ... for key: kia/jul-2026/Kia/.../node_visit.json`
3. S3 console: filter prefix `kia/` on `web-acquisition-platform-dev-l1-cache`.

If misses still show hex hashes, the running ECS task image predates `shared/cache_keys.py` path logic — redeploy **both** platform-api and orchestrator from the same commit.

## Config

**Cloud (ECS):** set by CDK — `APP_ENVELOPE_ENCRYPTION_ENABLED=false`, L1 bucket SSE-S3. No manual bucket config.

**Local / docker with dev S3:**

```
CACHE_BACKEND=s3
S3_L1_BUCKET=web-acquisition-platform-dev-l1-cache
AWS_REGION=us-east-1
AWS_ACCESS_KEY_ID=...      # SSO — all three required locally
AWS_SECRET_ACCESS_KEY=...
AWS_SESSION_TOKEN=...
L1_CACHE_TTL_SECONDS=7776000
```

**Local disk only:**

```
CACHE_BACKEND=local_fs
CACHE_LOCAL_DIR=./cache
```

L1 HTML cache encryption is not configurable (always plaintext).
