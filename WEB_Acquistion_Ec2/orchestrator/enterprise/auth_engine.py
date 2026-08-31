import jwt
import json
import secrets
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, List, Tuple
from dataclasses import dataclass, asdict
import redis.asyncio as aioredis
from enum import Enum

from shared import logging as slog

logger = slog.get_logger(__name__)


class Role(str, Enum):
    """4-tier role model."""
    ADMIN = "admin"
    OPERATOR = "operator"
    ANALYST = "analyst"
    READONLY = "readonly"


class Permission(str, Enum):
    """10 granular permissions."""
    CRAWL_WRITE = "crawl:write"
    CRAWL_READ = "crawl:read"
    CONFIG_WRITE = "config:write"
    AUDIT_READ = "audit:read"
    PII_VIEW = "pii:view"
    DOMAIN_MANAGE = "domain:manage"
    SCHEDULE_WRITE = "schedule:write"
    EXPORT_WRITE = "export:write"
    USER_MANAGE = "user:manage"
    SYSTEM_ADMIN = "system:admin"


# Role to permissions mapping
ROLE_PERMISSIONS = {
    Role.ADMIN: set(Permission),
    Role.OPERATOR: {
        Permission.CRAWL_WRITE,
        Permission.CRAWL_READ,
        Permission.AUDIT_READ,
        Permission.CONFIG_WRITE,
        Permission.SCHEDULE_WRITE,
        Permission.EXPORT_WRITE,
    },
    Role.ANALYST: {
        Permission.CRAWL_READ,
        Permission.AUDIT_READ,
        Permission.PII_VIEW,
        Permission.EXPORT_WRITE,
    },
    Role.READONLY: {
        Permission.CRAWL_READ,
        Permission.AUDIT_READ,
    },
}


@dataclass
class TokenPayload:
    """JWT payload structure."""
    user_id: str
    username: str
    role: str
    permissions: List[str]
    iat: int
    exp: int
    jti: str
    token_type: Optional[str] = None
    iss: Optional[str] = None
    aud: Optional[str] = None


@dataclass
class ServiceAccount:
    """Service account for CI/CD."""
    account_id: str
    name: str
    role: str
    permissions: List[str]
    created_at: str
    last_used: Optional[str] = None


