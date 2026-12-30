import asyncio
import logging
import requests
from contextlib import asynccontextmanager, closing
from copy import deepcopy
from datetime import date, timedelta

from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, update
from app.db.database import Base, engine, SessionLocal
from app.db.models import AuditLog, CheckpointSync, InboundReceipt, Inventory, PurchaseOrder, SKU, Supplier, SupplierContract, SupplierMetric, WorkflowRecord
from app.config import ALPHA, BETA, MAX_ACCEPTABLE_DAYS, USE_LLM, OLLAMA_URL, OLLAMA_MODEL
from app.optimization.procurement_solver import solve_procurement, verify_allocation
from app.optimization.suppliers import eligible_supplier_inputs
from app.ml.models import InsufficientHistoryError
from app.guardrails.safety import MissingDelayError
from app.db.seed import seed_database, SCENARIOS
from app.agents.graph import run_workflow
from app.agents.reconciliation import RECOVERY_ERRORS, backfill_terminal_decisions, reconcile_pending, try_reconcile_checkpoint
from app.schemas.contracts import TriggerRequest, ApprovalRequest

Base.metadata.create_all(engine)
seed_database(reset=False)

logger = logging.getLogger(__name__)
RECONCILIATION_INTERVAL_SECONDS = 5

async def reconciliation_worker(stop: asyncio.Event):
    while not stop.is_set():
        try:
            await asyncio.to_thread(reconcile_pending)
        except RECOVERY_ERRORS:
            logger.exception("Could not scan pending checkpoint reconciliations")
        try:
            await asyncio.wait_for(stop.wait(), timeout=RECONCILIATION_INTERVAL_SECONDS)
        except asyncio.TimeoutError:
            continue

@asynccontextmanager
async def lifespan(app: FastAPI):
    await asyncio.to_thread(backfill_terminal_decisions)
    await asyncio.to_thread(reconcile_pending)
    stop = asyncio.Event()
    worker = asyncio.create_task(reconciliation_worker(stop))
    try:
        yield
    finally:
        stop.set()
        await worker

