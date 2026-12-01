import os
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from dotenv import load_dotenv
from mysql.connector import pooling

load_dotenv()

ANALYTICS_TABLES: tuple[str, ...] = (
    "customers",
    "products",
    "orders",
    "order_items",
    "payments",
    "refunds",
)


def _normalize_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


class DatabaseManager:
    """Manages isolated admin/audit and least-privilege readonly_agent MySQL pools."""

    def __init__(self) -> None:
        host = os.getenv("MYSQL_HOST", "localhost")
        port = int(os.getenv("MYSQL_PORT", "3306"))
        database = os.getenv("MYSQL_DATABASE", "sql_copilot_db")

        self._admin_pool = pooling.MySQLConnectionPool(
            pool_name="admin_pool",
            pool_size=5,
            host=host,
            port=port,
            database=database,
            user=os.getenv("MYSQL_ADMIN_USER", "root"),
            password=os.getenv("MYSQL_ADMIN_PASSWORD", ""),
            autocommit=True,
        )
        self._readonly_pool = pooling.MySQLConnectionPool(
            pool_name="readonly_pool",
            pool_size=5,
            host=host,
            port=port,
            database=database,
            user=os.getenv("MYSQL_READONLY_USER", "readonly_agent"),
            password=os.getenv("MYSQL_READONLY_PASSWORD", "readonly_pass_123"),
            autocommit=True,
        )

    def ping(self) -> bool:
        try:
            conn = self._readonly_pool.get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT 1")
                cursor.fetchone()
                cursor.close()
                return True
            finally:
                conn.close()
        except Exception:
            return False

    def execute_readonly(self, sql: str, timeout_ms: int = 3000) -> list[dict[str, Any]]:
        conn = self._readonly_pool.get_connection()
        try:
            cursor = conn.cursor(dictionary=True)
            # Enforce per-session query timeout before running untrusted LLM-generated SQL.
            cursor.execute(f"SET SESSION MAX_EXECUTION_TIME = {int(timeout_ms)}")
            cursor.execute(sql)
            raw_rows = cursor.fetchall()
            cursor.close()
            return [
                {k: _normalize_value(v) for k, v in row.items()}
                for row in raw_rows
            ]
        finally:
            conn.close()

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        conn = self._admin_pool.get_connection()
        try:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                "SELECT user_id, username, password_hash, role FROM users WHERE username = %s",
                (username,),
            )
            row = cursor.fetchone()
            cursor.close()
            return row
        finally:
            conn.close()

    def log_audit(
        self,
        username: str,
        question: str,
        generated_sql: str | None,
        status: str,
        error_detail: str | None,
        retries_used: int,
        latency_ms: float,
        model_used: str,
    ) -> None:
        conn = self._admin_pool.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO audit_logs
                    (username, question, generated_sql, status, error_detail, retries_used, latency_ms, model_used)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    username,
                    question,
                    generated_sql,
                    status,
                    error_detail,
                    retries_used,
                    round(latency_ms, 2),
                    model_used,
                ),
            )
            cursor.close()
        finally:
            conn.close()

    def get_audit_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        conn = self._admin_pool.get_connection()
        try:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT log_id, username, question, generated_sql, status,
                       error_detail, retries_used, latency_ms, model_used, created_at
                FROM audit_logs
                ORDER BY log_id DESC
                LIMIT %s
                """,
                (limit,),
            )
            rows = cursor.fetchall()
            cursor.close()
            return [{k: _normalize_value(v) for k, v in row.items()} for row in rows]
        finally:
            conn.close()

    def get_security_events(self, limit: int = 50) -> list[dict[str, Any]]:
        conn = self._admin_pool.get_connection()
        try:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT log_id, username, question, generated_sql, status,
                       error_detail, retries_used, latency_ms, model_used, created_at
                FROM audit_logs
                WHERE status = 'blocked'
                ORDER BY log_id DESC
                LIMIT %s
                """,
                (limit,),
            )
            rows = cursor.fetchall()
            cursor.close()
            return [{k: _normalize_value(v) for k, v in row.items()} for row in rows]
        finally:
            conn.close()

    def get_analytics_schema_metadata(self) -> list[dict[str, Any]]:
        conn = self._readonly_pool.get_connection()
        try:
            cursor = conn.cursor(dictionary=True)
            tables = []
            for table in ANALYTICS_TABLES:
                cursor.execute(f"DESCRIBE {table}")
                cols = cursor.fetchall()
                tables.append(
                    {
                        "table": table,
                        "columns": [
                            {
                                "name": col["Field"],
                                "type": col["Type"],
                                "nullable": col["Null"] == "YES",
                                "key": col["Key"],
                            }
                            for col in cols
                        ],
                    }
                )
            cursor.close()
            return tables
        finally:
            conn.close()
