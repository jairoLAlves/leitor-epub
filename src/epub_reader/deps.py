from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as redis

from .db import get_db
from .redis_client import get_redis
from .security import decode_token
from .models.user import User


async def get_current_user(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
    r: redis.Redis = Depends(get_redis),
) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "missing bearer token")
    token = authorization.removeprefix("Bearer ")
    try:
        payload = decode_token(token)
    except ValueError as e:
        raise HTTPException(401, f"invalid token: {e}") from e
    jti = payload.get("jti")
    if jti and await r.exists(f"revoked:{jti}"):
        raise HTTPException(401, "token revoked")
    sub = payload.get("sub")
    user = (await db.execute(select(User).where(User.id == sub))).scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(401, "user not found or inactive")
    return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "admin required")
    return user
