from typing import Any

from fastapi import APIRouter, Depends, Request

from auth.dependencies import require_admin
from auth.jwt_handler import AuthenticatedUser
from db.connection import DatabaseManager

router = APIRouter(prefix="/api/admin", tags=["admin"])


def get_db(request: Request) -> DatabaseManager:
    return request.app.state.db


@router.get("/audit-logs")
def get_audit_logs(
    _: AuthenticatedUser = Depends(require_admin),
    db: DatabaseManager = Depends(get_db),
) -> dict[str, Any]:
    return {"logs": db.get_audit_logs(limit=50)}


@router.get("/security-events")
def get_security_events(
    _: AuthenticatedUser = Depends(require_admin),
    db: DatabaseManager = Depends(get_db),
) -> dict[str, Any]:
    return {"events": db.get_security_events(limit=50)}
