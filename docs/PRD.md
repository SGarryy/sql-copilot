# Product Requirements Document (PRD): SQL Copilot

## 1. Overview & Problem Statement
**SQL Copilot** is a read-only Business Intelligence (BI) and Text-to-SQL analytics assistant built on **FastAPI**, **LangGraph**, **sqlglot**, and **MySQL**.

Naive natural-language-to-SQL prototypes fail in real analytics environments due to three recurring issues:
1. **Schema Hallucinations:** Dumping large database schemas into a prompt causes LLMs to invent non-existent columns or pick wrong join keys.
2. **Brittle Single-Shot Execution:** Minor dialect mistakes (e.g., invalid `GROUP BY` aliases or date functions) crash the request instead of self-correcting from database error feedback.
3. **Prompt Injection & Destructive Queries:** Passing user prompts directly to SQL execution risks `DROP`, `DELETE`, `UPDATE`, or unauthorized system-table access (`information_schema`, `users`).

**Goal:** Deliver a safe, self-healing, role-protected natural-language analytics service that converts English questions into verified read-only MySQL queries, executes them within strict resource bounds, and returns structured tabular data, chart configurations, and concise narrative insights.

---

## 2. Target Users & Access Control (RBAC)
The system enforces server-side Role-Based Access Control (RBAC) via signed JWT tokens. Client-side URL changes or direct API calls to restricted routes are rejected by FastAPI with `401 Unauthorized` or `403 Forbidden`.

| Role | Capabilities | Restricted Actions |
| :--- | :--- | :--- |
| **`analyst`** | • Log in and receive signed JWT (`role: analyst`)<br>• View allowed analytics schema metadata (`GET /api/schema`)<br>• Ask natural-language analytics questions (`POST /api/ask`)<br>• View returned data rows, auto-chart specs, narrative insights, and execution trace | • Cannot access `/api/admin/*` routes (`403 Forbidden`)<br>• Cannot execute any write/DDL SQL statement<br>• Cannot query `users`, `audit_logs`, or `information_schema` |
| **`admin`** | • All `analyst` capabilities<br>• Inspect query audit logs and execution metrics (`GET /api/admin/audit-logs`)<br>• Inspect blocked prompt-injection and guardrail violations (`GET /api/admin/security-events`) | • Analytics agent still executes strictly via the read-only MySQL connection |

---

## 3. Functional Requirements

### FR-1: Schema Linking
* Given a user question, the agent selects only the relevant subset of tables (top 2–3 core tables plus required foreign-key bridge tables) from the 6 analytics tables before prompting the LLM.

### FR-2: Structured SQL Generation & Self-Healing Loop
* The agent generates valid MySQL `SELECT` queries using structured JSON output (`{"sql": str, "explanation": str}`).
* If MySQL returns a syntax, unknown-column, or timeout error during execution, a LangGraph conditional edge routes the broken SQL and exact MySQL error message to a repair node for up to **3 retry attempts** (`max_retries = 3`).
* Guardrail/security violations **do not** trigger retries; they terminate immediately and log a security event.

### FR-3: Deterministic Read-Only Guardrails
* Every generated SQL query passes through a deterministic `sqlglot` AST validator before touching MySQL.
* Queries must be a single `SELECT` (or `UNION` of `SELECT`s), reference only allowlisted analytics tables, contain zero write/DDL/admin commands, block expensive DoS functions (`SLEEP`, `BENCHMARK`, `LOAD_FILE`), and enforce a maximum row cap (`LIMIT 100`).

### FR-4: Analytics Output & Execution Trace
* Every successful `POST /api/ask` response returns:
  * `rows`: Query result records (capped at 100).
  * `chart_config`: Lightweight chart metadata (`type`: `bar` | `line` | `table`, `x_key`, `y_key`) inferred from column types.
  * `insight`: A concise 2-sentence executive summary grounded strictly in the returned rows.
  * `trace`: `generated_sql`, `linked_tables`, `retries_used`, `latency_ms`, and `model_used`.

### FR-5: Audit Logging & Lightweight Web UI
* Every query attempt (allowed, repaired, failed, or blocked) is recorded in `audit_logs`.
* FastAPI serves a lightweight single-page dashboard (`frontend/index.html`) supporting login, question submission, SQL trace inspection, table/chart rendering, and an admin audit view.

---

## 4. Non-Functional & Resilience Requirements

* **NFR-1 — LLM Provider Failover:** Primary inference uses **Gemini 2.5 Flash**. On HTTP `429` (rate limit) or `503` (service unavailable), the client retries once with jitter via `tenacity` and automatically fails over to **Groq (`llama-3.3-70b-versatile`)**, recording `model_used` in the trace.
* **NFR-2 — Query & Input Bounds:**
  * User question input is validated via Pydantic (`min_length=3`, `max_length=500`).
  * MySQL query execution timeout is strictly capped at `3000 ms` (`MAX_EXECUTION_TIME=3000`).
  * Result sets are capped at `100` rows via AST `LIMIT` enforcement.
* **NFR-3 — Defense-in-Depth Database Privileges:** Analytics queries execute exclusively over a dedicated `readonly_agent` MySQL account granted `SELECT` privilege only on the 6 analytics tables.
* **NFR-4 — Codebase Style & Maintainability:** Clean, modular, student-authentic Python architecture with explicit type hints, concise functions, and zero unnecessary framework abstractions.

---

## 5. Out of Scope
* Data mutation (`INSERT`, `UPDATE`, `DELETE`, `ALTER`, `DROP`) via natural language.
* Unstructured document RAG / vector embeddings (covered in a separate repository).
* Multi-tenant organization management, OAuth SSO, or payment processing.

---

## 6. Acceptance Criteria (Definition of Done)
1. **Security & RBAC Test Suite (`pytest`):** 100% pass rate verifying that `DROP`/`DELETE`/`UPDATE`, stacked queries (`;`), `information_schema` lookups, and non-admin requests to `/api/admin/*` are deterministically blocked.
2. **Offline Evaluation Benchmark (`eval/run_eval.py`):** Reproducible 25-query benchmark comparing **Single-Shot SQL Generation** vs. **Self-Healing LangGraph Agent**, outputting execution accuracy (%) and average latency (ms) via `pandas`.
3. **End-to-End Local Run:** Application boots cleanly with `uvicorn`, connects to local MySQL `sql_copilot_db`, and serves both API endpoints and the web UI without unhandled exceptions.