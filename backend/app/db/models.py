from datetime import date, datetime
from sqlalchemy import Boolean, Date, Float, Integer, String, DateTime, ForeignKey, JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base

class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    region: Mapped[str] = mapped_column(String)
    active: Mapped[int] = mapped_column(Integer, default=1)

class SKU(Base):
    __tablename__ = "skus"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    base_lead_time: Mapped[int] = mapped_column(Integer)
    safety_buffer: Mapped[int] = mapped_column(Integer)

class Inventory(Base):
    __tablename__ = "inventory"
    sku_id: Mapped[str] = mapped_column(String, ForeignKey("skus.id"), primary_key=True)
    on_hand: Mapped[float] = mapped_column(Float)
    open_po_qty: Mapped[float] = mapped_column(Float, default=0)

class Product(Base):
    __tablename__ = "products"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)

class BillOfMaterial(Base):
    __tablename__ = "bill_of_materials"
    product_id: Mapped[str] = mapped_column(String, ForeignKey("products.id"), primary_key=True)
    sku_id: Mapped[str] = mapped_column(String, ForeignKey("skus.id"), primary_key=True)
    quantity_per_unit: Mapped[float] = mapped_column(Float)

class ProductionHistory(Base):
    __tablename__ = "production_history"
    product_id: Mapped[str] = mapped_column(String, ForeignKey("products.id"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    quantity: Mapped[float] = mapped_column(Float)

class SupplierDeliveryHistory(Base):
    __tablename__ = "supplier_delivery_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    supplier_id: Mapped[str] = mapped_column(String, ForeignKey("suppliers.id"))
    severity: Mapped[int] = mapped_column(Integer)
    delay_days: Mapped[int] = mapped_column(Integer)
    late_rate: Mapped[float] = mapped_column(Float)
    defect_rate: Mapped[float] = mapped_column(Float)
    disrupted: Mapped[bool] = mapped_column(Boolean)

class SupplierContract(Base):
    __tablename__ = "supplier_contracts"
    supplier_id: Mapped[str] = mapped_column(String, ForeignKey("suppliers.id"), primary_key=True)
    sku_id: Mapped[str] = mapped_column(String, ForeignKey("skus.id"), primary_key=True)
    unit_cost: Mapped[float] = mapped_column(Float)
    moq: Mapped[float] = mapped_column(Float)
    max_capacity: Mapped[float] = mapped_column(Float)
    lead_time: Mapped[int] = mapped_column(Integer)

class SupplierMetric(Base):
    __tablename__ = "supplier_metrics"
    supplier_id: Mapped[str] = mapped_column(String, ForeignKey("suppliers.id"), primary_key=True)
    late_delivery_rate: Mapped[float] = mapped_column(Float)
    defect_rate: Mapped[float] = mapped_column(Float)

class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(String)
    sku_id: Mapped[str] = mapped_column(String)
    supplier_id: Mapped[str] = mapped_column(String)
    quantity: Mapped[float] = mapped_column(Float)
    unit_cost: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class InboundReceipt(Base):
    __tablename__ = "inbound_receipts"
    __table_args__ = (UniqueConstraint("purchase_order_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    purchase_order_id: Mapped[int] = mapped_column(Integer, ForeignKey("purchase_orders.id"))
    sku_id: Mapped[str] = mapped_column(String, ForeignKey("skus.id"))
    expected_date: Mapped[date] = mapped_column(Date)
    quantity: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String, default="SCHEDULED")

class WorkflowRecord(Base):
    __tablename__ = "workflows"
    thread_id: Mapped[str] = mapped_column(String, primary_key=True)
    status: Mapped[str] = mapped_column(String, index=True)
    state: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(Integer, default=0)

class CheckpointSync(Base):
    __tablename__ = "workflow_checkpoint_sync"
    thread_id: Mapped[str] = mapped_column(String, ForeignKey("workflows.thread_id"), primary_key=True)
    status: Mapped[str] = mapped_column(String, index=True)

class AuditLog(Base):
    __tablename__ = "workflow_audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(String)
    node: Mapped[str] = mapped_column(String)
    latency_ms: Mapped[int] = mapped_column(Integer)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_hit: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

class TokenUsageGap(Base):
    __tablename__ = "workflow_token_usage_gaps"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(String, index=True)
    node: Mapped[str] = mapped_column(String)
    unmeasured_calls: Mapped[int] = mapped_column(Integer)
