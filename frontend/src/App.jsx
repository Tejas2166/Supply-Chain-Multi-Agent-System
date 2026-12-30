import React, { useEffect, useState } from "react";
import PipelineStepper from "./components/PipelineStepper";
import RiskMonitorPanel from "./components/RiskMonitorPanel";
import InventoryChart from "./components/InventoryChart";
import ApprovalCard from "./components/ApprovalCard";
import AgentTraceLog from "./components/AgentTraceLog";
import controlTowerLogo from "./assets/control-tower-logo.png";

const API = import.meta.env.VITE_API_URL || "http://localhost:8000";
const scenarios = [
  { id: "A", title: "Buffer absorbed", detail: "Minor delay", tone: "mint" },
  { id: "B", title: "Port strike", detail: "Split purchase order", tone: "amber" },
  { id: "C", title: "Capacity overload", detail: "Infeasible demand", tone: "rose" },
];

async function request(path, options) {
  const response = await fetch(`${API}${path}`, options);
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail));
  return body;
}

export default function App() {
  const [workflows, setWorkflows] = useState([]);
  const [sources, setSources] = useState([]);
  const [source, setSource] = useState("");
  const [alert, setAlert] = useState("");
  const [state, setState] = useState(null);
  const [runtime, setRuntime] = useState(null);
  const [role, setRole] = useState("Analyst");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");

  const load = async () => setWorkflows(await request("/api/v1/workflows"));
  useEffect(() => {
    load().catch(err => setError(`Could not load workflows: ${err.message}`));
    request("/api/v1/sources").then(items => {
      setSources(items);
      if (items.length) setSource(`${items[0].sku_id}|${items[0].supplier_id}`);
    }).catch(err => setError(`Could not load suppliers: ${err.message}`));
    const checkRuntime = () => request("/api/v1/runtime").then(setRuntime).catch(() => setRuntime({ mode: "unknown" }));
    checkRuntime();
    const interval = setInterval(checkRuntime, 30000);
    return () => clearInterval(interval);
  }, []);
  useEffect(() => {
    if (!notice) return undefined;
    const timeout = setTimeout(() => setNotice(""), 5000);
    return () => clearTimeout(timeout);
  }, [notice]);

  const trigger = async (scenario) => {
    const selected = sources.find(item => `${item.sku_id}|${item.supplier_id}` === source);
    if (!scenario && (!selected || !alert.trim())) {
      setError("Select a supplier and enter an alert before running analysis.");
      return;
    }
    setBusy("analysis");
    setError("");
    setNotice("");
    try {
      const payload = scenario
        ? { sku_id: "SKU-STEEL", supplier_id: "SUP-ALPHA", scenario }
        : { sku_id: selected.sku_id, supplier_id: selected.supplier_id, region: selected.region, alert_text: alert.trim() };
      const result = await request("/api/v1/workflows/trigger", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
      });
      setState(result);
      setNotice(`Analysis complete: ${result.final_status.replaceAll("_", " ")}.`);
      await load();
    } catch (err) {
      setError(`Could not run or refresh workflow: ${err.message}`);
    } finally {
      setBusy("");
    }
  };
  const decide = async (action, quantity = null) => {
    setBusy("decision");
    setError("");
    setNotice("");
    try {
      const result = await request(`/api/v1/workflows/${state.thread_id}/approve`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Role": role },
        body: JSON.stringify({ action, expected_revision: state.revision, quantity, notes: "" }),
      });
      setState(result);
      setNotice(result.checkpoint_sync === "PENDING" ? "Decision saved; checkpoint recovery is pending." :
        action === "MODIFIED" ? "Quantity updated. Review and approve the new draft." : `Purchase order ${action.toLowerCase()}.`);
      await load();
    } catch (err) {
      setError(`Decision or refresh failed: ${err.message}. Reload the workflow before retrying.`);
    } finally {
      setBusy("");
    }
  };
  const selectWorkflow = async (threadId) => {
    if (!threadId) { setState(null); return; }
    setBusy("loading");
    setError("");
    try {
      setState(await request(`/api/v1/workflows/${threadId}`));
    } catch (err) {
      setError(`Could not reload workflow: ${err.message}`);
    } finally {
      setBusy("");
    }
  };

  const metrics = state?.token_metrics;
  const tokens = metrics ? metrics.prompt_tokens + metrics.completion_tokens : 0;
  const runtimeText = !runtime ? "Checking runtime" : runtime.mode === "ollama" ? "Ollama active" :
    runtime.mode === "template" ? "Template mode" : runtime.mode === "unavailable" ? "Ollama unavailable" : "Runtime unknown";
  return (
    <main className="app">
      <header className="header">
        <div className="brand">
          <img className="brand-mark" src={controlTowerLogo} alt="" />
          <div><div className="eyebrow">OPERATIONS INTELLIGENCE</div><h1>Supply Chain <span>Control Tower</span></h1>
            <p>Multi-agent procurement intelligence</p></div>
        </div>
        <div className="header-tools">
          <div className={`runtime-pill ${runtime?.mode === "ollama" ? "online" : ""}`}><span className="status-dot" />{runtimeText}</div>
          <label className="role-control"><span>VIEWING AS</span>
            <select value={role} onChange={event => setRole(event.target.value)} aria-label="Demo role">
              <option value="Analyst">Analyst</option><option value="Procurement_Manager">Procurement manager</option>
            </select>
          </label>
        </div>
      </header>

      <div className="page-heading">
        <div><div className="eyebrow">YOUR WORKSPACE <span className="slash">/</span> CONTROL TOWER</div>
          <h2>Make disruption <em>actionable.</em></h2>
          <p>Monitor risk, understand impact, and make confident sourcing decisions.</p></div>
        <div className="metric-pill"><div><span>TOTAL TOKENS</span><strong>{tokens}{metrics?.unmeasured_calls ? " + unknown" : ""}</strong></div>
          <div><span>CACHE HITS</span><strong>{metrics?.cache_hits || 0}</strong></div>
          {metrics?.target_exceeded ? <small>Measured target exceeded</small> : null}
        </div>
      </div>

      {error && <div className="message error" role="alert">{error}<button onClick={() => setError("")} aria-label="Dismiss error">×</button></div>}
      {notice && <div className="message success" role="status">{notice}<button onClick={() => setNotice("")} aria-label="Dismiss notification">×</button></div>}

      <section className="scenario-panel">
        <div className="section-heading"><div><div className="eyebrow">GET STARTED</div><h2>Run a scenario</h2>
          <p>Explore a preset or analyze your own disruption.</p></div><span className="section-index">01 / INPUT</span></div>
        <div className="scenario-grid">
          {scenarios.map(item => <button className={`scenario-card ${item.tone}`} disabled={!!busy} key={item.id} onClick={() => trigger(item.id)}>
            <span className="scenario-letter">{item.id}</span><span className="scenario-copy"><strong>Scenario {item.id}: {item.title}</strong>
              <small>{item.detail}</small></span><span className="arrow" aria-hidden="true">↗</span>
          </button>)}
        </div>
        <div className="custom-row">
          <div className="custom-heading"><strong>Custom alert</strong><small>Include a whole-number delay in days.</small></div>
          <label className="sr-only" htmlFor="source">Supplier and material</label>
          <select id="source" value={source} disabled={!!busy || !sources.length} onChange={event => setSource(event.target.value)}>
            {!sources.length && <option value="">No suppliers available</option>}
            {sources.map(item => <option key={`${item.sku_id}|${item.supplier_id}`} value={`${item.sku_id}|${item.supplier_id}`}>
              {item.sku_name} / {item.supplier_name} ({item.region})
            </option>)}
          </select>
          <label className="sr-only" htmlFor="alert">Disruption alert</label>
          <input id="alert" value={alert} onChange={event => setAlert(event.target.value)}
            placeholder="e.g. Port delay expected for 5 days" disabled={!!busy} />
          <button className="primary-button" disabled={!!busy || !sources.length} onClick={() => trigger(null)}>Run analysis <span>→</span></button>
        </div>
      </section>

      <section className="workspace-heading"><div><div className="eyebrow">ANALYSIS WORKSPACE</div><h2>Workflow overview</h2></div>
        <label className="saved-select"><span>Saved runs</span><select disabled={!!busy} value={state?.thread_id || ""} onChange={event => selectWorkflow(event.target.value)}>
          <option value="">Select a saved workflow</option>
          {workflows.map(workflow => <option key={workflow.thread_id} value={workflow.thread_id}>
            {workflow.thread_id} · {workflow.final_status}
          </option>)}
        </select></label>
      </section>

      {busy === "analysis" || busy === "loading" ? <div className="loading-panel" role="status">
        <div className="spinner" /><strong>Working through the workflow</strong><p>Gathering the latest analysis. This may take a moment.</p>
        <div className="skeleton" /><div className="skeleton short" />
      </div> : !state ? <div className="empty-panel">
        <div className="empty-icon" aria-hidden="true">⌁</div><h3>Your next decision starts here</h3>
        <p>Run a scenario above to see supplier risk, inventory impact, and a review-ready procurement plan.</p>
        <div className="empty-chips"><span>01 &nbsp; DETECT</span><span>02 &nbsp; ANALYZE</span><span>03 &nbsp; DECIDE</span></div>
      </div> : <>
        {state.checkpoint_sync && state.checkpoint_sync !== "SYNCED" && <div className="message warning">
          Decision saved; checkpoint recovery is pending. Select this workflow again to refresh.
        </div>}
        <PipelineStepper state={state} busy={!!busy} />
        <div className="workspace-grid">
          <div className="workspace-column"><RiskMonitorPanel state={state} /><InventoryChart state={state} /></div>
          <div className="workspace-column"><ApprovalCard state={state} onDecide={decide} busy={!!busy} role={role} />
            <AgentTraceLog state={state} /></div>
        </div>
      </>}
      <footer><span>SUPPLY CHAIN CONTROL TOWER</span><span>DEMO ENVIRONMENT · SYNTHETIC DATA</span></footer>
    </main>
  );
}
