import React from "react";

const steps = [
  { node: "supplier_risk_node", title: "Supplier risk", label: "DETECT" },
  { node: "inventory_impact_node", title: "Inventory runway", label: "ASSESS" },
  { node: "procurement_opt_node", title: "OR-Tools optimization", label: "OPTIMIZE" },
  { node: "human_approval", title: "Human approval", label: "DECIDE" },
];

export default function PipelineStepper({ state, busy }) {
  return <section className="pipeline card">
    <div className="card-title"><div><div className="eyebrow">EXECUTION PATH</div><h3>Agent pipeline</h3></div>
      <span className="run-id">RUN · {state.thread_id}</span></div>
    <div className="steps">
      {steps.map((step, index) => {
        const trace = [...(state.trace || [])].reverse().find(item => item.node === step.node);
        const pending = index === 3 && state.final_status === "PENDING_APPROVAL";
        const status = pending ? "paused" : trace ? "complete" : "skipped";
        const detail = pending ? "Awaiting review" : trace ? `${trace.latency_ms} ms · ${trace.status.replaceAll("_", " ")}` :
          busy ? "Waiting" : "Skipped";
        return <div className={`step ${status}`} key={step.node}>
          <div className="step-marker">{status === "complete" ? "✓" : index + 1}</div>
          <div><span className="step-label">{step.label}</span><strong>{step.title}</strong><small>{detail}</small></div>
        </div>;
      })}
    </div>
  </section>;
}
