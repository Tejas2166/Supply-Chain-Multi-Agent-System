# End-to-End Implementation Plan

## 1. Source of Truth

Use `.prompts/supply_chain_multi_agent_prompt-v2.md` as the controlling requirements document.
The earlier prompt is retained only as supporting context; no conflicting requirement from it overrides v2.

## 2. Requirements Analysis

### Functional outcomes

- Ingest disruption events and run supplier-risk analysis.
- Forecast short-term demand and detect inventory shortages.
- Optimize purchase quantities across eligible suppliers with OR-Tools.
- Require explicit analyst/procurement-manager approval before a PO is executed.
- Display risk, runway, allocation, token usage, and agent traces in React.

### Non-functional constraints

- Target fewer than 450 LLM output/prompt tokens per workflow run.
- LLM calls are limited to two per workflow run, including retries. The prompt also requests one extraction retry; implementation must reconcile this by reserving the call budget and falling back to a template when it is exhausted.
- Alert parsing must use a keyword gate and SHA-256 cache.
- All numerical decisions must come from deterministic ML, NumPy, or OR-Tools logic.
- Llama responses must be schema-validated and fall back safely.
- PostgreSQL is primary; SQLite is an allowed fallback.
- MongoDB is used for alerts/cache; local JSON is an allowed fallback.
- Docker Compose must support one-command local startup.
- Synthetic data must be reproducible with `seed=42`.

### Required demo scenarios

| Scenario | Expected behavior | Token target |
|---|---|---:|
| A - Minor delay | Inventory absorbs disruption; end after inventory check | `< 120` |
| B - Port strike | Risk exceeds threshold; two-vendor PO plan reaches approval | `< 300` |
| C - Capacity spike | Solver reports infeasible; return graceful partial recommendation | `< 300` |

## 3. Target Architecture

```mermaid
flowchart LR
  UI[React Control Tower] --> API[FastAPI]
  API --> G[LangGraph Workflow]
  G --> R[Supplier Risk Node]
  R -->|risk < 0.30| END1[Low-risk monitoring]
  R -->|risk >= 0.30| I[Inventory Impact Node]
  I -->|shortage <= 0| END2[Buffer absorbed]
  I -->|shortage > 0| P[Procurement Optimization Node]
  P --> HITL[Human Approval Interrupt]
  HITL -->|approve| EX[Execute PO Node]
  HITL -->|reject| END3[Rejected]
  R --> PG[(PostgreSQL)]
  R --> MG[(MongoDB / JSON)]
  I --> PG
  P --> PG
  G --> AUDIT[Audit Logs]
```

### State and persistence

- Use a compact `SupplyChainState` `TypedDict`.
- Persist workflow state with a checkpointer before PO execution.
- Store structured master data and POs in SQLAlchemy models.
- Store raw alerts and SHA-256 extraction cache in MongoDB or JSON fallback.
- Store trace metrics in `workflow_audit_logs`.

## 4. Implementation Phases

### Phase 1 - Repository and contracts

**Status: Partially complete.** Scaffold, manifests, contracts, and Compose startup are verified; configuration defaults still require broader validation.

Create the runnable project structure, environment template, Docker Compose services, and shared Pydantic schemas.

Deliverables:

- `docker-compose.yml`
- `.env.example`
- backend and frontend package manifests
- FastAPI application shell
- state and API schemas

Exit criteria:

- Containers build or services start independently.
- Swagger is available.
- Configuration has validated defaults and no committed secrets.

### Phase 2 - Data and deterministic models

**Status: Partially complete.** BOM-linked demand forecasting, synthetic delivery-history risk training, dated receipts, cross-process JSON fallback tests on Windows and Linux, and MongoDB/PostgreSQL integration are verified. Production-data validation remains.

Create SQLAlchemy models, seed data, document-cache fallback, and ML training/inference modules.

Deliverables:

- Suppliers, SKUs, inventory, BOM, supplier metrics, open POs, and contract models.
- Reproducible `seed=42` fixture data.
- Demand regressor and risk classifier.
- Realistic test data for all three scenarios.

Exit criteria:

- Database can be seeded and reset.
- Forecast and risk inference return Pydantic-valid values.
- Alert and cache operations are deterministic.

### Phase 3 - LangGraph workflow

