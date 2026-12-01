import os
from datetime import datetime, timedelta, timezone

import jwt
from dotenv import load_dotenv
from passlib.context import CryptContext
from pydantic import BaseModel

load_dotenv()


class AuthenticatedUser(BaseModel):
    username: str
    role: str


class AuthService:
    """Handles bcrypt password verification and HS256 JWT token lifecycle."""

    def __init__(self) -> None:
        self._pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
        self._secret_key = os.getenv("JWT_SECRET_KEY", "change_this_to_a_long_random_secret_string")
        self._algorithm = os.getenv("JWT_ALGORITHM", "HS256")
        self._expire_minutes = int(os.getenv("JWT_EXPIRE_MINUTES", "120"))

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        return self._pwd_context.verify(plain_password, hashed_password)

    def hash_password(self, password: str) -> str:
        return self._pwd_context.hash(password)

    def create_access_token(self, username: str, role: str) -> str:
        now = datetime.now(timezone.utc)
        payload = {
            "sub": username,
            "role": role,
            "iat": now,
            "exp": now + timedelta(minutes=self._expire_minutes),
        }
        return jwt.encode(payload, self._secret_key, algorithm=self._algorithm)

    def decode_token(self, token: str) -> AuthenticatedUser:
        payload = jwt.decode(token, self._secret_key, algorithms=[self._algorithm])
        username = payload.get("sub")
        role = payload.get("role")
        if not username or role not in ("analyst", "admin"):
            raise jwt.InvalidTokenError("Missing or invalid token claims.")
        return AuthenticatedUser(username=username, role=role)
