import bcrypt
import hashlib
import json
import os
from pydantic import BaseModel
from fastapi import APIRouter, Request, HTTPException, Header
from typing import Optional

from orchestrator.enterprise import AuthEngine, Role

router = APIRouter(prefix="/auth", tags=["auth"])


class TokenRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class RevokeRequest(BaseModel):
    token: str


async def _hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode(), salt).decode()


async def _verify_password(password: str, hashed: str) -> bool:
    """Verify password against bcrypt or legacy SHA-256 hash. Returns True if valid."""
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except (ValueError, TypeError):
        # Hash is not bcrypt (invalid salt or format). Try legacy SHA-256.
        legacy_hash = hashlib.sha256(password.encode()).hexdigest()
        return legacy_hash == hashed


async def _validate_credentials(ctx, username: str, password: str) -> tuple[str, Role]:
    """Validate credentials against hardcoded/env users. Migrate legacy SHA-256 to bcrypt."""
    stored_hash = await ctx.redis.get(f"user:password:{username}")
    if not stored_hash:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    stored_hash_str = stored_hash.decode() if isinstance(stored_hash, bytes) else stored_hash
    if not await _verify_password(password, stored_hash_str):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    await ctx.auth_engine.reset_failed_attempts(username)

    # Migration: if hash is legacy SHA-256 (64 hex chars, not bcrypt $2b$ format), rewrite it
    if not stored_hash_str.startswith("$2b$") and len(stored_hash_str) == 64:
        new_hash = await _hash_password(password)
        await ctx.redis.set(f"user:password:{username}", new_hash, ex=86400*365)

    role_str = await ctx.redis.get(f"user:role:{username}")
    if not role_str:
        raise HTTPException(status_code=500, detail="User misconfigured")

    return username, Role(role_str.decode() if isinstance(role_str, bytes) else role_str)


async def _bootstrap_users(ctx):
    """Bootstrap default users from env without overwriting existing credentials."""
    settings = getattr(ctx, "settings", None)
    operator_pwd = getattr(settings, "operator_password", None) or os.getenv("OPERATOR_PASSWORD", "password")
    admin_pwd = getattr(settings, "admin_password", None) or os.getenv("ADMIN_PASSWORD", "admin-password")

    for username, password, role in [
        ("operator", operator_pwd, Role.OPERATOR),
        ("admin", admin_pwd, Role.ADMIN),
    ]:
        password_key = f"user:password:{username}"
        role_key = f"user:role:{username}"

        if not await ctx.redis.get(password_key):
            hashed = await _hash_password(password)
            await ctx.redis.set(password_key, hashed, ex=86400*365)

        if not await ctx.redis.get(role_key):
            await ctx.redis.set(role_key, role.value, ex=86400*365)


@router.post("/token", response_model=TokenResponse)
async def create_token(body: TokenRequest, request: Request) -> TokenResponse:
    ctx = request.app.state

    if await ctx.auth_engine.is_auth_blocked(body.username):
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again later.")
    if not await ctx.auth_engine.reserve_auth_attempt(body.username):
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again later.")

    # Bootstrap users if needed
    await _bootstrap_users(ctx)

    # Validate
    user_id, role = await _validate_credentials(ctx, body.username, body.password)

    # Create tokens
    access_token, refresh_token = await ctx.auth_engine.create_tokens(
        user_id=user_id,
        username=body.username,
        role=role,
    )

    # Store user info in Redis for refresh token validation (JSON with username and role)
    user_info = json.dumps({"username": body.username, "role": role.value})
    await ctx.redis.set(f"user:{user_id}", user_info, ex=86400*7)

    # Log
    await ctx.audit_logger.log_user_action(
        action="login",
        user_id=user_id,
        username=body.username,
        resource="/auth/token",
        result="success",
    )

    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(body: RefreshRequest, request: Request) -> TokenResponse:
    ctx = request.app.state
    try:
        access_token, refresh_token = await ctx.auth_engine.refresh_token(body.refresh_token)
    except Exception as e:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/revoke")
async def revoke_token(
    authorization: str = Header(None),
    request: Request = None,
):
    ctx = request.app.state

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")

    token = authorization.removeprefix("Bearer ")
    try:
        await ctx.auth_engine.revoke_token(token)
    except Exception:
        raise HTTPException(status_code=400, detail="Failed to revoke token")

    return {"revoked": True}