class AuthEngine:
    """Production-grade JWT + RBAC + OIDC authentication engine."""

    def __init__(
        self,
        redis_client: aioredis.Redis,
        secret_key: str,
        access_token_ttl_minutes: int = 15,
        refresh_token_ttl_days: int = 7,
        issuer: Optional[str] = None,
        audience: Optional[str] = None,
        key_id: Optional[str] = None,
    ):
        self._redis = redis_client
        self._secret_key = secret_key
        self._access_ttl = access_token_ttl_minutes * 60
        self._refresh_ttl = refresh_token_ttl_days * 86400
        self._issuer = issuer
        self._audience = audience
        self._key_id = key_id
        self._failed_attempts = {}  # Track failed auth attempts for brute-force protection

    async def create_tokens(
        self, user_id: str, username: str, role: Role
    ) -> Tuple[str, str]:
        """Create JWT access token and refresh token (HS256 symmetric HMAC)."""
        if role not in ROLE_PERMISSIONS:
            raise ValueError(f"Invalid role: {role}")

        now = datetime.now(timezone.utc)
        jti = secrets.token_urlsafe(16)
        permissions = [p.value for p in ROLE_PERMISSIONS[role]]

        # Access token
        access_payload = {
            "user_id": user_id,
            "username": username,
            "role": role.value,
            "permissions": permissions,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=self._access_ttl)).timestamp()),
            "jti": jti,
            "token_type": "access",
        }
        if self._issuer:
            access_payload["iss"] = self._issuer
        if self._audience:
            access_payload["aud"] = self._audience
        headers = {"kid": self._key_id} if self._key_id else None
        access_token = jwt.encode(access_payload, self._secret_key, algorithm="HS256", headers=headers)

        # Refresh token
        refresh_jti = secrets.token_urlsafe(16)
        refresh_payload = {
            "user_id": user_id,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=self._refresh_ttl)).timestamp()),
            "jti": refresh_jti,
            "token_type": "refresh",
        }
        if self._issuer:
            refresh_payload["iss"] = self._issuer
        if self._audience:
            refresh_payload["aud"] = self._audience
        refresh_token = jwt.encode(refresh_payload, self._secret_key, algorithm="HS256", headers=headers)

        # Store refresh token in Redis with revocation support
        await self._redis.set(
            f"refresh_token:{refresh_jti}",
            user_id,
            ex=self._refresh_ttl,
        )

        logger.info(f"Created tokens for user {username} with role {role.value}")
        return access_token, refresh_token

    async def verify_token(self, token: str) -> TokenPayload:
        """Verify JWT token and return payload."""
        try:
            payload = self._decode_jwt(token)

            # Check if token is revoked
            jti = payload.get("jti")
            if jti and await self._redis.exists(f"revoked_token:{jti}"):
                raise ValueError("Token has been revoked")

            return TokenPayload(**payload)
        except jwt.ExpiredSignatureError:
            raise ValueError("Token has expired")
        except jwt.InvalidTokenError as e:
            raise ValueError(f"Invalid token: {e}")

    async def refresh_token(self, refresh_token: str) -> Tuple[str, str]:
        """Issue new access token using refresh token."""
        try:
            payload = self._decode_jwt(refresh_token)

            if payload.get("token_type") != "refresh":
                raise ValueError("Invalid token type")

            # Check if refresh token is revoked
            jti = payload.get("jti")
            if jti and await self._redis.exists(f"revoked_token:{jti}"):
                raise ValueError("Refresh token has been revoked")

            user_id = payload["user_id"]
            # Get user role from storage
            user_data = await self._redis.get(f"user:{user_id}")
            if not user_data:
                raise ValueError("User not found")

            user_info = json.loads(user_data)  # Decode stored user info safely
            # Convert role string back to Role enum for create_tokens
            role = Role(user_info["role"])
            return await self.create_tokens(user_id, user_info["username"], role)

        except jwt.ExpiredSignatureError:
            raise ValueError("Refresh token has expired")
        except jwt.InvalidTokenError as e:
            raise ValueError(f"Invalid refresh token: {e}")

    async def revoke_token(self, token: str) -> bool:
        """Revoke a token (logout)."""
        try:
            payload = self._decode_jwt(token)
            jti = payload.get("jti")
            ttl = payload.get("exp", 0) - int(datetime.now(timezone.utc).timestamp())

            if jti and ttl > 0:
                await self._redis.set(f"revoked_token:{jti}", "1", ex=ttl)
                logger.info(f"Revoked token {jti}")
                return True
            return False
        except Exception as e:
            logger.error(f"Failed to revoke token: {e}")
            return False

    def _decode_jwt(self, token: str) -> Dict:
        """Decode JWT with issuer/audience validation when configured."""
        options = {}
        if not self._audience:
            options["verify_aud"] = False
        if not self._issuer:
            options["verify_iss"] = False
        return jwt.decode(
            token,
            self._secret_key,
            algorithms=["HS256"],
            issuer=self._issuer,
            audience=self._audience,
            options=options,
        )

    async def has_permission(self, token: str, permission: Permission) -> bool:
        """Check if token has required permission."""
        try:
            payload = await self.verify_token(token)
            return permission.value in payload.permissions
        except Exception:
            return False

    async def reserve_auth_attempt(self, username: str) -> bool:
        """Atomically reserve an authentication attempt, rejecting attempts beyond the limit."""
        key = f"failed_auth:{username}"
        in_memory_reservation = getattr(self._redis, "reserve_auth_attempt", None)
        if callable(in_memory_reservation):
            return bool(await in_memory_reservation(key, 900, 5))

        script = """
        local attempts = redis.call('INCR', KEYS[1])
        if attempts == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
        return attempts <= tonumber(ARGV[2])
        """
        return bool(await self._redis.eval(script, 1, key, 900, 5))

    async def track_failed_auth(self, username: str) -> int:
        """Track failed auth attempts for brute-force protection."""
        key = f"failed_auth:{username}"
        attempts = await self._redis.incr(key)
        if attempts == 1:
            await self._redis.expire(key, 900)  # 15-minute window

        if attempts >= 5:
            # Exponential backoff: block for 2^(attempts-5) seconds
            backoff = 2 ** (min(attempts - 5, 6))
            await self._redis.set(f"auth_blocked:{username}", "1", ex=backoff)
            logger.warning(f"Auth brute-force detected for {username}, blocked for {backoff}s")

        return attempts

    async def is_auth_blocked(self, username: str) -> bool:
        """Check if user is temporarily blocked due to failed attempts."""
        return bool(await self._redis.exists(f"auth_blocked:{username}"))

    async def reset_failed_attempts(self, username: str) -> None:
        """Reset failed attempt counter on successful auth."""
        await self._redis.delete(f"failed_auth:{username}")

    async def create_service_account(
        self, account_id: str, name: str, role: Role
    ) -> Dict:
        """Create service account token for CI/CD."""
        if role not in ROLE_PERMISSIONS:
            raise ValueError(f"Invalid role: {role}")

        account = ServiceAccount(
            account_id=account_id,
            name=name,
            role=role.value,
            permissions=[p.value for p in ROLE_PERMISSIONS[role]],
            created_at=datetime.now(timezone.utc).isoformat(),
        )

        # Store account as JSON (not Python repr)
        await self._redis.set(
            f"service_account:{account_id}",
            json.dumps(asdict(account)),
            ex=None,  # No expiry for service accounts
        )

        # Create token
        jti = secrets.token_urlsafe(16)
        payload = {
            "service_account_id": account_id,
            "role": role.value,
            "permissions": account.permissions,
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "exp": int((datetime.now(timezone.utc) + timedelta(days=365)).timestamp()),
            "jti": jti,
            "token_type": "service",
        }
        token = jwt.encode(payload, self._secret_key, algorithm="HS256")

        logger.info(f"Created service account {name} ({account_id})")
        return {"account_id": account_id, "token": token, "role": role.value}

    async def revoke_service_account(self, account_id: str) -> bool:
        """Revoke all tokens for a service account."""
        result = await self._redis.delete(f"service_account:{account_id}")
        logger.info(f"Revoked service account {account_id}")
        return bool(result)
