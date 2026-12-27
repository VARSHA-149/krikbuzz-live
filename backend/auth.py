from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import re

import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

from fastapi import APIRouter, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from pydantic import BaseModel, Field
from pwdlib import PasswordHash
from jose import jwt, JWTError


# ==========================================
# ENVIRONMENT CONFIGURATION
# ==========================================

load_dotenv(Path(__file__).resolve().parent / ".env")

SECRET_KEY = os.getenv("JWT_SECRET")

if not SECRET_KEY:
    raise RuntimeError("JWT_SECRET is missing from backend/.env")

ALGORITHM = "HS256"
TOKEN_EXPIRE_MINUTES = 60

password_hash = PasswordHash.recommended()

router = APIRouter(
    prefix="/api/auth",
    tags=["Authentication"]
)

security = HTTPBearer()


# ==========================================
# DATABASE CONNECTION
# ==========================================

def get_auth_connection():

    return psycopg.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "krikbuzz_live"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD"),
        row_factory=dict_row
    )


# ==========================================
# REQUEST MODELS
# ==========================================

class SignupInput(BaseModel):

    email: str = Field(min_length=5, max_length=150)

    password: str = Field(
        min_length=8,
        max_length=128
    )

    name: str | None = Field(
        default=None,
        min_length=3,
        max_length=50
    )

    # Backward compatibility with existing frontend

    username: str | None = Field(
        default=None,
        min_length=3,
        max_length=50
    )


class LoginInput(BaseModel):

    email: str = Field(
        min_length=5,
        max_length=150
    )

    password: str = Field(
        min_length=1,
        max_length=128
    )


# ==========================================
# EMAIL VALIDATION
# ==========================================

def validate_email(email: str):

    email = email.strip().lower()

    if not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        email
    ):

        raise HTTPException(
            status_code=400,
            detail="Please enter a valid email address"
        )

    return email


# ==========================================
# PASSWORD FUNCTIONS
# ==========================================

def hash_password(password: str):

    return password_hash.hash(password)


def verify_password(password: str, stored_hash: str):

    return password_hash.verify(
        password,
        stored_hash
    )


# ==========================================
# JWT TOKEN GENERATION
# ==========================================

def create_access_token(user_id: int, role: str):

    expires = datetime.now(timezone.utc) + timedelta(
        minutes=TOKEN_EXPIRE_MINUTES
    )

    payload = {
        "sub": str(user_id),
        "role": role,
        "exp": expires
    }

    return jwt.encode(
        payload,
        SECRET_KEY,
        algorithm=ALGORITHM
    )


# ==========================================
# USER RESPONSE
# ==========================================

def format_user(user):

    return {
        "id": user["id"],
        "name": user["username"],
        "username": user["username"],
        "email": user["email"],
        "role": user["role"]
    }


# ==========================================
# CURRENT USER AUTHENTICATION
# ==========================================

def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):

    token = credentials.credentials

    try:

        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM]
        )

        user_id = payload.get("sub")

        if user_id is None:
            raise HTTPException(
                status_code=401,
                detail="Invalid authentication token"
            )

        user_id = int(user_id)

    except (JWTError, ValueError, TypeError):

        raise HTTPException(
            status_code=401,
            detail="Invalid or expired login token"
        )

    with get_auth_connection() as conn:

        user = conn.execute("""
            SELECT
                id,
                username,
                email,
                role,
                created_at
            FROM users
            WHERE id = %s
        """, (user_id,)).fetchone()

    if not user:

        raise HTTPException(
            status_code=401,
            detail="User account not found"
        )

    return dict(user)


# ==========================================
# ADMIN ROLE CHECK
# ==========================================

def get_admin_user(
    current_user: dict = Depends(get_current_user)
):

    if current_user["role"] != "admin":

        raise HTTPException(
            status_code=403,
            detail="Administrator access required"
        )

    return current_user


# ==========================================
# FAN SIGNUP
# ==========================================

@router.post("/signup")
@router.post("/register")
def register_user(data: SignupInput):

    username = (data.name or data.username or "").strip()

    email = validate_email(data.email)

    if len(username) < 3:

        raise HTTPException(
            status_code=400,
            detail="Name must contain at least 3 characters"
        )

    hashed_password = hash_password(data.password)

    try:

        with get_auth_connection() as conn:

            user = conn.execute("""
                INSERT INTO users (
                    username,
                    email,
                    password_hash,
                    role
                )
                VALUES (%s, %s, %s, 'fan')
                RETURNING
                    id,
                    username,
                    email,
                    role,
                    created_at
            """, (
                username,
                email,
                hashed_password
            )).fetchone()

    except psycopg.errors.UniqueViolation:

        raise HTTPException(
            status_code=409,
            detail="Username or email already registered"
        )

    user_data = format_user(user)

    token = create_access_token(
        user["id"],
        user["role"]
    )

    return {
        "message": "Signup successful",
        "token": token,
        "access_token": token,
        "token_type": "bearer",
        "user": user_data
    }


# ==========================================
# USER LOGIN
# ==========================================

@router.post("/login")
def login_user(data: LoginInput):

    email = validate_email(data.email)

    with get_auth_connection() as conn:

        user = conn.execute("""
            SELECT *
            FROM users
            WHERE email = %s
        """, (email,)).fetchone()

    if not user or not verify_password(
        data.password,
        user["password_hash"]
    ):

        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password"
        )

    token = create_access_token(
        user["id"],
        user["role"]
    )

    return {
        "message": "Login successful",
        "token": token,
        "access_token": token,
        "token_type": "bearer",
        "expires_in": TOKEN_EXPIRE_MINUTES * 60,
        "user": format_user(user)
    }


# ==========================================
# CURRENT USER PROFILE
# ==========================================

@router.get("/me")
def get_my_profile(
    current_user: dict = Depends(get_current_user)
):

    return {
        "user": {
            **current_user,
            "name": current_user["username"]
        }
    }