"""
Site-specific acquisition recipes for /api/discover.

When no recipe is requested, discovery_router uses universal link-following discovery.
Explicit recipe names route through run_acquisition_recipe() for tailored flows.
"""
from __future__ import annotations

from typing import Any

REGISTERED_RECIPES: frozenset[str] = frozenset({"partshotlines"})


def get_acquisition_recipe(seed_url: str, recipe: str | None) -> str | None:
    """
    Resolve a registered recipe name from an explicit request.

    Does not auto-select recipes from the seed URL — omit `recipe` to use universal discovery.
    """
    del seed_url  # reserved for future host-based routing
    if not recipe:
        return None
    name = recipe.strip().lower()
    return name if name in REGISTERED_RECIPES else None


async def run_acquisition_recipe(
    recipe: str,
    *,
    job_id: str,
    request: Any,
    ctx: Any,
    user_id: str,
    username: str,
) -> None:
    """
    Execute a site-specific discovery recipe.

    Currently registered recipes delegate to universal discovery until bespoke
    implementations are added.
    """
    del user_id, username  # reserved for audit hooks in specialized recipes

    if recipe not in REGISTERED_RECIPES:
        ctx.logger.warning(f"{job_id}: Unknown recipe '{recipe}', marking job failed")
        job = await ctx.job_store.get(job_id)
        if job:
            job.status = "failed"
            await ctx.job_store.update(job)
        owner_lock = getattr(ctx, "job_owner_lock", None)
        if owner_lock is not None:
            await owner_lock.release("discover", job_id)
        return

    ctx.logger.info(f"{job_id}: Running recipe '{recipe}' (universal discovery fallback)")

    from orchestrator.routers.discovery_router import _run_universal_discovery

    await _run_universal_discovery(
        job_id=job_id,
        seed_url=str(request.seed_url),
        request=request,
        ctx=ctx,
    )
