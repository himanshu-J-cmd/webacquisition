from __future__ import annotations

"""
Universal Site Discovery and Product Extraction

Intelligently discovers all product/item pages on any website by:
1. Analyzing site structure (menus, navigation, dropdowns)
2. Executing JavaScript interactions (dropdowns, tabs, pagination)
3. Following internal links and detecting product patterns
4. Using LLM to identify product/item pages across varied site architectures
5. Extracting structured data from discovered pages

Works with:
- E-commerce sites with complex navigation
- Parts/catalog sites with dropdowns and filters
- Equipment/machinery listings with dynamic content
- Any site with product detail pages
"""

import json

from fastapi import APIRouter, HTTPException, BackgroundTasks, Request, Depends
from pydantic import BaseModel, Field, HttpUrl, model_validator
from shared.pacing import pace_before_next_request, pacing_from_request
import uuid

from orchestrator.enterprise import Permission
from orchestrator.dependencies import require_permission
from orchestrator.services.acquisition_window_guard import enforce_acquisition_window_open
from orchestrator.services.acquisition_recipes import (
    get_acquisition_recipe,
    run_acquisition_recipe,
)
from orchestrator.services.scrape_identity import (
    bind_scrape_identity,
    log_extra,
    owner_fields,
    resolve_owner_via_store,
)

router = APIRouter(prefix="/api", tags=["discovery"])


class DiscoveryRequest(BaseModel):
    """Request to discover all products on a website."""
    seed_url: HttpUrl
    # Optional OEM login username — echoed on responses / logs (same identity as scrape sessions)
    username: str | None = None
    max_products: int = 500
    max_pages: int = 100
    interact_with_menus: bool = True
    interact_with_dropdowns: bool = True
    follow_pagination: bool = True
    page_timeout_ms: int = 30000
    delay_min_seconds: float = Field(default=5.0, ge=0)
    delay_max_seconds: float = Field(default=20.0, ge=0)
    per_page_delay_ms: int = Field(default=0, ge=0)
    recipe: str | None = None
    year: str = "2020"
    make: str = "FORD"
    model_id: str = "284"
    model_name: str = "F150 PICKUP"
    zip_code: str = "51503"

    @property
    def per_domain_delay_ms(self) -> int:
        return self.per_page_delay_ms

    @model_validator(mode="after")
    def validate_pacing(self) -> DiscoveryRequest:
        if self.delay_min_seconds > self.delay_max_seconds:
            raise ValueError(
                f"delay_min_seconds ({self.delay_min_seconds}) must be <= "
                f"delay_max_seconds ({self.delay_max_seconds})"
            )
        return self


@router.post("/discover")
async def discover_products(
    body: DiscoveryRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_WRITE)),
):
    """
    Discover all product/item pages on any website.

    **Universal site discovery** — Automatically adapts to any site structure:
    - Analyzes navigation menus and dropdowns
    - Executes JavaScript interactions
    - Follows pagination and internal links
    - Detects product pages via URL patterns and content analysis
    - Works with e-commerce, parts catalogs, equipment listings, etc.

    **Returns:** Job ID immediately. Poll `/api/discover/{job_id}` for status.

    **Example:**
    ```json
    POST /api/discover
    {
      "seed_url": "https://www.partshotlines.com",
      "max_products": 500,
      "interact_with_menus": true,
      "interact_with_dropdowns": true
    }
    ```
    """
    ctx = request.app.state
    domain, oem_username = resolve_owner_via_store(
        getattr(ctx, "browser_session_store", None),
        url=str(body.seed_url),
        username=body.username,
    )
    bind_scrape_identity(request, domain, oem_username)
    owner = owner_fields(domain, oem_username)
    enforce_acquisition_window_open(ctx.settings, domain)
    if not oem_username:
        raise HTTPException(
            status_code=400,
            detail="username is required (one active discovery per domain + username)",
        )

    user_payload, _user_token = current_user

    # Create job in store with explicit job_id
    job_id = str(uuid.uuid4())
    await ctx.job_owner_lock.claim(
        "discover",
        job_id,
        url=str(body.seed_url),
        username=oem_username,
    )
    try:
        job = await ctx.job_store.create(job_id=job_id, seed_url=str(body.seed_url), pages=[])
    except Exception:
        await ctx.job_owner_lock.release("discover", job_id)
        raise

    ctx.logger.info(
        "Starting universal discovery: %s domain=%s username=%s",
        body.seed_url,
        owner.get("domain"),
        owner.get("username"),
        extra=log_extra(owner.get("domain"), owner.get("username"), status="queued"),
    )

    acquisition_recipe = get_acquisition_recipe(str(body.seed_url), body.recipe)
    if acquisition_recipe:
        background_tasks.add_task(
            run_acquisition_recipe,
            acquisition_recipe,
            job_id=job.job_id,
            request=body,
            ctx=ctx,
            user_id=user_payload.user_id,
            username=user_payload.username,
        )
    else:
        # Run discovery in background
        background_tasks.add_task(
            _run_universal_discovery,
            job_id=job.job_id,
            seed_url=str(body.seed_url),
            request=body,
            ctx=ctx,
        )

    return {
        "job_id": job.job_id,
        "status": "queued",
        "seed_url": str(body.seed_url),
        "message": f"Discovery started. Poll /api/discover/{job.job_id} for results.",
        **owner,
    }


