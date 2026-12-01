from fastapi import Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from auth.dependencies import get_auth_service
from auth.jwt_handler import AuthService
from db.connection import DatabaseManager


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=2, max_length=128)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str


def get_db(request: Request) -> DatabaseManager:
    return request.app.state.db


from fastapi import APIRouter

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse)
def login(
    body: LoginRequest,
    db: DatabaseManager = Depends(get_db),
    auth: AuthService = Depends(get_auth_service),
) -> LoginResponse:
    user = db.get_user_by_username(body.username)
    if not user or not auth.verify_password(body.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    token = auth.create_access_token(username=user["username"], role=user["role"])
    return LoginResponse(access_token=token, role=user["role"])
