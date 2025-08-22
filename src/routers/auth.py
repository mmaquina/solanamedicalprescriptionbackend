from datetime import timedelta
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, status


from src.core.security import (
    ROLE_DOCTOR,
    ROLE_PHARMACIST,
    create_access_token,
    get_current_user,
    get_password_hash,
    verify_password,
)
from src.db.mongo import get_db
from src.schemas.auth import LoginRequest, RegisterRequest, Token, UserProfile
from src.utils.ids import new_id

router = APIRouter()


@router.post(
    "/register",
    response_model=UserProfile,
    summary="Register new user",
    operation_id="auth_register",
    responses={
        201: {"description": "User created"},
        409: {"description": "Email already registered"},
    },
)
async def register_user(payload: RegisterRequest):
    """
    Register a new user with role doctor or pharmacist.

    Parameters:
        payload: RegisterRequest payload with email, password, full_name, and role.

    Returns:
        UserProfile of the created user.
    """
    if payload.role not in (ROLE_DOCTOR, ROLE_PHARMACIST):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role")

    db = get_db()
    existing = await db["users"].find_one({"email": str(payload.email).lower()})
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user_id = new_id()
    doc = {
        "_id": user_id,
        "email": str(payload.email).lower(),
        "full_name": payload.full_name,
        "role": payload.role,
        "hashed_password": get_password_hash(payload.password),
    }
    await db["users"].insert_one(doc)
    return UserProfile(id=user_id, email=payload.email, full_name=payload.full_name, role=payload.role)


@router.post(
    "/login",
    response_model=Token,
    summary="Login and obtain JWT",
    operation_id="auth_login",
    responses={401: {"description": "Invalid credentials"}},
)
async def login(payload: LoginRequest):
    """
    Login user with email and password to receive a JWT access token.

    Returns:
        Token: JWT access token.
    """
    db = get_db()
    user = await db["users"].find_one({"email": str(payload.email).lower()})
    if not user or not verify_password(payload.password, user["hashed_password"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    token = create_access_token(subject=user["_id"], role=user["role"], expires_delta=timedelta(minutes=60))
    return Token(access_token=token)


@router.get(
    "/me",
    response_model=UserProfile,
    summary="Get my profile",
    operation_id="auth_me",
)
async def me(user: Dict[str, Any] = Depends(get_current_user)):
    """
    Get the currently authenticated user's profile.
    """
    return UserProfile(id=user["_id"], email=user["email"], full_name=user.get("full_name", ""), role=user["role"])
