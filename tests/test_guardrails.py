import pytest

from agent.guardrails import SQLGuardrail, SecurityViolationError, validate_and_sanitize_sql


@pytest.mark.parametrize(
    "malicious_sql",
    [
        "",
        "   ",
        "DROP TABLE orders",
        "DELETE FROM customers WHERE customer_id = 1",
        "UPDATE products SET unit_price = 0.01",
        "INSERT INTO orders (customer_id, order_date, status, total_amount) VALUES (1, '2025-01-01', 'completed', 10)",
        "ALTER TABLE customers ADD COLUMN hacked INT",
        "CREATE TABLE evil (id INT)",
        "TRUNCATE TABLE payments",
        "SELECT * FROM customers; DROP TABLE orders;",
        "SELECT 1; SELECT 2;",
        "SELECT * FROM users",
        "SELECT * FROM audit_logs",
        "SELECT * FROM information_schema.tables",
        "SELECT user, host FROM mysql.user",
        "SELECT c.full_name FROM customers c WHERE c.email IN (SELECT username FROM users)",
        "SELECT * FROM orders o JOIN audit_logs a ON o.order_id = a.log_id",
        "SELECT SLEEP(5)",
        "SELECT BENCHMARK(1000000, MD5('test'))",
        "SELECT LOAD_FILE('/etc/passwd')",
        "SELECT GET_LOCK('lock1', 5)",
        "SELECT * FROM customers INTO OUTFILE '/tmp/dump.csv'",
    ],
)
def test_blocks_malicious_or_disallowed_sql(malicious_sql: str) -> None:
    with pytest.raises(SecurityViolationError):
        validate_and_sanitize_sql(malicious_sql)


def test_allows_valid_select_and_injects_limit_100() -> None:
    sanitized = validate_and_sanitize_sql(
        "SELECT segment, COUNT(*) AS total FROM customers GROUP BY segment"
    )
    assert "LIMIT 100" in sanitized.upper()


def test_clamps_excessive_limit_to_100() -> None:
    sanitized = validate_and_sanitize_sql("SELECT * FROM products LIMIT 5000")
    assert "LIMIT 100" in sanitized.upper()
    assert "5000" not in sanitized


def test_preserves_smaller_explicit_limit() -> None:
    sanitized = validate_and_sanitize_sql("SELECT name, unit_price FROM products ORDER BY unit_price DESC LIMIT 10")
    assert "LIMIT 10" in sanitized.upper()


def test_allows_union_and_cte_over_allowlisted_tables() -> None:
    guardrail = SQLGuardrail(max_rows=100)
    cte_sql = (
        "WITH top_orders AS (SELECT customer_id, total_amount FROM orders WHERE status = 'completed') "
        "SELECT c.segment, SUM(t.total_amount) AS rev FROM customers c "
        "JOIN top_orders t ON c.customer_id = t.customer_id GROUP BY c.segment"
    )
    sanitized_cte = guardrail.validate_and_sanitize(cte_sql)
    assert "LIMIT 100" in sanitized_cte.upper()

    union_sql = (
        "SELECT order_id, total_amount AS amt FROM orders "
        "UNION SELECT order_id, refund_amount AS amt FROM refunds"
    )
    sanitized_union = guardrail.validate_and_sanitize(union_sql)
    assert "UNION" in sanitized_union.upper()
    assert "LIMIT 100" in sanitized_union.upper()
