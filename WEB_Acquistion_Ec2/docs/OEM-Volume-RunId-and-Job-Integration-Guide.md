# OEM Integration Guide: Volume Layout, `run_id`, and Split Jobs

This is a copy of the LD Service Kia reference guide for platform/docs readers.

**Canonical location (OEM repo):**  
`LD_Service/ld-service-web-data-acquisition/resources/notebooks/kia_OEM/OEM-Volume-RunId-and-Job-Integration-Guide.md`

**Kia source:**  
`resources/notebooks/kia_OEM` — `helpers/kia_config.py`, `helpers/kia_si_paths.py`, `resources/jobs/kia_extraction.yml`, `resources/jobs/kia_landing.yml`

Platform HTTP integration (`/scrape`, sessions, 429/410) remains in the OEM client’s `deployed-platform-oem-integration.md` and this repo’s `docs/Client-Integration-Guide.md`.

---

The sections below match the Kia guide.

## 1. Why two jobs (not one pipeline)

Web scrape is long-running, session-bound, and can fail overnight (`410` acquisition window). Table load is Spark/SQL and should not re-open a browser.

| Job | Databricks name (Kia) | Writes | Reads |
|-----|------------------------|--------|--------|
| **Extraction** | `ld_service_kia_extraction_dab_job` | UC volume files (`index.html`, images, `progress.json`) | OEM site via web-acquisition API |
| **Landing** | `ld_service_kia_landing_pipeline_dab_job` | Prebronze + bronze tables, DQ | Same volume + same `run_id` |

**Rule:** extraction must finish (or at least produce complete `progress.json` for the vehicles you care about) before you run landing for that `run_id`. Do not chain extraction → landing in one job if scrape can run for many hours; keep them separate so landing can be re-run without scraping again.

Kia still has `kia_pipeline.yml` (scrape then volumes→prebronze in one DAG). Prefer the **split** jobs for new OEMs.

```
YMME queue JSON
       │
       ▼
┌──────────────────┐     UC volume      ┌─────────────────────────┐
│ Extraction job   │ ───────────────►   │ Landing job             │
│ kia_vehicle_     │  acquire/{run_id}  │ volumes_to_prebronze    │
│ pipeline.py      │                    │ → DQ prebronze          │
│ (no bronze)      │                    │ → bronze + DQ           │
└──────────────────┘                    └─────────────────────────┘
```

---

## 2. Unity Catalog volume

One volume per OEM under the landing schema.

| Piece | Kia example | Other OEM |
|-------|-------------|-----------|
| Catalog | `ld_services_content_dev` | `${var.ld_services_catalog_name}` |
| Schema | `landing_source` | `${var.ld_services_landing_schema_name}` |
| Volume | `kia_services` | `{oem}_services` |
| Mount | `/Volumes/ld_services_content_dev/landing_source/kia_services` | `/Volumes/{catalog}/{schema}/{volume}` |

Kia code: `DATABRICKS_VOLUME_UC` in `helpers/kia_config.py`, overridable with `KIA_SI_DATABRICKS_VOLUME` or job `--volume`.

---

## 3. Volume folder structure

Prefix the OEM’s existing folders with **`acquire/{run_id}/`**. Do not write content at the volume root.

```text
{volume}/
  acquire/
    {run_id}/
      {oem}/
        {model}/
          {year}/
            {engine}/          # omit if the OEM has no engine split
              {section}/       # SHOP, DTC, TSB, …
                progress.json
                …
                index.html
```

| Segment | Meaning |
|---------|---------|
| `acquire` | All web-scraped files |
| `{run_id}` | Campaign folder (job parameter) |
| `{oem}/{model}/{year}/…` | Same OEM tree as today |

**Kia example** (`run_id=kia_Run_id_aug_2026`):

```text
/Volumes/ld_services_content_dev/landing_source/kia_services/
  acquire/
    kia_Run_id_aug_2026/
      kia/
        FORTE(BDm)/
          2024/
            G 1.6 T-GDI GAMMA/
              SHOP/
                progress.json
                General-Information/
                  .../index.html
```

### 3.2 Run-to-run overlay

| Situation | Behavior |
|-----------|----------|
| **Same `run_id`** | Overlay + auto-resume via `progress.json` |
| **New `run_id`** | New tree; previous run left intact |

---

## 4. `run_id` implementation

`run_id` is a **campaign folder name**, not a Databricks job-run UUID.

- Job parameter `run_id` → env `{OEM}_RUN_ID` (Kia: `KIA_RUN_ID`)
- Applied **before** path helpers so output is `{volume}/acquire/{run_id}`
- Sanitized for the filesystem; empty → OEM default (`kia_Run_id_aug_2026`)
- Extraction and landing **must use the identical string**

Kia helpers: `sanitize_run_id`, `resolve_run_id`, `append_acquire_run` in `kia_config.py`. CLI maps `--run-id` in `kia_vehicle_pipeline.py`.

---

## 5. Job 1 — Extraction (load to volume)

**File:** `resources/jobs/kia_extraction.yml`  
**Entry:** `kia_vehicle_pipeline.py`

Scrapes YMME queue → volume. No prebronze/bronze/DQ. `max_retries: 0` (do not retry across overnight `410`).

## 6. Job 2 — Landing (volume → tables)

**File:** `resources/jobs/kia_landing.yml`  
**First task:** `volumes_to_prebronze_tables.ipynb`

Reads `acquire/{run_id}/` → prebronze → DQ → bronze. Does not call `/scrape`.

## 7. New OEM checklist

- [ ] `{volume}/acquire/{run_id}/{oem_slug}/{model}/{year}/...`
- [ ] `--run-id` / `--volume` on extraction before path resolution
- [ ] Two DAB jobs: extraction vs landing
- [ ] Same `run_id` on both
- [ ] Bundle vars: `{oem}_run_id`, `{oem}_services_volume_name`
- [ ] `progress.json` for resume
- [ ] Do not copy Mazda-style single job + `data/` debug roots for new work

Full copy-paste map, operator runbook, and file index: see the canonical Kia markdown in the LD Service repo.
