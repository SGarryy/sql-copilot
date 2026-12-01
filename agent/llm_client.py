import os
from typing import Any

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential_jitter

from agent.state import InsightOutput, SQLGenerationOutput

load_dotenv()

SYSTEM_PROMPT = (
    "You are an expert MySQL 8.0 BI analyst. Generate a single valid read-only SELECT query "
    "using ONLY the provided tables and columns. Respect MySQL ONLY_FULL_GROUP_BY rules "
    "(include all non-aggregated SELECT columns in GROUP BY). Never query system tables or "
    "non-allowlisted tables, and never include multiple statements."
)


def _is_transient_error(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return any(code in msg for code in ("429", "503", "504", "rate", "timeout", "unavailable", "deadline"))


class LLMRouter:
    """Handles primary Gemini inference with tenacity retry and Groq failover."""

    def __init__(
        self,
        primary_model: str | None = None,
        fallback_model: str | None = None,
    ) -> None:
        self.primary_model_name = primary_model or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.fallback_model_name = fallback_model or os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")

        gemini_key = os.getenv("GEMINI_API_KEY", "")
        groq_key = os.getenv("GROQ_API_KEY", "")

        self._primary_client = (
            ChatGoogleGenerativeAI(
                model=self.primary_model_name,
                google_api_key=gemini_key,
                max_retries=0,
                timeout=25,
            )
            if gemini_key
            else None
        )
        self._fallback_client = (
            ChatGroq(
                model=self.fallback_model_name,
                temperature=0,
                groq_api_key=groq_key,
                max_retries=0,
                request_timeout=25,
            )
            if groq_key
            else None
        )

    @retry(
        stop=stop_after_attempt(2),
        wait=wait_exponential_jitter(initial=1, max=4),
        retry=retry_if_exception(_is_transient_error),
        reraise=True,
    )
    def _invoke_primary(self, schema_cls: type, messages: list) -> Any:
        if self._primary_client is None:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        return self._primary_client.with_structured_output(schema_cls).invoke(messages)

    def _invoke_fallback(self, schema_cls: type, messages: list) -> Any:
        if self._fallback_client is None:
            raise RuntimeError("GROQ_API_KEY is not configured.")
        return self._fallback_client.with_structured_output(schema_cls).invoke(messages)

    def generate_sql(
        self,
        question: str,
        schema_ddl: str,
        broken_sql: str | None = None,
        db_error: str | None = None,
    ) -> tuple[SQLGenerationOutput, str]:
        user_content = f"Schema DDL:\n{schema_ddl}\n\nUser Question: {question}"
        if broken_sql and db_error:
            user_content += (
                f"\n\nPrevious SQL failed in MySQL:\n{broken_sql}\n"
                f"MySQL Error:\n{db_error}\n"
                "Fix the SQL query while keeping it strictly read-only."
            )

        messages = [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=user_content)]
        try:
            result = self._invoke_primary(SQLGenerationOutput, messages)
            return result, self.primary_model_name
        except Exception:
            result = self._invoke_fallback(SQLGenerationOutput, messages)
            return result, f"groq/{self.fallback_model_name}"

    def generate_insight(self, question: str, rows: list[dict[str, Any]]) -> str:
        if not rows:
            return (
                "The query executed successfully, but no matching records were found in the database. "
                "Try broadening the date range or filter criteria."
            )

        sample = rows[:15]
        prompt = (
            f"Question: {question}\n"
            f"Total returned rows: {len(rows)}\n"
            f"Sample rows: {sample}\n\n"
            "Write exactly 2 concise sentences summarizing the key takeaway strictly from these rows."
        )
        messages = [
            SystemMessage(content="Summarize SQL query results accurately in 2 plain-English sentences."),
            HumanMessage(content=prompt),
        ]
        try:
            res = self._invoke_primary(InsightOutput, messages)
            return res.insight
        except Exception:
            try:
                res = self._invoke_fallback(InsightOutput, messages)
                return res.insight
            except Exception:
                first = rows[0]
                preview = ", ".join(f"{k}={v}" for k, v in list(first.items())[:4])
                return (
                    f"Returned {len(rows)} row(s) answering '{question}'. "
                    f"Top record shows {preview}."
                )
