import re
import time
from typing import Any

from langgraph.graph import END, StateGraph

from agent.guardrails import SQLGuardrail, SecurityViolationError
from agent.llm_client import LLMRouter
from agent.schema_linker import SchemaLinker
from agent.state import AgentState
from db.connection import DatabaseManager

DATE_COLUMN_HINTS = ("date", "month", "day", "year", "week", "quarter", "paid_at", "refunded_at", "created_at")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}(-\d{2})?")


class SQLCopilotAgent:
    """LangGraph Text-to-SQL pipeline with AST guardrails and bounded self-healing."""

    def __init__(
        self,
        db: DatabaseManager,
        llm: LLMRouter | None = None,
        linker: SchemaLinker | None = None,
        guardrail: SQLGuardrail | None = None,
        max_retries: int = 3,
        include_insight: bool = True,
    ) -> None:
        self.db = db
        self.llm = llm or LLMRouter()
        self.linker = linker or SchemaLinker()
        self.guardrail = guardrail or SQLGuardrail(max_rows=100)
        self.max_retries = max_retries
        self.include_insight = include_insight
        self._graph = self._compile_graph()

    def _compile_graph(self):
        builder = StateGraph(AgentState)
        builder.add_node("link_schema", self._link_schema)
        builder.add_node("generate_sql", self._generate_sql)
        builder.add_node("validate_sql", self._validate_sql)
        builder.add_node("execute_sql", self._execute_sql)
        builder.add_node("summarize_result", self._summarize_result)

        builder.set_entry_point("link_schema")
        builder.add_edge("link_schema", "generate_sql")
        builder.add_edge("generate_sql", "validate_sql")
        builder.add_conditional_edges(
            "validate_sql",
            lambda s: "blocked" if s.get("guardrail_error") else "valid",
            {"blocked": END, "valid": "execute_sql"},
        )
        builder.add_conditional_edges(
            "execute_sql",
            self._route_after_execution,
            {"retry": "generate_sql", "failed": END, "ok": "summarize_result"},
        )
        builder.add_edge("summarize_result", END)
        return builder.compile()

    def _link_schema(self, state: AgentState) -> dict[str, Any]:
        tables, ddl = self.linker.link(state["question"])
        return {"selected_tables": tables, "schema_ddl": ddl}

    def _generate_sql(self, state: AgentState) -> dict[str, Any]:
        is_repair = bool(state.get("db_error"))
        output, model_used = self.llm.generate_sql(
            question=state["question"],
            schema_ddl=state["schema_ddl"],
            broken_sql=state.get("generated_sql") or None,
            db_error=state.get("db_error"),
        )
        return {
            "generated_sql": output.sql,
            "explanation": output.explanation,
            "model_used": model_used,
            "guardrail_error": None,
            "retry_count": state.get("retry_count", 0) + (1 if is_repair else 0),
        }

    def _validate_sql(self, state: AgentState) -> dict[str, Any]:
        try:
            safe_sql = self.guardrail.validate_and_sanitize(state["generated_sql"])
            return {"generated_sql": safe_sql, "guardrail_error": None}
        except SecurityViolationError as exc:
            return {"guardrail_error": str(exc)}

    def _execute_sql(self, state: AgentState) -> dict[str, Any]:
        try:
            rows = self.db.execute_readonly(state["generated_sql"], timeout_ms=3000)
            return {"rows": rows, "db_error": None}
        except Exception as exc:
            return {"db_error": str(exc)}

    def _route_after_execution(self, state: AgentState) -> str:
        if state.get("db_error"):
            if state.get("retry_count", 0) < self.max_retries:
                return "retry"
            return "failed"
        return "ok"

    def _infer_chart_config(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        if not rows:
            return {"type": "table", "x_key": None, "y_key": None}

        keys = list(rows[0].keys())
        if len(keys) < 2:
            return {"type": "table", "x_key": None, "y_key": None}

        x_key = next(
            (k for k in keys if isinstance(rows[0].get(k), str)),
            keys[0],
        )
        y_key = next(
            (k for k in keys if k != x_key and isinstance(rows[0].get(k), (int, float)) and not isinstance(rows[0].get(k), bool)),
            None,
        )
        if y_key is None:
            return {"type": "table", "x_key": None, "y_key": None}

        sample_x = str(rows[0].get(x_key, ""))
        is_temporal = any(hint in x_key.lower() for hint in DATE_COLUMN_HINTS) or bool(ISO_DATE_RE.match(sample_x))
        chart_type = "line" if is_temporal else ("bar" if len(rows) <= 25 else "table")
        return {"type": chart_type, "x_key": x_key, "y_key": y_key}

    def _summarize_result(self, state: AgentState) -> dict[str, Any]:
        rows = state.get("rows", [])
        chart_config = self._infer_chart_config(rows)
        insight = (
            self.llm.generate_insight(state["question"], rows)
            if self.include_insight
            else f"Returned {len(rows)} row(s)."
        )
        return {"chart_config": chart_config, "insight": insight}

    def run(self, question: str) -> AgentState:
        started = time.perf_counter()
        initial_state: AgentState = {
            "question": question,
            "selected_tables": [],
            "schema_ddl": "",
            "generated_sql": "",
            "explanation": "",
            "guardrail_error": None,
            "db_error": None,
            "retry_count": 0,
            "rows": [],
            "chart_config": {"type": "table", "x_key": None, "y_key": None},
            "insight": "",
            "latency_ms": 0.0,
            "model_used": "",
        }
        final_state = self._graph.invoke(initial_state)
        final_state["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        return final_state
