from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from agent.graph import SQLCopilotAgent
from auth.dependencies import get_current_user
from auth.jwt_handler import AuthenticatedUser
from db.connection import DatabaseManager

router = APIRouter(prefix="/api", tags=["analytics"])


class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)


class TraceResponse(BaseModel):
    generated_sql: str
    explanation: str
    linked_tables: list[str]
    retries_used: int
    latency_ms: float
    model_used: str


class AskResponse(BaseModel):
    status: str
    rows: list[dict[str, Any]]
    chart_config: dict[str, Any]
    insight: str
    trace: TraceResponse
    error: str | None = None


def get_db(request: Request) -> DatabaseManager:
    return request.app.state.db


def get_agent(request: Request) -> SQLCopilotAgent:
    return request.app.state.agent


@router.get("/health")
def health(db: DatabaseManager = Depends(get_db)) -> dict[str, Any]:
    connected = db.ping()
    return {"status": "ok" if connected else "degraded", "db_connected": connected}


@router.get("/schema")
def get_schema(
    _: AuthenticatedUser = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db),
) -> dict[str, Any]:
    return {"tables": db.get_analytics_schema_metadata()}


@router.post("/ask", response_model=AskResponse)
def ask_question(
    body: AskRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db),
    agent: SQLCopilotAgent = Depends(get_agent),
) -> AskResponse:
    state = agent.run(body.question)

    if state.get("guardrail_error"):
        query_status = "blocked"
        error_detail = state["guardrail_error"]
    elif state.get("db_error"):
        query_status = "failed"
        error_detail = state["db_error"]
    elif state.get("retry_count", 0) > 0:
        query_status = "repaired"
        error_detail = None
    else:
        query_status = "success"
        error_detail = None

    db.log_audit(
        username=user.username,
        question=body.question,
        generated_sql=state.get("generated_sql") or None,
        status=query_status,
        error_detail=error_detail,
        retries_used=state.get("retry_count", 0),
        latency_ms=state.get("latency_ms", 0.0),
        model_used=state.get("model_used", ""),
    )

    return AskResponse(
        status=query_status,
        rows=state.get("rows", []),
        chart_config=state.get("chart_config", {"type": "table", "x_key": None, "y_key": None}),
        insight=state.get("insight", ""),
        trace=TraceResponse(
            generated_sql=state.get("generated_sql", ""),
            explanation=state.get("explanation", ""),
            linked_tables=state.get("selected_tables", []),
            retries_used=state.get("retry_count", 0),
            latency_ms=state.get("latency_ms", 0.0),
            model_used=state.get("model_used", ""),
        ),
        error=error_detail,
    )
