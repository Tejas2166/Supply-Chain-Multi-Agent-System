import time
import uuid
import requests
import sqlite3
import logging
from datetime import date
from contextlib import closing
from typing import TypedDict
from app.db.database import SessionLocal
from app.db.models import Supplier, SKU, Inventory, InboundReceipt, SupplierContract, SupplierMetric, PurchaseOrder, AuditLog, TokenUsageGap, WorkflowRecord
from sqlalchemy import select
from app.db.seed import SCENARIOS
from app.db.cache import AlertCache
from app.ml.models import forecast_demand, calculate_risk, InsufficientHistoryError
from app.ml.inventory import project_inventory
from app.optimization.procurement_solver import solve_procurement
from app.optimization.suppliers import eligible_supplier_inputs
from app.guardrails.safety import has_disruption, extract_alert, explanation_template, verify_explanation
from app.schemas.contracts import InventoryImpact, SupplierRisk
from app.config import USE_LLM, OLLAMA_URL, OLLAMA_MODEL, ALPHA, BETA, MAX_ACCEPTABLE_DAYS, CHECKPOINT_PATH
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import StateGraph, END

class SupplyChainState(TypedDict, total=False):
    thread_id: str
    revision: int
    trigger_event: dict
    supplier_risks: list
    inventory_impact: dict | None
    procurement_plan: dict | None
    explanation_brief: str
    human_approval_status: str
    token_metrics: dict
    trace: list
    final_status: str
    reviewer_notes: str

cache = AlertCache()
logger = logging.getLogger(__name__)

def add_trace(db, state, node, start, status, prompt=0, completion=0, cache_hit=False, unmeasured=0):
    latency = int((time.perf_counter() - start) * 1000)
    state.setdefault("trace", []).append({
        "node": node, "latency_ms": latency, "prompt_tokens": prompt,
        "completion_tokens": completion, "cache_hit": cache_hit, "status": status,
        "unmeasured_calls": unmeasured,
    })
    metrics = state.setdefault("token_metrics", {"prompt_tokens": 0, "completion_tokens": 0, "cache_hits": 0})
    metrics["prompt_tokens"] += prompt
    metrics["completion_tokens"] += completion
    metrics["cache_hits"] += 1 if cache_hit else 0
    metrics["target_exceeded"] = int(metrics["prompt_tokens"] + metrics["completion_tokens"] >= 450)
    db.add(AuditLog(thread_id=state["thread_id"], node=node, latency_ms=latency,
                    prompt_tokens=prompt, completion_tokens=completion,
                    cache_hit=1 if cache_hit else 0, status=status))
    if unmeasured:
        db.add(TokenUsageGap(thread_id=state["thread_id"], node=node, unmeasured_calls=unmeasured))
    db.commit()

def supplier_risk_node(state: SupplyChainState):
    with closing(SessionLocal()) as db:
        return _supplier_risk_node(state, db)

def _supplier_risk_node(state, db):
    start = time.perf_counter()
    trigger = state["trigger_event"]
    text = trigger.get("alert_text", "")
    relevant_supplier = db.get(Supplier, trigger["supplier_id"])
    relevant_sku = db.get(SKU, trigger["sku_id"])
    contract = db.get(SupplierContract, (trigger["supplier_id"], trigger["sku_id"]))
    matched = (relevant_supplier is not None and bool(relevant_supplier.active)
               and relevant_sku is not None and contract is not None
               and bool(trigger.get("region"))
               and trigger["region"].casefold() == relevant_supplier.region.casefold())
    risks = []
    prompt = completion = calls = unmeasured = 0
    cache_hit = False
    if matched and has_disruption(text):
        extraction, cache_hit, prompt, completion, calls, unmeasured = extract_alert(text, trigger.get("region", ""), cache)
        severity, delay = extraction.sev, extraction.d_days
    else:
        extraction = None
        severity, delay = 1, 0
    supplier = db.get(SupplierMetric, trigger["supplier_id"])
    if not supplier:
        raise InsufficientHistoryError(f"Supplier metrics not found for {trigger['supplier_id']}")
    late, defect = supplier.late_delivery_rate, supplier.defect_rate
    risk = calculate_risk(db, severity, delay, late, defect)
    risks.append(SupplierRisk.model_validate({
        "supplier_id": trigger["supplier_id"], "disruption_probability": risk,
        "disruption_category": extraction.cat if extraction else ("supply" if delay else "none"),
        "severity": severity, "delay_days": delay,
    }).model_dump())
    state["supplier_risks"] = risks
    state["token_metrics"]["llm_calls"] = calls
    state["token_metrics"]["unmeasured_calls"] = unmeasured
    if risk < .30:
        state["final_status"] = "LOW_RISK_MONITORING"
    add_trace(db, state, "supplier_risk_node", start, "LOW_RISK" if risk < .30 else "RISK",
              prompt, completion, cache_hit, unmeasured)
    return state

