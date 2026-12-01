# Technical Specification (TECH_SPEC): SQL Copilot

## 1. Tech Stack & Dependencies
* **Backend Framework:** Python 3.11+, `fastapi`, `uvicorn[standard]`, `pydantic`
* **Agent Orchestration:** `langgraph` (v1.2.x), `langchain-core`, `langchain-google-genai`, `langchain-groq`, `tenacity`
* **SQL AST Guardrail:** `sqlglot` (v30.x)
* **Database Driver:** `mysql-connector-python` (MySQL 8.x)
* **Authentication & Security:** `pyjwt`, `passlib[bcrypt]`, `python-dotenv`
* **Evaluation & Testing:** `pandas`, `pytest`, `httpx`
* **Frontend:** Static `frontend/index.html` (Tailwind CSS CDN, Chart.js CDN, vanilla ES6 `fetch`) served by FastAPI

---

## 2. Repository Directory Layout
```text
sql-copilot/
├── docs/
│   ├── PRD.md
│   └── TECH_SPEC.md
├── db/
│   ├── schema.sql          # DDL for 6 analytics tables + users + audit_logs + readonly_agent user
│   ├── seed.py             # Deterministic Python seeder (~1,500 realistic rows + demo users)
│   └── connection.py       # Separate admin/audit pool and strict readonly_agent connection helper
├── agent/
│   ├── state.py            # AgentState TypedDict & Pydantic structured LLM output models
│   ├── schema_linker.py    # Keyword/FK table selector (reduces prompt context to 2–3 relevant tables)
│   ├── guardrails.py       # Deterministic sqlglot AST validator + LIMIT 100 injection
│   ├── llm_client.py       # Gemini 2.5 Flash primary -> Groq Llama 3.3 70B failover via tenacity
│   └── graph.py            # Compiled LangGraph StateGraph with bounded 3-retry self-healing loop
├── auth/
│   ├── jwt_handler.py      # Password verification (bcrypt) + JWT creation/decoding
│   └── dependencies.py     # FastAPI Depends(get_current_user) & Depends(require_admin)
├── api/
│   ├── main.py             # FastAPI app initialization, static mount, exception handlers
│   ├── routes_query.py     # POST /api/ask, GET /api/schema, GET /api/health
│   ├── routes_auth.py      # POST /api/auth/login
│   └── routes_admin.py     # GET /api/admin/audit-logs, GET /api/admin/security-events
├── eval/
│   ├── benchmark_queries.json  # 25 tiered SQL benchmark questions + ground-truth reference SQL
│   └── run_eval.py             # Compares Single-Shot vs. Self-Healing agent accuracy & latency via pandas
├── tests/
│   ├── test_guardrails.py  # Unit tests for DDL/DML blocking, stacked queries, table allowlist, LIMIT cap
│   └── test_rbac.py        # FastAPI TestClient tests verifying 401/403 enforcement on /api/admin/*
├── frontend/
│   └── index.html          # Single-page analytics dashboard + SQL trace inspector + admin audit tab
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## 3. High-Level Architecture & LangGraph Execution Flow

### System Architecture
```mermaid
flowchart LR
    UI["Web UI / API Client"] -->|HTTPS + Bearer JWT| API["FastAPI Router & RBAC"]
    API -->|analyst / admin| LG["LangGraph StateGraph"]
    LG --> SL["Schema Linker"]
    SL --> LLM["LLM Client (Gemini -> Groq)"]
    LLM --> AST["sqlglot AST Guardrail"]
    AST -->|Valid SELECT| DB[("MySQL (readonly_agent)")]
    DB -->|DB Error & retries < 3| LLM
    DB -->|Rows <= 100| SUM["Insight & Chart Formatter"]
    SUM --> API
    API -->|Log Event| AUD[("MySQL (audit_logs)")]
```

### LangGraph State Machine (`agent/state.py` & `agent/graph.py`)
```python
class AgentState(TypedDict):
    question: str
    selected_tables: list[str]
    schema_ddl: str
    generated_sql: str
    explanation: str
    guardrail_error: str | None
    db_error: str | None
    retry_count: int
    rows: list[dict]
    chart_config: dict
    insight: str
    latency_ms: float
    model_used: str
