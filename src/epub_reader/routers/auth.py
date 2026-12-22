from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as redis

from ..db import get_db
from ..deps import get_current_user
from ..redis_client import get_redis
from ..models.user import User
from ..schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from ..security import create_access_token, decode_token, hash_password, verify_password
from ..services.ratelimit import check_rate_limit

router = APIRouter()


@router.post("/register", status_code=201)
async def register(body: RegisterRequest,
                   db: AsyncSession = Depends(get_db),
                   r: redis.Redis = Depends(get_redis)):
    if not await check_rate_limit(r, "register", 10, 60):
        raise HTTPException(429, "rate limited")
    existing = (await db.execute(select(User).where(User.email == body.email))).scalar_one_or_none()
    if existing:
        raise HTTPException(409, "email already registered")
    user = User(email=body.email, password_hash=hash_password(body.password))
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return {"id": user.id, "email": user.email}


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest,
                db: AsyncSession = Depends(get_db),
                r: redis.Redis = Depends(get_redis)):
    if not await check_rate_limit(r, f"login:{body.email}", 10, 60):
        raise HTTPException(429, "rate limited")
    user = (await db.execute(select(User).where(User.email == body.email))).scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "invalid credentials")
    if not user.is_active:
        raise HTTPException(403, "account inactive")
    token, exp = create_access_token(user.id, user.role)
    return TokenResponse(access_token=token, expires_in=exp)


@router.post("/logout", status_code=204)
async def logout(authorization: str | None = Header(default=None),
                 r: redis.Redis = Depends(get_redis)):
    """Revoga o token atual: grava ``revoked:<jti>`` no Redis.

    ``deps.get_current_user`` já recusa qualquer token com essa chave.
    O TTL é o tempo restante do JWT (no máximo o TTL configurado).
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "missing bearer token")
    try:
        payload = decode_token(authorization[7:])
    except ValueError as e:
        raise HTTPException(401, f"invalid token: {e}") from e
    jti = payload.get("jti")
    if jti:
        exp = payload.get("exp") or 0
        ttl = max(1, int(exp) - int(datetime.now(timezone.utc).timestamp()))
        await r.setex(f"revoked:{jti}", ttl, "1")


@router.get("/me")
async def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "email": user.email, "role": user.role}
