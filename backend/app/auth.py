"""Auth: username + password sign-in and sign-up.
Passwords are hashed with bcrypt via passlib; credentials stored in the users
collection alongside the rest of the profile."""
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
from passlib.context import CryptContext
from .config import settings
from . import db
from .models import UserProfile

router = APIRouter(prefix="/api/auth", tags=["auth"])

_pwd = CryptContext(schemes=["argon2"], deprecated="auto")


def _hash(password: str) -> str:
    return _pwd.hash(password)


def _verify(plain: str, hashed: str) -> bool:
    return _pwd.verify(plain, hashed)


def current_user(request: Request) -> dict:
    email = request.session.get("email")
    if not email:
        raise HTTPException(401, "Not signed in")
    u = db.users.get(email)
    if not u:
        raise HTTPException(401, "Unknown user")
    return u


@router.post("/signup")
async def signup(request: Request):
    body = await request.json()
    username = (body.get("username") or "").strip().lower()
    password = (body.get("password") or "").strip()
    confirm  = (body.get("confirm_password") or "").strip()

    if not username or not password:
        raise HTTPException(400, "Username and password are required")
    if password != confirm:
        raise HTTPException(400, "Passwords do not match")
    if len(password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if db.users.get(username):
        raise HTTPException(409, "Username already exists")

    u = UserProfile(email=username, name=body.get("name", username)).model_dump()
    u["password_hash"] = _hash(password)
    db.users.put(username, u)
    request.session["email"] = username
    # return profile without the hash
    safe = {k: v for k, v in u.items() if k != "password_hash"}
    return safe


@router.post("/login")
async def login(request: Request):
    body = await request.json()
    username = (body.get("username") or "").strip().lower()
    password = (body.get("password") or "").strip()

    if not username or not password:
        raise HTTPException(400, "Username and password are required")

    u = db.users.get(username)
    if not u or not _verify(password, u.get("password_hash", "")):
        raise HTTPException(401, "Invalid username or password")

    request.session["email"] = username
    safe = {k: v for k, v in u.items() if k != "password_hash"}
    return safe


@router.post("/logout")
async def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/me")
async def me(request: Request):
    try:
        u = current_user(request)
        return {k: v for k, v in u.items() if k != "password_hash"}
    except HTTPException:
        return JSONResponse({"anonymous": True, "dev_mode": settings.DEV_MODE}, status_code=200)
