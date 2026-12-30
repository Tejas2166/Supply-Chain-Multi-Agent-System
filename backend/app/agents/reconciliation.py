import logging
import sqlite3
from contextlib import closing

from sqlalchemy import exists, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.agents.graph import graph_app
from app.db.database import SessionLocal
from app.db.models import CheckpointSync, WorkflowRecord

logger = logging.getLogger(__name__)
RECOVERY_ERRORS = (sqlite3.Error, SQLAlchemyError, OSError, RuntimeError, ValueError)


def backfill_terminal_decisions():
    with closing(SessionLocal()) as db:
        missing = db.scalars(
            select(WorkflowRecord.thread_id).where(
                WorkflowRecord.status.in_(("APPROVED", "REJECTED")),
                ~exists().where(CheckpointSync.thread_id == WorkflowRecord.thread_id),
            )
        ).all()
    for thread_id in missing:
        try:
            with closing(SessionLocal()) as db, db.begin():
                db.add(CheckpointSync(thread_id=thread_id, status="PENDING"))
        except IntegrityError:
            # Another process may have queued the same legacy decision.
            with closing(SessionLocal()) as db:
                if db.get(CheckpointSync, thread_id) is None:
                    raise


def reconcile_checkpoint(thread_id: str) -> str:
    with closing(SessionLocal()) as db, db.begin():
        # Acquire a database write lock before touching the separate checkpoint store.
        locked = db.execute(
            update(CheckpointSync)
            .where(CheckpointSync.thread_id == thread_id, CheckpointSync.status == "PENDING")
            .values(status="PENDING")
        )
        if locked.rowcount == 0:
            sync = db.get(CheckpointSync, thread_id)
            return sync.status if sync else "NOT_QUEUED"
        record = db.get(WorkflowRecord, thread_id)
        if record is None or record.status not in {"APPROVED", "REJECTED"}:
            raise RuntimeError(f"No terminal decision found for workflow {thread_id}")
        state = dict(record.state)
        state["revision"] = record.revision
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = graph_app.get_state(config)
        if not snapshot.values:
            raise RuntimeError(f"Checkpoint missing for workflow {thread_id}")
        if snapshot.next == ("execute_po_node",):
            if snapshot.values.get("final_status") != record.status or snapshot.values.get("revision") != record.revision:
                graph_app.update_state(config, state, as_node="human_approval_node")
            graph_app.invoke(None, config)
            snapshot = graph_app.get_state(config)
        if snapshot.next:
            raise RuntimeError(f"Unexpected checkpoint position for workflow {thread_id}: {snapshot.next}")
        for key in ("final_status", "human_approval_status", "procurement_plan", "reviewer_notes"):
            if snapshot.values.get(key) != state.get(key):
                raise RuntimeError(f"Checkpoint decision mismatch for workflow {thread_id}: {key}")
        db.execute(
            update(CheckpointSync)
            .where(CheckpointSync.thread_id == thread_id, CheckpointSync.status == "PENDING")
            .values(status="SYNCED")
        )
    return "SYNCED"


def try_reconcile_checkpoint(thread_id: str) -> str:
    try:
        return reconcile_checkpoint(thread_id)
    except RECOVERY_ERRORS:
        logger.exception("Checkpoint reconciliation pending for workflow %s", thread_id)
        return "PENDING"


def reconcile_pending():
    with closing(SessionLocal()) as db:
        pending = db.scalars(select(CheckpointSync.thread_id).where(CheckpointSync.status == "PENDING")).all()
    for thread_id in pending:
        try_reconcile_checkpoint(thread_id)
