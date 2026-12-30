from datetime import date
from typing import Literal
from pydantic import BaseModel, Field

class TriggerRequest(BaseModel):
    sku_id: str
    supplier_id: str
    scenario: Literal["A", "B", "C"] | None = None
    alert_text: str = ""
    region: str = ""
    user: str = "analyst"

class AlertExtraction(BaseModel):
    reg: str
    cat: str
    sev: int = Field(ge=1, le=5)
    d_days: int = Field(ge=0)

class SupplierRisk(BaseModel):
    supplier_id: str
    disruption_probability: float = Field(ge=0, le=1)
    disruption_category: str
    severity: int = Field(ge=1, le=5)
    delay_days: int = Field(ge=0)

class InventoryImpact(BaseModel):
    sku_id: str
    forecast_14d: float
    forecast_30d: float
    days_of_supply: float | None
    adjusted_lead_time: int
    safety_buffer_days: int | None = None
    shortage_qty: float
    status: str
    projected_stockout_date: date | None = None
    unscheduled_open_po_qty: float = 0

class POSplit(BaseModel):
    supplier_id: str
    qty: float
    unit_cost: float
    lead_time: int
    line_cost: float
    risk: float | None = None

class ProcurementPlan(BaseModel):
    sku_id: str
    shortage_qty: float
    splits: list[POSplit]
    partial_splits: list[POSplit] = Field(default_factory=list)
    unfilled_qty: float = 0
    total_cost: float
    risk_adjusted_score: float
    solver_status: str
    explanation: str
    po_status: Literal["PENDING_APPROVAL", "INFEASIBLE", "BUFFER_ABSORBED", "APPROVED", "REJECTED"]

class Trace(BaseModel):
    node: str
    latency_ms: int
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cache_hit: bool = False
    unmeasured_calls: int = 0
    status: str

class WorkflowState(BaseModel):
    thread_id: str
    revision: int = Field(default=0, ge=0)
    trigger_event: TriggerRequest
    supplier_risks: list[SupplierRisk] = []
    inventory_impact: InventoryImpact | None = None
    procurement_plan: ProcurementPlan | None = None
    explanation_brief: str = ""
    human_approval_status: Literal["PENDING", "APPROVED", "REJECTED", "MODIFIED"] = "PENDING"
    token_metrics: dict[str, int] = {"prompt_tokens": 0, "completion_tokens": 0, "cache_hits": 0}
    trace: list[Trace] = []
    final_status: str = "PENDING"
    reviewer_notes: str = ""
    checkpoint_sync: Literal["PENDING", "SYNCED", "NOT_QUEUED"] | None = None

class ApprovalRequest(BaseModel):
    action: Literal["APPROVED", "REJECTED", "MODIFIED"]
    expected_revision: int = Field(ge=0)
    quantity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    notes: str = ""
