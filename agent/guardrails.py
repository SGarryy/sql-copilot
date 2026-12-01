import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError


class SecurityViolationError(Exception):
    """Raised when generated SQL violates read-only AST or table allowlist rules."""


ALLOWED_TABLES: frozenset[str] = frozenset({
    "customers",
    "products",
    "orders",
    "order_items",
    "payments",
    "refunds",
})

FORBIDDEN_AST_NODES = (
    exp.Drop,
    exp.Delete,
    exp.Update,
    exp.Insert,
    exp.Alter,
    exp.Create,
    exp.Command,
    exp.Into,
    exp.TruncateTable,
)

BLOCKED_FUNCTIONS: frozenset[str] = frozenset({
    "SLEEP",
    "BENCHMARK",
    "LOAD_FILE",
    "GET_LOCK",
    "RELEASE_LOCK",
    "SYSTEM",
    "EXEC",
    "WAITFOR",
})


class SQLGuardrail:
    """Deterministic sqlglot AST validator and LIMIT cap enforcer for MySQL queries."""

    def __init__(self, max_rows: int = 100) -> None:
        self.max_rows = max_rows

    def _strip_fences(self, raw_sql: str) -> str:
        cleaned = raw_sql.strip()
        cleaned = re.sub(r"^```(?:sql)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        return cleaned.strip()

    def validate_and_sanitize(self, raw_sql: str) -> str:
        cleaned = self._strip_fences(raw_sql)
        if not cleaned:
            raise SecurityViolationError("Generated SQL is empty.")

        try:
            statements = sqlglot.parse(cleaned, read="mysql")
        except ParseError as exc:
            raise SecurityViolationError(f"SQL failed AST parsing: {exc}") from exc

        if len(statements) != 1 or statements[0] is None:
            raise SecurityViolationError("Stacked or multi-statement SQL is prohibited.")

        ast = statements[0]
        if not isinstance(ast, (exp.Select, exp.Union)):
            raise SecurityViolationError(f"Only SELECT/UNION queries are allowed (got {type(ast).__name__}).")

        # Collect CTE names so self-referencing WITH aliases are not treated as external tables.
        cte_aliases = {
            cte.alias_or_name.lower()
            for cte in ast.find_all(exp.CTE)
            if cte.alias_or_name
        }

        for node in ast.walk():
            if isinstance(node, FORBIDDEN_AST_NODES):
                raise SecurityViolationError(f"Forbidden SQL operation detected: {type(node).__name__}.")

            if isinstance(node, (exp.Func, exp.Anonymous)):
                fn_name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).upper()
                if fn_name in BLOCKED_FUNCTIONS:
                    raise SecurityViolationError(f"Blocked SQL function detected: {fn_name}.")

            if isinstance(node, exp.Table):
                db_name = (node.db or "").lower()
                if db_name and db_name != "sql_copilot_db":
                    raise SecurityViolationError(f"Access to schema '{node.db}' is prohibited.")

                table_name = (node.name or "").lower()
                if not table_name or (table_name not in ALLOWED_TABLES and table_name not in cte_aliases):
                    raise SecurityViolationError(f"Access to table '{node.name}' is not allowlisted.")

        ast = self._enforce_limit(ast)
        return ast.sql(dialect="mysql")

    def _enforce_limit(self, ast: exp.Expression) -> exp.Expression:
        limit_node = ast.args.get("limit")
        if limit_node is None:
            return ast.limit(self.max_rows)

        limit_expr = limit_node.expression
        if isinstance(limit_expr, exp.Literal) and limit_expr.is_int:
            val = int(limit_expr.this)
            if 1 <= val <= self.max_rows:
                return ast
        return ast.limit(self.max_rows)


_default_guardrail = SQLGuardrail(max_rows=100)


def validate_and_sanitize_sql(raw_sql: str) -> str:
    return _default_guardrail.validate_and_sanitize(raw_sql)
