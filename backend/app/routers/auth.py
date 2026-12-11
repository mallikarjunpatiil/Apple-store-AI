from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from ..db.models import User
from ..db.session import AsyncSessionLocal

router = APIRouter(prefix="/api/auth", tags=["auth"])


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    shipping_address: Optional[dict[str, Any]] = None


class LoginRequest(BaseModel):
    email: str
    password: str


def _serialize_user(user: User) -> dict[str, Any]:
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "preferences": user.preferences,
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(req: RegisterRequest, db: AsyncSession = Depends(get_db)):
    normalized_email = req.email.strip().lower()
    existing = await db.scalar(select(User).where(User.email == normalized_email))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    default_address = req.shipping_address or {
        "street": "100 Main Street",
        "city": "San Francisco",
        "state": "CA",
        "zip": "94105",
        "country": "USA",
    }

    user = User(
        email=normalized_email,
        full_name=req.full_name.strip(),
        password_hash=hash_password(req.password),
        role="customer",
        preferences={"default_shipping_address": default_address},
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user.id, user.email, user.full_name, user.role)
    return {"access_token": token, "user": _serialize_user(user)}


@router.post("/login")
async def login(req: LoginRequest, db: AsyncSession = Depends(get_db)):
    normalized_email = req.email.strip().lower()
    user = await db.scalar(select(User).where(User.email == normalized_email))
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token = create_access_token(user.id, user.email, user.full_name, user.role)
    return {"access_token": token, "user": _serialize_user(user)}


@router.get("/me")
async def me(current_user: User = Depends(get_current_user)):
    return _serialize_user(current_user)
