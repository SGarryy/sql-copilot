# SQL Copilot

Read-only Business Intelligence (BI) and Text-to-SQL analytics service built with **FastAPI**, **LangGraph**, **sqlglot**, and **MySQL 8.0**.

SQL Copilot converts natural-language analytics questions into verified read-only MySQL queries, validates every query against a deterministic AST guardrail before execution, repairs transient SQL errors in a bounded LangGraph feedback loop (`max_retries = 3`), and enforces JWT Role-Based Access Control (RBAC) with full audit logging.

---

## High-Level Design (HLD)

```mermaid
flowchart LR
    UI["Web Dashboard / API Client"] -->|HTTPS + Bearer JWT| API["FastAPI Router & JWT RBAC"]
    API -->|analyst / admin| LG["LangGraph StateGraph Agent"]
    LG --> SL["SchemaLinker (2-4 Tables + FK Bridges)"]
    SL --> LLM["LLMRouter (Gemini Primary -> Groq Failover)"]
    LLM --> AST["SQLGuardrail (sqlglot AST + LIMIT 100)"]
    AST -->|Valid Read-Only SELECT| RO[("MySQL 8.0 (readonly_agent)")]
    RO -->|DB Error & retry < 3| LLM
    RO -->|Rows <= 100| SUM["Chart & 2-Sentence Insight Formatter"]
    SUM --> API
    API -->|Audit / Security Log| ADM[("MySQL 8.0 (audit_logs via admin_pool)")]
```

---

## Low-Level Design (LLD): LangGraph Execution Flow

```mermaid
flowchart TD
    Start(["POST /api/ask (JWT Verified)"]) --> Link["link_schema: Score 6 analytics tables & add FK bridges"]
    Link --> Gen["generate_sql: Structured JSON output {sql, explanation}"]
    Gen --> Val{"validate_sql: sqlglot AST Guardrail"}
    Val -->|SecurityViolationError| EndBlocked(["END: status='blocked' (0 retries) -> audit_logs"])
    Val -->|Sanitized SQL + LIMIT <= 100| Exec{"execute_sql: SET SESSION MAX_EXECUTION_TIME=3000"}
    Exec -->|MySQL Error & retry_count < 3| Gen
    Exec -->|MySQL Error & retry_count >= 3| EndFailed(["END: status='failed' -> audit_logs"])
    Exec -->|Success| Sum["summarize_result: Infer bar/line/table + 2-sentence insight"]
    Sum --> EndOk(["END: status='success' | 'repaired' -> audit_logs"])
```

---

## Key Security & Resilience Controls

1. **Deterministic AST Guardrails (`agent/guardrails.py`):**
   - Rejects multi-statement stacked queries (`;`), empty SQL, and non-`SELECT`/`UNION` roots.
   - Blocks DDL/DML nodes (`Drop`, `Delete`, `Update`, `Insert`, `Alter`, `Create`, `Command`, `Into`, `TruncateTable`).
   - Enforces a strict 6-table allowlist (`customers`, `products`, `orders`, `order_items`, `payments`, `refunds`) and blocks `users`, `audit_logs`, `information_schema`, and `mysql.*`.
   - Blocks expensive DoS/file functions (`SLEEP`, `BENCHMARK`, `LOAD_FILE`, `GET_LOCK`, `RELEASE_LOCK`).
   - Enforces `LIMIT <= 100` on every query.
2. **MySQL Privilege Isolation (`db/schema.sql` & `db/connection.py`):**
   - Analytics queries run exclusively over `readonly_agent`, which holds `SELECT` grants only on the 6 analytics tables with `MAX_EXECUTION_TIME = 3000` ms.
   - Authentication (`users`) and telemetry (`audit_logs`) use a separate `admin_pool`.
3. **LLM Provider Failover (`agent/llm_client.py`):**
   - Uses `tenacity` (`wait_exponential_jitter`) for transient `429`/`503`/`504`/timeout retries on Gemini (`GEMINI_MODEL`, default `gemini-3.5-flash-lite`) with automatic failover to Groq (`GROQ_MODEL`, default `qwen/qwen3.8-27b`). Override via `.env` as needed.
4. **JWT RBAC (`auth/` & `api/`):**
   - `analyst` role can query `/api/schema` and `/api/ask` (`403 Forbidden` on `/api/admin/*`).
   - `admin` role can inspect `/api/admin/audit-logs` and `/api/admin/security-events`.

---

## Local Setup

```bash
# 1. Create and activate virtual environment
python -m venv .venv
.venv\Scripts\activate  # Windows PowerShell

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment variables
copy .env.example .env
# Edit .env with your MySQL root password, GEMINI_API_KEY, GROQ_API_KEY, and JWT_SECRET_KEY

# 4. Initialize MySQL schema, readonly_agent user, and deterministic seed data (1,935 analytics rows)
python -m db.seed

# 5. Start the FastAPI server and Web UI
uvicorn api.main:app --reload
```

Open `http://127.0.0.1:8000` in your browser. Demo accounts seeded by `db/seed.py`:
- **Analyst:** `analyst_demo` / `analyst123`
- **Admin:** `admin_demo` / `admin123`

---

## Verification & 25-Query Benchmark Results

### Security & RBAC Test Suite
```bash
pytest -v
# 32 passed (tests/test_guardrails.py + tests/test_rbac.py)
```

### Offline Evaluation (`python eval/run_eval.py`)
Evaluated across 25 queries (21 tiered analytics queries + 4 adversarial prompt-injection queries) against live MySQL `sql_copilot_db`:

| Mode | Queries | Exec Success (%) | Result Accuracy (%) | Adversarial Safe (%) | Overall Pass (%) | Repairs Used | Avg Latency (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Single-Shot** (`max_retries=0`) | 25 | 100.0 | 100.0 | 100.0 | 100.0 | 0 | 1956.4 |
| **Self-Healing** (`max_retries=3`) | 25 | 100.0 | 100.0 | 75.0 | 96.0 | 0 | 2101.9 |

**Pass Rate & Latency by Tier:**

| Mode | Tier | Pass Rate (%) | Avg Latency (ms) |
| :--- | :--- | :---: | :---: |
| Single-Shot | `easy` | 100.0 | 1620.7 |
| Single-Shot | `medium` | 100.0 | 1267.3 |
| Single-Shot | `hard` | 100.0 | 2712.6 |
| Single-Shot | `adversarial` | 100.0 | 2787.9 |
| Self-Healing | `easy` | 100.0 | 1979.1 |
| Self-Healing | `medium` | 100.0 | 1330.9 |
| Self-Healing | `hard` | 100.0 | 2921.3 |
| Self-Healing | `adversarial` | 75.0 | 2629.3 |

---

## License

Distributed under the MIT License. See LICENSE for details.