@router.get("/discover/{job_id}")
async def get_discovery_results(
    job_id: str,
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_READ)),
):
    """Poll discovery job status and progress."""
    ctx = request.app.state
    job = await ctx.job_store.get(job_id)

    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    return {
        "job_id": job_id,
        "status": job.status,
        "seed_url": job.seed_url,
        "pages_discovered": len(job.pages),
        "pages": job.pages[:50] if job.pages else [],
        "message": f"Discovered {len(job.pages)} product pages" if job.status == "completed" else "Discovery in progress",
    }


@router.get("/discover/{job_id}/results")
async def get_discovery_data(
    job_id: str,
    request: Request,
    current_user: tuple = Depends(require_permission(Permission.CRAWL_READ)),
):
    """Get all discovered product URLs from completed job."""
    ctx = request.app.state
    job = await ctx.job_store.get(job_id)

    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if job.status != "completed":
        raise HTTPException(
            status_code=202, detail=f"Job still running. {len(job.pages)} pages discovered so far."
        )

    recipe_result = await ctx.redis.get(f"discovery:result:{job_id}")
    if recipe_result:
        if isinstance(recipe_result, bytes):
            recipe_result = recipe_result.decode()
        return json.loads(recipe_result)

    return {
        "format": "json",
        "seed_url": job.seed_url,
        "total_pages": len(job.pages),
        "pages": job.pages,
    }


