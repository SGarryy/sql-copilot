from typing import Any, TypedDict

from pydantic import BaseModel, Field


class SQLGenerationOutput(BaseModel):
    sql: str = Field(..., description="Valid read-only MySQL 8.0 SELECT query.")
    explanation: str = Field(..., description="Brief explanation of the query logic.")


class InsightOutput(BaseModel):
    insight: str = Field(..., description="Concise 2-sentence summary grounded in returned rows.")


class AgentState(TypedDict):
    question: str
    selected_tables: list[str]
    schema_ddl: str
    generated_sql: str
    explanation: str
    guardrail_error: str | None
    db_error: str | None
    retry_count: int
    rows: list[dict[str, Any]]
    chart_config: dict[str, Any]
    insight: str
    latency_ms: float
    model_used: str