def low_risk_edge(state: SupplyChainState):
    if all(r["disruption_probability"] < .30 for r in state["supplier_risks"]):
        state["final_status"] = "LOW_RISK_MONITORING"
        return "end"
    return "inventory"

def inventory_impact_node(state: SupplyChainState):
    with closing(SessionLocal()) as db:
        return _inventory_impact_node(state, db)

def _inventory_impact_node(state, db):
    start = time.perf_counter()
    trigger = state["trigger_event"]
    sku = db.get(SKU, trigger["sku_id"])
    inv = db.get(Inventory, trigger["sku_id"])
    if sku is None or inv is None:
        raise InsufficientHistoryError(f"SKU or inventory not found for {trigger['sku_id']}")
    forecast_14, forecast_30 = forecast_demand(db, trigger["sku_id"])
    daily = forecast_14 / 14
    risk = state["supplier_risks"][0]
    adjusted_lead = sku.base_lead_time + risk["delay_days"]
    incoming = db.scalars(select(InboundReceipt).where(
        InboundReceipt.sku_id == sku.id, InboundReceipt.status == "SCHEDULED")).all()
    projection = project_inventory(inv.on_hand, daily, adjusted_lead, sku.safety_buffer,
                                   [(r.expected_date, r.quantity) for r in incoming], date.today())
    shortage = projection["shortage_qty"]
    status = "SHORTAGE_CRITICAL" if shortage > 0 else "BUFFER_ABSORBED"
    state["inventory_impact"] = InventoryImpact.model_validate({
        "sku_id": trigger["sku_id"], "forecast_14d": forecast_14, "forecast_30d": forecast_30,
        "days_of_supply": projection["days_of_supply"], "adjusted_lead_time": adjusted_lead,
        "safety_buffer_days": sku.safety_buffer,
        "shortage_qty": round(shortage, 2), "status": status,
        "projected_stockout_date": projection["projected_stockout_date"],
        "unscheduled_open_po_qty": max(0, inv.open_po_qty - sum(r.quantity for r in incoming)),
    }).model_dump(mode="json")
    if shortage <= 0:
        state["final_status"] = "BUFFER_ABSORBED"
    add_trace(db, state, "inventory_impact_node", start, status)
    return state

def inventory_edge(state: SupplyChainState):
    shortage = state["inventory_impact"]["shortage_qty"]
    if shortage <= 0:
        state["final_status"] = "BUFFER_ABSORBED"
        return "end"
    return "procurement"

def procurement_opt_node(state: SupplyChainState):
    with closing(SessionLocal()) as db:
        return _procurement_opt_node(state, db)

