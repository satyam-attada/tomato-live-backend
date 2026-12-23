import os
import secrets
import time
import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from pwdlib import PasswordHash
from sqlalchemy import select
from database import SessionLocal
from models import Actor

router = APIRouter(prefix="/api/auth")
SECRET = os.getenv("JWT_SECRET") or secrets.token_urlsafe(32)
passwords = PasswordHash.recommended()
bearer = HTTPBearer(auto_error=False)


def create_token(actor):
    return jwt.encode({"sub": actor.id, "role": actor.role, "exp": int(time.time()) + 86400}, SECRET, algorithm="HS256")


def current_actor(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    if not credentials:
        raise HTTPException(401, "Missing token")
    try:
        claims = jwt.decode(credentials.credentials, SECRET, algorithms=["HS256"], options={"require": ["sub", "exp"]})
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token")
    with SessionLocal() as db:
        actor = db.get(Actor, claims["sub"])
        if not actor or actor.role != claims.get("role"):
            raise HTTPException(401, "Invalid actor")
        return actor


class LoginInput(BaseModel):
    username: str
    password: str

@router.post("/login")
def login(data: LoginInput):
    with SessionLocal() as db:
        actor = db.scalar(select(Actor).where(Actor.username == data.username))
        if not actor or not actor.password_hash or not passwords.verify(data.password, actor.password_hash):
            raise HTTPException(401, "Invalid credentials")
        return {"access_token": create_token(actor), "token_type": "bearer", "actor_id": actor.id, "role": actor.role}