**Status: Partially complete.** Nodes, persistent checkpoints and drafts, and exact template-mode scenarios exist. Recovery and same-process concurrent decisions are tested with SQLite and PostgreSQL; multi-host behavior remains unverified.

Implement the three agent nodes, gates, early exits, retry fallback, and HITL pause.

Deliverables:

- Supplier risk node.
- Inventory impact node.
- Procurement node.
- Conditional routing.
- Approval and execution nodes.
- Trace and token metrics.

Exit criteria:

- Scenario A ends after inventory.
- Scenario B reaches `PENDING_APPROVAL`.
- Scenario C reaches `INFEASIBLE` without crashing.
- Approval endpoint is role-gated.

### Phase 4 - Optimization and guardrails

**Status: Partially complete.** Solver allocation verification, partial recommendations, modification checks, explicit unknown-delay rejection, and unknown-token accounting are implemented. The latest live A/B/C run met the individual token targets, but they are not hard guarantees; multi-host and network-filesystem behavior remain unverified.

Implement the semi-continuous OR-Tools MILP, fallback, and explanation verification.

Constraints:

- Quantity is either zero or at least MOQ.
- Quantity cannot exceed supplier capacity.
- Lead time must meet the maximum acceptable delay.
- Total quantity must cover the shortage or solver must report infeasible.

Guardrails:

- Pydantic validates every LLM JSON response.
- Failed extraction retries once, then uses deterministic extraction.
- Solver totals are authoritative.
- Explanation claims are checked against solver output.

### Phase 5 - React control tower

**Status: Partially complete.** The redesigned dashboard builds; browser checks covered custom alerts, role gating, modification, rejection, invalid-duration feedback, narrow layout, page reload, and approval of a pending draft after backend restart. Not all error and recovery states have been browser-tested.

Build the control tower and approval flow with concise components.

Deliverables:

- Risk monitor.
- Inventory runway chart.
- Approval card.
- Agent trace log.
- Token usage badge.
- Scenario trigger controls.

Exit criteria:

- Reviewers can approve, reject, or modify an existing draft PO.
- UI reflects actual backend state and audit metrics.
- No fabricated demo values are shown; scenario data comes from seed-backed APIs.

### Phase 6 - Tests and validation

**Status: In progress.** Fifty-three isolated backend tests pass locally and in the backend container. Compose startup, database readiness, scenarios, PostgreSQL recovery/concurrency, and MongoDB persistence were checked. The latest live Ollama A/B/C run used 99/216/240 measured tokens, respectively; C used fallback after invalid categories.

Test modules and workflows with pytest and focused frontend checks.

Minimum tests:

- Pydantic extraction success and malformed JSON fallback.
- SHA-256 cache hit behavior.
- Risk early exit.
- Inventory early exit.
- OR-Tools feasible PO split.
- OR-Tools infeasible result.
- MOq, capacity, and lead-time constraints.
- Math verifier mismatch replacement.
- Role-gated approval.
- Scenario A/B/C end-to-end behavior.

Exit criteria:

- Targeted tests pass.
- A demo run can complete with `USE_LLM=false`.
- Measured Ollama scenarios meet the targets; transport failures and arbitrary model responses prevent an unconditional guarantee.

## 5. Remaining Milestone Sequence

1. Validate production-quality inputs and model limitations; repeat live token measurements and test remaining browser error/recovery states.
2. Verify multi-host recovery and network-filesystem locking if required for deployment, and design fallback replay if needed.

## 6. Initial Decisions

- v2 is authoritative.
- Use Python 3.11-compatible dependencies.
- Use SQLite for the simplest local fallback and PostgreSQL for Docker mode.
- Use JSON alert storage for fallback instead of a second database service dependency.
- Keep frontend to the requested Vite/React/Tailwind/Recharts stack.
- Prefer model-backed binary/classification outputs but guarantee deterministic fixture behavior.
- Treat no shortage, low risk, and rejected approvals as terminal workflow states.

## 7. Repository Targets

- `backend/app/main.py`
- `backend/app/config.py`
- `backend/app/schemas/`
- `backend/app/db/`
- `backend/app/ml/`
- `backend/app/optimization/`
- `backend/app/agents/`
- `backend/app/guardrails/`
- `backend/tests/`
- `frontend/src/App.jsx`
- `frontend/src/components/`
- Docker and project documentation at repository root