app = FastAPI(title="Supply Chain Multi-Agent System", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

@app.get("/api/v1/health")
def health():
    return {"status": "ok", "llm_template_fallback": True}

@app.get("/api/v1/runtime")
def runtime():
    if not USE_LLM:
        return {"mode": "template", "model": OLLAMA_MODEL}
    try:
        response = requests.get(f"{OLLAMA_URL}/api/tags", timeout=2)
        response.raise_for_status()
        models = response.json().get("models", [])
        available = any(item.get("name") == OLLAMA_MODEL for item in models)
    except (requests.RequestException, ValueError, AttributeError) as exc:
        logger.warning("Ollama status unavailable: %s", exc)
        available = False
    return {"mode": "ollama" if available else "unavailable", "model": OLLAMA_MODEL}

@app.get("/api/v1/sources")
def sources():
    with closing(SessionLocal()) as db:
        rows = db.execute(
            select(SupplierContract, Supplier, SKU)
            .join(Supplier, SupplierContract.supplier_id == Supplier.id)
            .join(SKU, SupplierContract.sku_id == SKU.id)
            .where(Supplier.active == 1)
            .order_by(SKU.id, Supplier.id)
        ).all()
        return [{"sku_id": sku.id, "sku_name": sku.name, "supplier_id": supplier.id,
                 "supplier_name": supplier.name, "region": supplier.region}
                for _, supplier, sku in rows]

@app.get("/api/v1/scenarios")
def scenarios():
    return [{"id": key, **value} for key, value in SCENARIOS.items()]

@app.post("/api/v1/workflows/trigger")
def trigger(request: TriggerRequest):
    trigger_data = request.model_dump()
    if request.scenario:
        scenario = SCENARIOS[request.scenario]
        trigger_data.update({
            "sku_id": scenario["sku_id"],
            "supplier_id": scenario["supplier_id"],
            "alert_text": scenario["alert_text"],
            "region": scenario["region"],
        })
    with closing(SessionLocal()) as db:
        supplier = db.get(Supplier, trigger_data["supplier_id"])
        if not supplier or not supplier.active or not db.get(SKU, trigger_data["sku_id"]):
            raise HTTPException(422, "Unknown or inactive supplier or SKU")
        if not db.get(SupplierContract, (trigger_data["supplier_id"], trigger_data["sku_id"])):
            raise HTTPException(422, "Supplier does not supply this SKU")
        if trigger_data["region"] and trigger_data["region"].casefold() != supplier.region.casefold():
            raise HTTPException(422, "Alert region does not match the supplier")
    try:
        state = run_workflow(trigger_data)
    except (InsufficientHistoryError, MissingDelayError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return state

@app.get("/api/v1/workflows")
def list_workflows():
    with closing(SessionLocal()) as db:
        records = db.scalars(select(WorkflowRecord)).all()
        return [workflow_response(db, record) for record in records]

def workflow_response(db, record):
    state = dict(record.state)
    state["revision"] = record.revision
    sync = db.get(CheckpointSync, record.thread_id)
    if sync:
        state["checkpoint_sync"] = sync.status
    return state

@app.get("/api/v1/workflows/{thread_id}")
def get_workflow(thread_id: str):
    with closing(SessionLocal()) as db:
        record = db.get(WorkflowRecord, thread_id)
        if not record:
            raise HTTPException(404, "Workflow not found")
        sync = db.get(CheckpointSync, thread_id)
        pending = sync is not None and sync.status == "PENDING"
    if pending:
        try_reconcile_checkpoint(thread_id)
    with closing(SessionLocal()) as db:
        return workflow_response(db, db.get(WorkflowRecord, thread_id))

@app.post("/api/v1/workflows/{thread_id}/approve")
def approve(thread_id: str, request: ApprovalRequest, response: Response, x_role: str = Header(..., alias="X-Role")):
    if x_role not in {"Procurement_Manager", "Procurement Manager"}:
        raise HTTPException(403, "Procurement_Manager role required")
    with closing(SessionLocal()) as db, db.begin():
        claimed = db.execute(update(WorkflowRecord).where(
            WorkflowRecord.thread_id == thread_id, WorkflowRecord.status == "PENDING_APPROVAL",
            WorkflowRecord.revision == request.expected_revision
        ).values(revision=WorkflowRecord.revision + 1))
        if claimed.rowcount != 1:
            if not db.get(WorkflowRecord, thread_id):
                raise HTTPException(404, "Workflow not found")
            raise HTTPException(409, "Workflow is no longer pending or its revision has changed")
        record = db.get(WorkflowRecord, thread_id)
        state = deepcopy(record.state)
        state["revision"] = record.revision
        plan = state["procurement_plan"]
        orders = db.scalars(select(PurchaseOrder).where(
            PurchaseOrder.thread_id == thread_id, PurchaseOrder.status == "PENDING_APPROVAL"
        )).all()
        if not plan or not orders or len(orders) != len(plan["splits"]):
            raise HTTPException(409, "Pending purchase orders are missing")
        if request.action == "MODIFIED":
            if request.quantity is None:
                raise HTTPException(422, "A modified quantity is required")
            total = sum(split["qty"] for split in plan["splits"])
            if request.quantity < plan["shortage_qty"] or total <= 0:
                raise HTTPException(422, "Quantity must cover the shortage")
            try:
                suppliers = eligible_supplier_inputs(db, state)
            except InsufficientHistoryError as exc:
                raise HTTPException(422, str(exc)) from exc
            solved = solve_procurement(request.quantity, suppliers, ALPHA, BETA, MAX_ACCEPTABLE_DAYS)
            if solved["status"] != "OPTIMAL" or abs(sum(s["qty"] for s in solved["splits"]) - request.quantity) > 0.01:
                raise HTTPException(422, "Modified quantities violate supplier constraints")
            plan["splits"] = solved["splits"]
            plan["total_cost"] = solved["total_cost"]
            plan["risk_adjusted_score"] = solved["risk_score"]
            state["explanation_brief"] = plan["explanation"] = "Quantities modified by reviewer."
            for order in orders:
                split = next((split for split in plan["splits"]
                              if split["supplier_id"] == order.supplier_id), None)
                if split:
                    order.quantity = split["qty"]
                    order.unit_cost = split["unit_cost"]
                else:
                    order.status = "CANCELLED"
            original_suppliers = {order.supplier_id for order in orders}
            for split in plan["splits"]:
                if split["supplier_id"] not in original_suppliers:
                    db.add(PurchaseOrder(thread_id=thread_id, sku_id=plan["sku_id"],
                                         supplier_id=split["supplier_id"], quantity=split["qty"],
                                         unit_cost=split["unit_cost"], status="PENDING_APPROVAL"))
        else:
            if request.action == "APPROVED":
                try:
                    suppliers = eligible_supplier_inputs(db, state)
                    verify_allocation(plan["splits"], suppliers, plan["shortage_qty"], MAX_ACCEPTABLE_DAYS)
                except (InsufficientHistoryError, ValueError) as exc:
                    raise HTTPException(409, f"Draft allocation is no longer valid: {exc}") from exc
                quantities = {split["supplier_id"]: split for split in plan["splits"]}
                if any(order.supplier_id not in quantities
                       or abs(order.quantity - quantities[order.supplier_id]["qty"]) > 0.001
                       or order.unit_cost != quantities[order.supplier_id]["unit_cost"] for order in orders):
                    raise HTTPException(409, "Purchase order drafts do not match the reviewed allocation")
            state["final_status"] = request.action
            plan["po_status"] = request.action
            for order in orders:
                order.status = request.action
            if request.action == "APPROVED":
                inv = db.get(Inventory, plan["sku_id"])
                if inv is None:
                    raise HTTPException(409, "Inventory not found")
                db.execute(update(Inventory).where(Inventory.sku_id == plan["sku_id"]).values(
                    open_po_qty=Inventory.open_po_qty + sum(order.quantity for order in orders)))
                for order in orders:
                    split = next(split for split in plan["splits"] if split["supplier_id"] == order.supplier_id)
                    db.add(InboundReceipt(purchase_order_id=order.id, sku_id=plan["sku_id"],
                                          expected_date=date.today() + timedelta(days=split["lead_time"]),
                                          quantity=order.quantity, status="SCHEDULED"))
        state["human_approval_status"] = request.action
        state["reviewer_notes"] = request.notes
        trace = {"node": "human_approval", "latency_ms": 0, "prompt_tokens": 0,
                 "completion_tokens": 0, "cache_hit": False, "status": request.action}
        state["trace"].append(trace)
        record.state = state
        record.status = state["final_status"]
        db.add(AuditLog(thread_id=thread_id, node="human_approval", latency_ms=0, status=request.action))
        if request.action in {"APPROVED", "REJECTED"}:
            db.add(CheckpointSync(thread_id=thread_id, status="PENDING"))
    if request.action in {"APPROVED", "REJECTED"}:
        sync_status = try_reconcile_checkpoint(thread_id)
        state = dict(state, checkpoint_sync=sync_status)
        if sync_status != "SYNCED":
            response.status_code = 202
    return state
