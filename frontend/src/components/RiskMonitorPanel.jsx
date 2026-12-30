import React from "react";

export default function RiskMonitorPanel({ state }) {
  const risks = state.supplier_risks || [];
  return <section className="card risk-card">
    <div className="card-title"><div><div className="eyebrow">01 / DIAGNOSTICS</div><h3>Supplier risk</h3></div>
      <span className="card-icon" aria-hidden="true">⌁</span></div>
    {!risks.length ? <p className="muted">No supplier risk assessment is available.</p> : risks.map(risk => {
      const percent = risk.disruption_probability * 100;
      const level = percent < 30 ? "low" : percent < 70 ? "medium" : "critical";
      return <div key={risk.supplier_id}>
        <div className="supplier-heading"><div><span className="muted tiny">AFFECTED SUPPLIER</span>
          <strong>{risk.supplier_id}</strong></div><span className={`risk-badge ${level}`}>{level} risk</span></div>
        <div className="risk-score"><strong>{percent.toFixed(1)}<small>%</small></strong><span>Disruption probability</span></div>
        <div className="progress-track" role="progressbar" aria-label="Disruption probability" aria-valuemin="0" aria-valuemax="100" aria-valuenow={Number(percent.toFixed(1))}>
          <div className={`progress-fill ${level}`} style={{ width: `${percent}%` }} />
        </div>
        <div className="tag-row"><span>Region <b>{state.trigger_event?.region || "Not specified"}</b></span>
          <span>Category <b>{risk.disruption_category}</b></span><span>Delay <b>{risk.delay_days} days</b></span>
          <span>Severity <b>{risk.severity}/5</b></span></div>
        <p className="disclaimer">Model estimate based on available supplier history.</p>
      </div>;
    })}
  </section>;
}
