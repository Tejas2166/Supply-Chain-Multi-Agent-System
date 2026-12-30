# Implementation Completion Checklist

Checked items identify implemented components or recorded checks, not a claim that the complete system is production-ready.

## Foundation and Dependencies

- [x] Project manifests, `docker-compose.yml`, `.env.example`, and README created.
- [x] Python dependencies installed; `pip check` passed.
- [x] Frontend dependencies installed and production build passed.
- [x] Ollama `llama3.2:3b` downloaded and standalone inference tested.
- [x] Docker Compose build and startup verified with PostgreSQL and MongoDB.
- [x] WSL installed and Docker Desktop verified running after restart.
- [x] PostgreSQL driver installed and Compose configuration validated.
- [x] PostgreSQL, MongoDB, and backend service readiness verified in the container environment.

## Data and Agents

- [x] SQLAlchemy models, seeded demo data, Pydantic contracts, and SHA-256 cache implementation exist.
- [x] Risk classifier, demand regressor, inventory calculations, and OR-Tools solver exist.
- [x] Keyword gate and graph early-exit routing exist.
- [x] Gate checks active supplier, matching region, and a supplier/SKU contract.
- [x] BOM-linked demand and synthetic supplier history feed the models; dated receipts feed inventory projection.
- [x] Focused tests cover forecast weighting, missing history, receipt timing, intermediate stockouts, and overdue receipts.
- [x] Simulated MongoDB failure preserves alerts and cache locally.
- [x] Verify real MongoDB alert/cache persistence across container recreation.
- [x] Verify concurrent JSON fallback writes across processes on Windows and in the Linux container.
- [ ] Validate model quality and calibration using representative labeled production data.

## Procurement and Human Approval

- [x] MILP includes shortage, MOQ, capacity, and lead-time constraints.
- [x] API and dashboard expose approval, rejection, and quantity-modification controls.
- [x] Independently check returned allocations for eligibility, MOQ, capacity, totals, and lead-time limits.
- [x] Test adjusted lead times and supplier risk inputs using distinct synthetic historical data.
- [ ] Validate adjusted lead times and supplier risk inputs against representative real historical data.
- [x] Produce a partial-fulfillment recommendation when full fulfillment is infeasible.
- [x] Persist pending draft POs and graph checkpoints; verify a pending checkpoint in a new process.
- [x] Require explicit approval after a modification; reject duplicate approval in the tested flow.
- [x] Test simultaneous decisions and checkpoint interruption/recovery with SQLite.
- [x] Reject stale approval revisions and safely retry checkpoint reconciliation.
- [x] Modified and approved allocations are reoptimized or independently verified against current supplier constraints.
- [x] SQLite API tests cover approval, rejection, modification, and audit records; browser checks cover modification, rejection, and reload.
- [x] Reload and approve a pending SQLite draft in the browser after a backend restart.
- [x] Validate simulated checkpoint interruption and same-process competing decisions with PostgreSQL.
- [ ] Validate multi-host checkpoint recovery and concurrency.
- [x] Document that the client-supplied `X-Role` header is a demo-only gate, not authentication.

## LLM and Observability

- [x] Extraction uses Pydantic validation, a retry, and deterministic fallback.
- [x] Extraction and explanation requests specify output caps; template mode exists.
- [x] Trace records include latency, token counters, cache hits, and solver status.
- [x] Count extraction retries against the two-call workflow limit.
- [x] Account for unavailable token counts from transport failures and display unknown usage.
- [x] Generate explanation text only from solver facts, using a deterministic template when response validation fails.
- [x] Test malformed extraction, offline fallback, cache behavior, and live Ollama A/B/C runs.
- [x] Meet the live Scenario A `<120` token target in the latest measured run: 99 tokens.
- [x] Verify the revised explanation ordering and repeated-extraction cache hit in an isolated live-Ollama Docker run.
- [ ] Guarantee scenario token targets across arbitrary LLM responses and transport failures.

## Frontend

- [x] Risk panel, inventory chart, approval card, trace view, scenario buttons, and token badge exist.
- [x] Verify template-mode A/B/C rendering and B approval in an isolated browser session.
- [x] Verify rejection, modification, and saved-state page reload in an isolated browser.
- [x] Display request failures and unknown token counts; reload selected workflows from the backend.
- [x] Verify a full backend restart and pending-draft approval in an isolated browser.
- [x] Refresh the responsive dashboard and verify role gating, a custom alert, a modified/rejected synthetic draft, trace expansion, and invalid-duration feedback.
- [ ] Verify all error/recovery states in a browser.

## Demo Acceptance

- [x] Template-mode Scenario A ends after inventory with `BUFFER_ABSORBED` and fewer than 120 tokens.
- [x] Template-mode Scenario B reaches a two-backup-vendor draft PO and uses fewer than 300 tokens.
- [x] Template-mode Scenario C reports `INFEASIBLE` and includes partial sourcing quantities.
- [x] All three scenarios pass focused API tests in template mode using a fresh synthetic database.
- [x] Latest isolated Docker-to-Ollama A/B/C run met scenario targets: 99/216/240 measured tokens, respectively. Scenario C used deterministic extraction fallback.

## Recorded Verification

- [x] Backend suite: 53 tests passed locally and in the backend container, including distinct synthetic datasets, cross-process fallback writes, and foreign-key enforcement.
- [x] Frontend production build passed.
- [x] API health and Scenario B trigger smoke test passed.
- [x] Focused tests assert the required template-mode A/B/C outcomes.
- [x] Focused live-browser smoke test passed for scenario triggers and approval.
- [x] Docker Compose smoke test passes for A/B/C, PostgreSQL drafts, MongoDB alert/cache records, checkpoint persistence, and browser display.
