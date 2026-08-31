from fastapi import APIRouter, Request, HTTPException

from shared.domain_block import release_domain_block

router = APIRouter(prefix="/admin", tags=["admin"])


@router.delete("/locks/{domain}", status_code=204)
async def force_release_lock(domain: str, request: Request):
    ctx = request.app.state
    crawl_released = await ctx.domain_lock.force_release(domain)
    block_released = await release_domain_block(ctx.redis, domain)
    if not crawl_released and not block_released:
        raise HTTPException(status_code=404, detail=f"No lock or block found for domain: {domain}")
