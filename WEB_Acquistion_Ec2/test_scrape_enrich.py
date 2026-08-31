"""
Scrape endpoint test
  1. POST /auth/token  → obtain JWT
  2. POST /scrape      → inspect markdown & html output quality
"""
import json
import urllib.request
import urllib.error

# ── Config ────────────────────────────────────────────────────────────────────
BASE_URL    = "http://localhost:8000"
USERNAME    = "operator"
PASSWORD    = "password"

TARGET_URL  = "https://nissan.oempartsonline.com/oem-parts/nissan-seat-back-assembly-886503yu2a"

# How many chars to print in terminal (0 = full output)
PREVIEW_CHARS = 3000

_TOKEN: str = ""


# ── Auth ──────────────────────────────────────────────────────────────────────

def _authenticate() -> None:
    global _TOKEN
    print(f"\n{'='*60}")
    print("AUTH — obtaining JWT token")
    print(f"  url  : {BASE_URL}/auth/token")
    print(f"  user : {USERNAME}")
    print("="*60)

    payload = json.dumps({"username": USERNAME, "password": PASSWORD}).encode()
    req = urllib.request.Request(
        f"{BASE_URL}/auth/token",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Auth failed — HTTP {e.code}: {e.read().decode()[:300]}")

    _TOKEN = body["access_token"]
    print(f"  token: {_TOKEN[:30]}…")


def _headers() -> dict:
    return {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {_TOKEN}",
    }


# ── HTTP helper ───────────────────────────────────────────────────────────────

def _post(path: str, payload: dict, timeout: int = 120) -> dict:
    data = json.dumps(payload).encode()
    req  = urllib.request.Request(
        f"{BASE_URL}{path}", data=data, headers=_headers(), method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def _preview(text: str, label: str) -> None:
    if not text:
        print(f"\n  [{label}] — EMPTY")
        return
    total = len(text)
    shown = text[:PREVIEW_CHARS] if PREVIEW_CHARS > 0 else text
    truncated = PREVIEW_CHARS > 0 and total > PREVIEW_CHARS
    print(f"\n{'='*60}")
    print(f"  {label}  ({total} chars){' — truncated to ' + str(PREVIEW_CHARS) if truncated else ''}")
    print("="*60)
    print(shown)
    if truncated:
        print(f"\n  … [{total - PREVIEW_CHARS} more chars — see saved file]")


# ── Scrape test ───────────────────────────────────────────────────────────────

def test_scrape(url: str) -> None:
    print(f"\n{'='*60}")
    print("SCRAPE TEST")
    print(f"  url : {url}")
    print("="*60)

    payload = {
        "url":        url,
        "formats":    ["markdown", "html"],
        "cache_mode": "skip_all",
        "timeout_ms": 60000,
    }
    resp = _post("/scrape", payload, timeout=120)
    doc  = resp.get("document", {})

    markdown = doc.get("markdown") or ""
    html     = doc.get("html") or doc.get("raw_html") or ""

    print(f"\n  status   : {resp.get('status')}")
    print(f"  cached   : {doc.get('cached')}")
    print(f"  markdown : {len(markdown)} chars")
    print(f"  html     : {len(html)} chars")

    # Print previews so we can see quality
    _preview(markdown, "MARKDOWN OUTPUT")
    _preview(html,     "HTML OUTPUT")

    # Save full content to files for proper inspection
    if markdown:
        with open("scraped_output.md", "w", encoding="utf-8") as f:
            f.write(markdown)
        print("\n  Full markdown → scraped_output.md")

    if html:
        with open("scraped_output.html", "w", encoding="utf-8") as f:
            f.write(html)
        print("  Full HTML     → scraped_output.html")

    if not markdown and not html:
        raise RuntimeError("Scrape returned no content — check service logs")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print(f"Target URL    : {TARGET_URL}")
    print(f"Preview chars : {PREVIEW_CHARS}  (change PREVIEW_CHARS to 0 for full output)")

    _authenticate()

    try:
        test_scrape(TARGET_URL)
    except urllib.error.HTTPError as e:
        print(f"\nScrape failed — HTTP {e.code}: {e.read().decode()[:300]}")
        raise SystemExit(1)

    print(f"\n{'='*60}")
    print("Done.")
    print("="*60)


if __name__ == "__main__":
    main()