def _procurement_opt_node(state, db):
    start = time.perf_counter()
    trigger = state["trigger_event"]
    impact = state["inventory_impact"]
    suppliers = eligible_supplier_inputs(db, state)
    solved = solve_procurement(impact["shortage_qty"], suppliers, ALPHA, BETA, MAX_ACCEPTABLE_DAYS)
    status = solved["status"]
    template = explanation_template(solved)
    prompt = completion = unmeasured = 0
    explanation = template
    if USE_LLM and status == "OPTIMAL" and state["token_metrics"]["llm_calls"] < 2:
        prompt_text = ('Return JSON only with order as an array of exactly 3 strings: '
                       'allocation, cost, risk. Example: {"order":["allocation","cost","risk"]}. '
                       f'sku={trigger["sku_id"]} qty={impact["shortage_qty"]} '
                       f'suppliers={len(solved["splits"])} cost={solved["total_cost"]}')
        state["token_metrics"]["llm_calls"] += 1
        accounted = False
        try:
            response = requests.post(f"{OLLAMA_URL}/api/generate", json={
                "model": OLLAMA_MODEL, "prompt": prompt_text, "format": "json", "stream": False,
                "options": {"temperature": 0.1, "num_predict": 160},
            }, timeout=20)
            response.raise_for_status()
            body = response.json()
            explanation = verify_explanation(body.get("response", ""), solved)
            if all(isinstance(body.get(key), int) and body[key] >= 0
                   for key in ("prompt_eval_count", "eval_count")):
                prompt = body["prompt_eval_count"]
                completion = body["eval_count"]
            else:
                unmeasured += 1
            accounted = True
        except (requests.RequestException, ValueError) as exc:
            if not accounted:
                unmeasured += 1
            logger.warning("Explanation generation failed; using template: %s", exc)
            explanation = template

    plan = {
        "sku_id": trigger["sku_id"], "shortage_qty": impact["shortage_qty"],
        "splits": solved["splits"], "total_cost": solved["total_cost"],
        "partial_splits": solved.get("partial_splits", []),
        "unfilled_qty": solved.get("unfilled_qty", 0),
        "risk_adjusted_score": solved["risk_score"], "solver_status": status,
        "explanation": explanation,
        "po_status": "PENDING_APPROVAL" if status == "OPTIMAL" else "INFEASIBLE",
    }
    state["procurement_plan"] = plan
    state["explanation_brief"] = explanation
    state["human_approval_status"] = "PENDING"
    state["final_status"] = "PENDING_APPROVAL" if status == "OPTIMAL" else "INFEASIBLE"
    state["token_metrics"]["unmeasured_calls"] += unmeasured
    add_trace(db, state, "procurement_opt_node", start, status, prompt, completion, unmeasured=unmeasured)
    return state

def human_approval_node(state: SupplyChainState):
    return state

def execute_po_node(state: SupplyChainState):
    return state

def build_graph():
    graph = StateGraph(SupplyChainState)
    graph.add_node("supplier_risk_node", supplier_risk_node)
    graph.add_node("inventory_impact_node", inventory_impact_node)
    graph.add_node("procurement_opt_node", procurement_opt_node)
    graph.add_node("human_approval_node", human_approval_node)
    graph.add_node("execute_po_node", execute_po_node)
    graph.set_entry_point("supplier_risk_node")
    graph.add_conditional_edges("supplier_risk_node", low_risk_edge, {"end": END, "inventory": "inventory_impact_node"})
    graph.add_conditional_edges("inventory_impact_node", inventory_edge, {"end": END, "procurement": "procurement_opt_node"})
    graph.add_edge("procurement_opt_node", "human_approval_node")
    graph.add_edge("human_approval_node", "execute_po_node")
    graph.add_edge("execute_po_node", END)
    connection = sqlite3.connect(CHECKPOINT_PATH, check_same_thread=False)
    return graph.compile(checkpointer=SqliteSaver(connection), interrupt_before=["execute_po_node"])

graph_app = build_graph()

def run_workflow(trigger: dict) -> dict:
    state: SupplyChainState = {
        "thread_id": uuid.uuid4().hex[:12],
        "revision": 0,
        "trigger_event": trigger,
        "supplier_risks": [],
        "inventory_impact": None,
        "procurement_plan": None,
        "explanation_brief": "",
        "human_approval_status": "PENDING",
        "token_metrics": {"prompt_tokens": 0, "completion_tokens": 0, "cache_hits": 0,
                          "llm_calls": 0, "unmeasured_calls": 0},
        "trace": [],
        "final_status": "PENDING",
        "reviewer_notes": "",
    }
    cache.record_alert(state["thread_id"], trigger)
    state = graph_app.invoke(state, {"configurable": {"thread_id": state["thread_id"]}})
    with closing(SessionLocal()) as db, db.begin():
        db.add(WorkflowRecord(thread_id=state["thread_id"], status=state["final_status"], state=state))
        plan = state.get("procurement_plan")
        if plan and state["final_status"] == "PENDING_APPROVAL":
            for split in plan["splits"]:
                db.add(PurchaseOrder(thread_id=state["thread_id"], sku_id=plan["sku_id"],
                                     supplier_id=split["supplier_id"], quantity=split["qty"],
                                     unit_cost=split["unit_cost"], status="PENDING_APPROVAL"))
    return state
