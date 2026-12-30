# Project Memory

## Governing Requirements

- Source of truth: `.prompts/supply_chain_multi_agent_prompt-v2.md`.
- Use a lightweight, laptop-friendly, open-source stack.
- Keep runtime LLM usage low and deterministic: at most two calls per workflow.
- ML and optimization must do the numerical work; the LLM only extracts or explains.
- No fake supplier metrics or fabricated API responses.
- Synthetic fixtures must use `seed=42`.
- Human approval is mandatory before PO execution.

## Architecture Decisions

- LangGraph owns the workflow and HITL state transitions.
- FastAPI exposes trigger, approval, status, scenario, and audit endpoints.
- PostgreSQL or SQLite stores relational state.
- MongoDB or local JSON stores alerts and cache records.
- Scikit-learn handles demand and risk inference.
- OR-Tools handles procurement quantities and constraints.
- Ollama is optional; deterministic template fallbacks must run end-to-end.

## Token Strategy

- Gate 1 requires both a disruption keyword and active supplier/SKU relevance.
- Cache extracted alert JSON by SHA-256.
- Extraction output is limited to `120` tokens.
- Explanation output is limited to `160` tokens.
- Target is below `450` total tokens per run.
- Scenario A targets fewer than 120 total tokens; the most recent live Ollama run met this target, but it is not guaranteed.
- Scenario B may use extraction and explanation calls.
- Scenario C must not invoke unnecessary explanation calls.

## Guardrails

- Pydantic v2 validates schemas.
- Malformed extraction retries once and then falls back to deterministic parsing.
- Matched disruption alerts need one unambiguous whole-number duration in days; unknown durations are rejected, not invented.
- Solver output is rechecked for quantity, MOQ, capacity, and lead time.
- Explanation totals must match the solver within `0.01`.
- The final approval endpoint requires `X-Role: Procurement_Manager` for approval or modification.

## Data and State

- Main state: `SupplyChainState`.
- Risk threshold for early exit: `0.30`.
- Inventory threshold: shortage quantity greater than zero.
- Approval states: `PENDING`, `APPROVED`, `REJECTED`, `MODIFIED`.
- PO draft state before approval: `PENDING_APPROVAL`.
- Audit fields: prompt tokens, completion tokens, cache hit, latency, solver status.

## Current Status

- Requirements analyzed.
- Implementation plan created.
- Backend, three demo scenarios, React UI, Docker configuration, and tests implemented.
- Backend suite passes 53 isolated tests locally and in the backend container, including independent synthetic datasets and concurrent JSON fallback writers.
- Frontend production build passes.
- Ollama runtime is installed and `llama3.2:3b` is downloaded once.
- Backend and frontend dependencies are restored and verified.
- Docker Desktop runs on WSL; Compose starts PostgreSQL, MongoDB, backend, and frontend with readiness checks.
- Checkpoint recovery uses a relational transactional queue; interruption and same-process concurrency tests pass on SQLite and PostgreSQL, but multi-host behavior remains unverified.
- Synthetic data is demonstrative and risk outputs are not calibrated for real procurement. Existing databases are not backfilled with BOM or training history.
- Local JSON fallback coordinates cooperating processes sharing a lock file on a filesystem that supports advisory locks; network-filesystem and multi-host behavior are unverified, and records are not synchronized back to MongoDB.
- The latest isolated Docker-to-Ollama A/B/C run used 99/216/240 measured tokens respectively; C fell back after two invalid category responses. Arbitrary future runs are not guaranteed to meet the targets.
- The redesigned dashboard uses actual API data; the role switch and credentials are demo-only and provide no production authentication.
