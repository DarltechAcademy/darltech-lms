import hashlib
import hmac
import os
import secrets

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import User, get_db

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me-in-env").encode("utf-8")
COOKIE_NAME = "darltech_session"


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt.encode("utf-8"),
        n=2**14,
        r=8,
        p=1,
    ).hex()
    return f"{salt}:{digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    salt, expected_digest = stored_hash.split(":", 1)
    actual_digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt.encode("utf-8"),
        n=2**14,
        r=8,
        p=1,
    ).hex()
    return hmac.compare_digest(actual_digest, expected_digest)


def sign_user_id(user_id: int) -> str:
    raw = str(user_id)
    sig = hmac.new(SECRET_KEY, raw.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def read_user_id(token: str) -> int | None:
    if "." not in token:
        return None
    raw, sig = token.rsplit(".", 1)
    expected = hmac.new(SECRET_KEY, raw.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected) or not raw.isdigit():
        return None
    return int(raw)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    user_id = read_user_id(token) if token else None
    if user_id is None:
        raise HTTPException(status_code=401, detail="Please log in first.")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="Session expired. Please log in again.")
    return user
