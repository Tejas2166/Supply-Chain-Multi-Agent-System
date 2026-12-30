import React, { useEffect, useState } from "react";

export default function ApprovalCard({ state, onDecide, busy, role }) {
  const [quantity, setQuantity] = useState("");
  const [validation, setValidation] = useState("");
  const plan = state.procurement_plan;
  const canDecide = role === "Procurement_Manager";
  useEffect(() => { setQuantity(""); setValidation(""); }, [state.thread_id, state.revision]);

  const modify = () => {
    const value = Number(quantity);
    if (!quantity.trim() || !Number.isFinite(value) || value <= 0) {
      setValidation("Enter a positive quantity.");
      return;
    }
    setValidation("");
    onDecide("MODIFIED", value);
  };
  return <section className="card approval-card">
    <div className="card-title"><div><div className="eyebrow">03 / DECISION</div><h3>Procurement plan</h3></div>
      <span className="card-icon" aria-hidden="true">↗</span></div>
    {!plan ? <div className="no-plan"><strong>No purchase order required</strong>
      <p>The workflow ended before procurement optimization.</p></div> : <>
      <div className="plan-status"><span className={`risk-badge ${plan.solver_status === "INFEASIBLE" ? "critical" : "low"}`}>{plan.solver_status}</span>
        <span>{plan.po_status.replaceAll("_", " ")}</span></div>
      <div className="table-scroll"><table><thead><tr><th>SUPPLIER</th><th>QTY</th><th>UNIT COST</th><th>RISK</th><th>LEAD</th></tr></thead>
        <tbody>{plan.splits.map(split => <tr key={split.supplier_id}><td><strong>{split.supplier_id}</strong></td>
          <td>{split.qty}</td><td>{split.unit_cost}</td><td>{split.risk == null ? "—" : `${(split.risk * 100).toFixed(1)}%`}</td>
          <td>{split.lead_time}d</td></tr>)}</tbody></table></div>
      {plan.solver_status === "INFEASIBLE" && <div className="partial"><strong>Partial sourcing recommendation</strong>
        <p>Not a purchase order. {plan.unfilled_qty} units remain unfilled.</p>
        <ul>{(plan.partial_splits || []).map(split => <li key={split.supplier_id}>{split.supplier_id}: {split.qty} units</li>)}</ul></div>}
      <div className="cost-summary"><div><span>TOTAL PO COST</span><strong>{Number(plan.total_cost).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</strong></div>
        <div><span>RISK-ADJUSTED SCORE</span><strong>{Number(plan.risk_adjusted_score).toFixed(3)}</strong></div></div>
      <p className="disclaimer">Risk-adjusted savings are not calculated; no baseline is available.{plan.splits.some(split => split.risk == null) ? " Supplier risk was not recorded for this saved run." : ""}</p>
      <div className="explanation"><span>✦ &nbsp; VERIFIED EXPLANATION</span>
        <p>{plan.explanation}</p></div>
      {state.final_status === "PENDING_APPROVAL" && <>
        {!canDecide && <p className="role-hint">Switch to Procurement manager to approve, modify, or reject. The role switch is demo-only.</p>}
        <div className="decision-controls" title={!canDecide ? "Procurement manager role required" : undefined}>
          <button className="primary-button approve" disabled={busy || !canDecide} onClick={() => onDecide("APPROVED")}>Approve PO</button>
          <button className="secondary-button reject" disabled={busy || !canDecide} onClick={() => onDecide("REJECTED")}>Reject</button>
        </div>
        <div className="quantity-row"><label htmlFor="modified-quantity">Modify quantity</label>
          <input id="modified-quantity" type="number" min="0.01" step="any" value={quantity}
            onChange={event => setQuantity(event.target.value)} placeholder="Enter units" disabled={busy || !canDecide} />
          <button className="secondary-button" disabled={busy || !canDecide} onClick={modify}>Update draft</button></div>
        {validation && <p className="field-error" role="alert">{validation}</p>}
      </>}
    </>}
  </section>;
}