```

**Graph Nodes & Transitions:**
1. `link_schema` -> Selects top relevant tables + FK bridge tables and builds minimal `CREATE TABLE` DDL string.
2. `generate_sql` -> Prompts LLM (`with_structured_output`) for `{"sql": str, "explanation": str}`. If `db_error` is present, includes broken SQL + exact MySQL error message for self-healing repair.
3. `validate_sql` -> Runs `guardrails.py`.
   * If `guardrail_error` is set -> route directly to `END` (zero retries, logs security violation).
   * If valid -> route to `execute_sql`.
4. `execute_sql` -> Runs query via `readonly_agent` with `SET SESSION MAX_EXECUTION_TIME = 3000`.
   * If MySQL error and `retry_count < 3` -> increment `retry_count` and loop back to `generate_sql`.
   * If MySQL error and `retry_count >= 3` -> route to `END` with failure state.
   * If success -> route to `summarize_result`.
5. `summarize_result` -> Infers `chart_config` (`bar`, `line`, or `table`) and generates a concise 2-sentence plain-English insight from returned rows -> `END`.

---

## 4. Database Schema & Privilege Isolation (`db/schema.sql`)

### Analytics Tables (Allowlisted for `readonly_agent`)
1. `customers` (`customer_id PK`, `full_name`, `email`, `segment`, `city`, `country`, `created_at`)
2. `products` (`product_id PK`, `sku UNIQUE`, `name`, `category`, `unit_price`, `cost_price`)
3. `orders` (`order_id PK`, `customer_id FK`, `order_date`, `status`, `shipping_date NULL`, `total_amount`)
4. `order_items` (`item_id PK`, `order_id FK`, `product_id FK`, `quantity`, `unit_price`)
5. `payments` (`payment_id PK`, `order_id FK`, `payment_method`, `payment_status`, `paid_amount`, `paid_at`)
6. `refunds` (`refund_id PK`, `order_id FK`, `refund_amount`, `reason`, `refunded_at`)

### System & Auth Tables (Blocked from `readonly_agent` & `sqlglot`)
7. `users` (`user_id PK`, `username UNIQUE`, `password_hash`, `role ENUM('analyst','admin')`, `created_at`)
   * Seeded demo accounts: `analyst_demo` (`role='analyst'`) and `admin_demo` (`role='admin'`).
8. `audit_logs` (`log_id PK`, `username`, `question`, `generated_sql`, `status ENUM('success','repaired','blocked','failed')`, `error_detail`, `retries_used`, `latency_ms`, `model_used`, `created_at`)

### Least-Privilege MySQL Isolation
```sql
CREATE USER IF NOT EXISTS 'readonly_agent'@'localhost' IDENTIFIED BY 'readonly_pass_123';
GRANT SELECT ON sql_copilot_db.customers TO 'readonly_agent'@'localhost';
GRANT SELECT ON sql_copilot_db.products TO 'readonly_agent'@'localhost';
GRANT SELECT ON sql_copilot_db.orders TO 'readonly_agent'@'localhost';
GRANT SELECT ON sql_copilot_db.order_items TO 'readonly_agent'@'localhost';
GRANT SELECT ON sql_copilot_db.payments TO 'readonly_agent'@'localhost';
GRANT SELECT ON sql_copilot_db.refunds TO 'readonly_agent'@'localhost';
FLUSH PRIVILEGES;
```

---

## 5. Deterministic `sqlglot` AST Guardrail Rules (`agent/guardrails.py`)
`validate_and_sanitize_sql(raw_sql: str) -> str` parses SQL using `sqlglot.parse(raw_sql, read="mysql")` and enforces:
1. **Single-Statement Rule:** `len(statements) == 1` and statement is not `None` (blocks `;`-stacked queries).
2. **Root Expression Check:** `isinstance(ast, (exp.Select, exp.Union))` must be `True`.
3. **Forbidden Node Walk:** Traverses `ast.walk()` and raises `SecurityViolationError` if any node is an instance of `(exp.Drop, exp.Delete, exp.Update, exp.Insert, exp.Alter, exp.Create, exp.Command, exp.Into, exp.TruncateTable)`.
4. **Strict Table Allowlist:** Extracts every `exp.Table` node (`table.name.lower()`); raises `SecurityViolationError` if any referenced table is not in `{"customers", "products", "orders", "order_items", "payments", "refunds"}` (blocks `users`, `audit_logs`, `information_schema`, `mysql.*`).
5. **Dangerous Function Blocklist:** Inspects all `exp.Func` / `exp.Anonymous` nodes; blocks `SLEEP`, `BENCHMARK`, `LOAD_FILE`, `GET_LOCK`, `RELEASE_LOCK`.
6. **Row-Cap Enforcement:** If the top-level query lacks a `LIMIT` clause or specifies a limit `> 500`, mutates the AST via `ast.limit(100)` before transpiling back with `ast.sql(dialect="mysql")`.

---

## 6. LLM Resilience & Multi-Provider Failover (`agent/llm_client.py`)
* **Primary Model:** `ChatGoogleGenerativeAI(model="gemini-2.5-flash", temperature=0)`
* **Fallback Model:** `ChatGroq(model="llama-3.3-70b-versatile", temperature=0)`
* **Failover Logic:** Wrapped in `tenacity` retrying transient HTTP `429` / `503` / timeout errors once with exponential jitter (`wait_exponential_jitter(initial=1, max=4)`). If primary raises an API rate-limit or availability error, catches cleanly and invokes the Groq fallback client, setting `model_used="groq/llama-3.3-70b-versatile"`.

---

## 7. API Endpoints & Auth Contracts (`api/` & `auth/`)
* `POST /api/auth/login` — Body `{"username": str, "password": str}` -> returns `{"access_token": str, "token_type": "bearer", "role": str}`.
* `GET /api/schema` *(Requires `get_current_user`)* — Returns metadata for the 6 allowlisted analytics tables.
* `POST /api/ask` *(Requires `get_current_user`)* — Body `{"question": str}` (3–500 chars) -> runs LangGraph pipeline, logs to `audit_logs`, returns `{"status": str, "rows": list[dict], "chart_config": dict, "insight": str, "trace": dict, "error": str | None}`.
* `GET /api/admin/audit-logs` *(Requires `require_admin` — returns `403` for `analyst`)* — Returns latest 50 rows from `audit_logs`.
* `GET /api/admin/security-events` *(Requires `require_admin` — returns `403` for `analyst`)* — Returns rows from `audit_logs` where `status = 'blocked'`.
* `GET /api/health` — Public health check pinging MySQL connectivity (`{"status": "ok", "db_connected": true}`).