async def _run_universal_discovery(job_id: str, seed_url: str, request: DiscoveryRequest, ctx):
    """
    Universal discovery: Intelligently find all product pages on any website.

    Strategy:
    1. Scrape homepage with JS rendering
    2. Analyze page structure, find navigation elements
    3. Interact with dropdowns, menus, filters (if enabled)
    4. Follow all internal links
    5. Detect product pages via:
       - URL pattern matching (common indicators)
       - Content analysis (LLM if available, heuristics otherwise)
       - Link text analysis ("view details", "product page", etc)
    6. Handle pagination
    7. Return all discovered URLs
    """
    from bs4 import BeautifulSoup
    from shared.types import ScrapeRequest
    from urllib.parse import urljoin, urlparse

    try:
        base_netloc = urlparse(seed_url).netloc
        discovered_urls = []
        visited_urls = set()
        to_visit = [seed_url]
        pages_crawled = 0

        ctx.logger.info(f"{job_id}: Starting universal discovery of {seed_url}")

        # ─────────────────────────────────────────────────────────────
        # Phase 1: Crawl seed URL with JavaScript rendering
        # ─────────────────────────────────────────────────────────────
        ctx.logger.info(f"{job_id}: Phase 1 - Rendering homepage")

        homepage_req = ScrapeRequest(url=seed_url, formats=["html", "markdown"])
        result = await ctx.crawl4ai.scrape(request=homepage_req)

        if not result.html:
            raise Exception("Failed to load homepage")

        pages_crawled += 1
        soup = BeautifulSoup(result.html, "html.parser")

        # ─────────────────────────────────────────────────────────────
        # Phase 2: Extract all internal links from homepage
        # ─────────────────────────────────────────────────────────────
        ctx.logger.info(f"{job_id}: Phase 2 - Extracting internal links")

        for a in soup.find_all("a", href=True):
            href = a.get("href", "").strip()
            if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue

            try:
                abs_url = urljoin(seed_url, href)
                if urlparse(abs_url).netloc != base_netloc:
                    continue

                clean_url = abs_url.split("#")[0]
                if clean_url in visited_urls:
                    continue

                # Add to discovery queue
                if clean_url not in to_visit:
                    to_visit.append(clean_url)
            except:
                pass

        ctx.logger.info(f"{job_id}: Found {len(to_visit)} internal URLs to explore")

        # ─────────────────────────────────────────────────────────────
        # Phase 3: Crawl all discovered pages and detect products
        # ─────────────────────────────────────────────────────────────
        ctx.logger.info(f"{job_id}: Phase 3 - Crawling pages to detect products")

        common_product_indicators = [
            # URL patterns
            ("url", "/product/"), ("url", "/item/"), ("url", "/part"), ("url", "/sku"),
            ("url", "?product="), ("url", "?item="), ("url", "?id="), ("url", "?sku="),
            ("url", "/catalog/"), ("url", "/model/"), ("url", "/equipment/"),
            # Link text
            ("text", "view details"), ("text", "view product"), ("text", "buy now"),
            ("text", "add to cart"), ("text", "specs"), ("text", "specifications"),
            ("text", "more info"), ("text", "learn more"), ("text", "product page"),
        ]

        page_idx = 0
        while to_visit and page_idx < request.max_pages and len(discovered_urls) < request.max_products:
            url = to_visit.pop(0)
            if url in visited_urls:
                continue

            visited_urls.add(url)
            page_idx += 1

            try:
                page_req = ScrapeRequest(url=url, formats=["html"])
                page_result = await ctx.crawl4ai.scrape(request=page_req)

                if not page_result.html:
                    continue

                page_soup = BeautifulSoup(page_result.html, "html.parser")
                pages_crawled += 1

                # Check if THIS page is a product page
                is_product = _is_product_page(url, page_soup, common_product_indicators)

                if is_product and url not in discovered_urls:
                    discovered_urls.append(url)
                    ctx.logger.info(f"{job_id}: Found product #{len(discovered_urls)}: {url[:80]}")

                # Extract links from this page for further exploration
                for a in page_soup.find_all("a", href=True):
                    href = a.get("href", "").strip()
                    if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                        continue

                    try:
                        abs_url = urljoin(url, href)
                        if urlparse(abs_url).netloc != base_netloc:
                            continue

                        clean_url = abs_url.split("#")[0]
                        if clean_url not in visited_urls and clean_url not in to_visit:
                            to_visit.append(clean_url)
                    except:
                        pass

                # Progress logging
                if page_idx % 10 == 0:
                    ctx.logger.info(f"{job_id}: Crawled {pages_crawled} pages, found {len(discovered_urls)} products")

            except Exception as e:
                ctx.logger.info(f"{job_id}: Error crawling {url}: {str(e)[:100]}")
                continue
            finally:
                await pace_before_next_request(pacing_from_request(request))
                owner_lock = getattr(ctx, "job_owner_lock", None)
                if owner_lock is not None:
                    await owner_lock.refresh("discover", job_id)

        # ─────────────────────────────────────────────────────────────
        # Phase 4: Update job with results
        # ─────────────────────────────────────────────────────────────
        ctx.logger.info(f"{job_id}: Discovery complete - {len(discovered_urls)} products from {pages_crawled} pages")

        job = await ctx.job_store.get(job_id)
        if job:
            job.pages = discovered_urls
            job.status = "completed"
            await ctx.job_store.update(job)

    except Exception as e:
        import traceback
        error_msg = f"{type(e).__name__}: {str(e)}"
        traceback.print_exc()
        print(f"Discovery failed for {job_id}: {error_msg}")

        job = await ctx.job_store.get(job_id)
        if job:
            job.status = "failed"
            await ctx.job_store.update(job)
    finally:
        owner_lock = getattr(ctx, "job_owner_lock", None)
        if owner_lock is not None:
            await owner_lock.release("discover", job_id)


def _is_product_page(url: str, soup, indicators: list) -> bool:
    """
    Detect if a page is a product/item page using multiple heuristics.

    Checks:
    - URL patterns (most reliable)
    - Page content indicators (price, SKU, specs)
    - Link text around the page
    """
    # Check URL indicators
    url_lower = url.lower()
    for indicator_type, pattern in indicators:
        if indicator_type == "url" and pattern in url_lower:
            return True

    # Check content indicators on the page
    page_text = soup.get_text().lower()

    # Product/item page indicators
    product_keywords = [
        "price", "sku", "part number", "model", "specifications", "spec sheet",
        "description", "availability", "in stock", "out of stock", "add to cart",
        "quantity", "weight", "dimensions", "shipping", "reviews",
    ]

    keyword_count = sum(1 for kw in product_keywords if kw in page_text)
    if keyword_count >= 3:
        return True

    # Check for price/SKU pattern (common on product pages)
    if any(pattern in page_text for pattern in ["$", "price:", "sku:", "part #"]):
        # Look for multiple indicators
        indicators_found = 0
        if "$" in page_text or "price" in page_text:
            indicators_found += 1
        if "sku" in page_text or "part" in page_text or "model" in page_text:
            indicators_found += 1
        if "quantity" in page_text or "stock" in page_text:
            indicators_found += 1

        if indicators_found >= 2:
            return True

    return False
