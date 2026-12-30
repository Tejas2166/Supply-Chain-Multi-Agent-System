# Supply Chain Multi-Agent Risk System

## Run locally

```bash
cd backend
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` and API docs at `http://localhost:8000/docs`.

The default is `USE_LLM=false` for a zero-token demo. To enable Ollama in PowerShell, set `$env:USE_LLM='true'` before starting the API and ensure `llama3.2:3b` is installed. Configuration is read from environment variables; `.env.example` is a reference and is not loaded automatically.

Workflows and draft POs are stored in the relational database, and graph checkpoints use `CHECKPOINT_PATH` (default `workflow_checkpoints.db`). Keep both databases to resume pending workflows. Synthetic scenarios, BOMs, production history, and supplier-delivery labels are seeded only into an empty database; existing databases are not backfilled and workflows without required history return HTTP 422. Use a separate empty `DATABASE_URL` to try the latest fixtures without altering existing data. The synthetic risk model is a demonstration, not calibrated evidence for real procurement.

Matched disruption alerts must state one unambiguous whole-number delay in days, such as `port delay for 12 days` or `three-day port delay`; unknown, fractional, or range durations are rejected with HTTP 422 rather than guessed. When LLM parsing fails, the same stated duration is used by the deterministic fallback. Previously cached or saved workflow results are not retroactively corrected.

Approved orders create dated incoming receipts. Older aggregate open-order quantities without dates are shown separately and excluded from projected availability. MongoDB failures fall back to local JSON; cooperating processes sharing the same lock file are coordinated on a filesystem that supports advisory locks. Network filesystem and multi-host behavior are unverified, and fallback records are not replayed to MongoDB.

`X-Role` is a demonstration-only header, not authentication. Do not expose this application to untrusted users.

### Approval and recovery

The approval endpoint requires `expected_revision` from the latest workflow response, for example `{"action":"APPROVED","expected_revision":0}`. A stale revision returns HTTP 409; reload the workflow before making a new decision. Modification also requires `quantity` and a later explicit approval.

Decisions and checkpoint-recovery requests are committed together in the relational database. A decision normally returns `checkpoint_sync: "SYNCED"`; HTTP 202 with `"PENDING"` means the decision was saved but the graph checkpoint still needs recovery. The server retries pending work on startup and periodically, and a workflow GET also attempts recovery. Do not retry a saved decision as if it failed; inspect the workflow status instead. Missing or inconsistent checkpoints remain pending and require investigation or restoration from backup.

Use a checkpoint SQLite file separate from the application database, and preserve both. Recovery and same-process concurrent decisions have been checked with SQLite and PostgreSQL; multi-host deployments have not been verified.

## Verification

- Backend: `cd backend && python -m pytest -q` (isolated temporary databases)
- Frontend: `cd frontend && npm run build`
- API smoke test: `GET /api/v1/health`
- Ollama model smoke test: `ollama list` should show `llama3.2:3b`

## Docker

```bash
docker compose up --build
```

Docker Desktop and its engine must be running. Open `http://localhost:5173` and `http://localhost:8000/docs`. Compose waits for PostgreSQL, MongoDB, and backend health checks and stores databases, graph checkpoints, and local alert fallback data in named volumes. The frontend image installs from the existing npm lockfile, and Docker build contexts exclude local dependencies and databases.

Compose uses demo-only database credentials and exposes database ports; it is intended for a trusted local machine, not production. Stop services with `docker compose stop`; do not remove volumes if data should be retained. Verification created synthetic demo workflows, including a pending Scenario B draft and a separately modified and rejected custom draft.

See `Docker Guidelines.txt` for step-by-step operation and testing, including how to opt into Ollama without downloading the model again.

Current limitations: The latest live Ollama A/B/C run used 99/216/240 measured tokens respectively; C used deterministic fallback after invalid categories. These results do not guarantee future token targets; token usage after a transport failure cannot be measured from a missing response. Multi-host recovery and network-filesystem locking remain unverified.
