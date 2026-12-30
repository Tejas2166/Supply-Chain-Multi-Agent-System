import React from "react";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";

export default function InventoryChart({ state }) {
  const impact = state.inventory_impact;
  const hasBuffer = impact?.safety_buffer_days != null;
  const horizon = impact ? impact.adjusted_lead_time + (hasBuffer ? impact.safety_buffer_days : 0) : 0;
  const data = impact ? [
    { name: "Stock runway", days: impact.days_of_supply, fill: "#63b9ac" },
    { name: hasBuffer ? "Lead + buffer" : "Adjusted lead", days: horizon, fill: "#e5aa68" },
  ] : [];
  return <section className="card">
    <div className="card-title"><div><div className="eyebrow">02 / IMPACT</div><h3>Inventory runway</h3></div>
      <span className="card-icon" aria-hidden="true">▥</span></div>
    {!impact ? <p className="muted">Skipped because the workflow ended before inventory analysis.</p> : <>
      <div className="impact-summary"><div><span className="muted tiny">PLANNING STATUS</span>
        <strong>{impact.status.replaceAll("_", " ")}</strong></div><div><span className="muted tiny">SHORTAGE</span>
        <strong>{impact.shortage_qty} <small>units</small></strong></div></div>
      {impact.days_of_supply == null ? <p className="muted">Runway is unavailable because forecast demand is zero.</p> :
        <div className="chart" aria-label={`Stock runway ${impact.days_of_supply} days; ${hasBuffer ? "lead time plus buffer" : "adjusted lead time"} ${horizon} days`}>
          <ResponsiveContainer width="100%" height={180}>
            <BarChart data={data} margin={{ top: 8, right: 4, left: -20, bottom: 0 }}>
              <CartesianGrid stroke="#e8ecec" vertical={false} /><XAxis dataKey="name" tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "#72817f" }} />
              <YAxis tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: "#72817f" }} />
              <Tooltip formatter={value => [`${value} days`, "Duration"]} /><Bar dataKey="days" radius={[5, 5, 0, 0]} maxBarSize={56} />
            </BarChart>
          </ResponsiveContainer>
        </div>}
      <div className="inventory-facts"><span>Projected stockout <strong>{impact.projected_stockout_date || "None in horizon"}</strong></span>
        <span>14-day forecast <strong>{impact.forecast_14d} units</strong></span></div>
      {!hasBuffer && <p className="disclaimer">Buffer was not recorded for this saved run; chart shows adjusted lead only.</p>}
      {impact.unscheduled_open_po_qty > 0 && <p className="disclaimer">{impact.unscheduled_open_po_qty} open-order units have no arrival date and are excluded.</p>}
    </>}
  </section>;
}
