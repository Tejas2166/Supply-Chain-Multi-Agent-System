import React from "react";

export default function AgentTraceLog({ state }) {
  return <section className="card trace-card">
    <details>
      <summary><div><div className="eyebrow">04 / OBSERVABILITY</div><h3>Agent trace</h3></div>
        <span>{(state.trace || []).length} events <b>⌄</b></span></summary>
      <div className="trace">
        {(state.trace || []).map((item, index) => <div className="trace-item" key={index}>
          <span className="trace-dot" /><div><strong>{item.node.replaceAll("_", " ")}</strong>
            <p>{item.status} · {item.latency_ms} ms</p></div>
          <small>{item.prompt_tokens + item.completion_tokens}{item.unmeasured_calls ? " + unknown" : ""} tokens<br />
            Cache {item.cache_hit ? "hit" : "miss"}</small>
        </div>)}
      </div>
    </details>
  </section>;
}
