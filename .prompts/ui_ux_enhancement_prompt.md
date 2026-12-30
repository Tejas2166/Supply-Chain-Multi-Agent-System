# Frontend UI & UX Enhancement Prompt: Supply Chain Control Tower

## 1. Role & Objective
Act as a **Senior Frontend UI/UX Engineer** specializing in operational dashboards and data visualization. Upgrade the **React (Vite + Tailwind CSS + Recharts)** frontend for the **Multi-Agent Supply Chain Risk & Procurement Intelligence System** so it looks clean, modern, and intuitive for a live undergraduate capstone demo—while keeping code concise, modular, and token-efficient.

---

## 2. Core UI & UX Enhancements

### A. Clean Control Tower Layout & Header
* Use a crisp, high-contrast slate/zinc dashboard theme with clear visual hierarchy.
* **Top Header Bar:**
  * Project title and subtle subtitle (`Multi-Agent Supply Chain Control Tower`).
  * Live runtime status pill (`Ollama Active` vs. `Template Mode`).
  * Interactive **Role Switcher toggle** (`Analyst` vs. `Procurement_Manager`) to demonstrate RBAC permissions on the approval workflow.
  * Compact **Token & Efficiency Badge** displaying `Total Tokens Used` and `Cache Hits` for the active run.

### B. One-Click Demo Scenario Bar
* Place a clean horizontal trigger bar directly below the header with:
  * **One-click preset scenario buttons:**
    * `Scenario A: Buffer Absorbed` (Early exit after Inventory node)
    * `Scenario B: Port Strike Split PO` (Full optimization + HITL approval)
    * `Scenario C: Capacity Overload` (Infeasible constraint fallback)
  * **Custom Alert Input:** Compact text input + `Run Analysis` button so reviewers can test custom disruption headlines live.

### C. Visual LangGraph Pipeline Stepper
* Display a horizontal 4-step workflow progress tracker:
  1. `Supplier Risk`
  2. `Inventory Runway`
  3. `OR-Tools Optimization`
  4. `Human Approval`
* Visually distinguish node states: **Active (pulsing)**, **Completed (green + latency in ms)**, **Skipped (muted early-exit)**, and **Paused for Approval (amber)**.

### D. Upgraded 2-Column Core Workspace
Organize the main workspace into a responsive 2-column grid:

1. **Left Column (Diagnostics & Impact):**
   * **`RiskMonitorPanel.jsx`:** Color-coded risk badges (`Low`, `Medium`, `Critical`), extracted structured disruption tags (`Region`, `Category`, `Delay Days`), and an ML disruption probability progress bar.
   * **`InventoryChart.jsx`:** Recharts composed bar/line chart comparing `Current Stock Runway (Days)` against `Adjusted Lead Time + Safety Buffer` so stockout gaps are immediately clear.

2. **Right Column (Decision & Observability):**
   * **`ApprovalCard.jsx`:**
     * Clean allocation table (`Supplier`, `Order Qty`, `Unit Cost`, `Risk Score`, `Lead Time`).
     * Total Cost vs. Risk-Adjusted Savings summary banner.
     * Highlighted 3-bullet Llama 3 explanation box.
     * Prominent `Approve PO`, `Modify Qty` (inline quantity input), and `Reject` buttons—automatically disabled with an explanatory tooltip when the active role is `Analyst`.
   * **`AgentTraceLog.jsx`:** Collapsible accordion showing step-by-step LangGraph node transitions, OR-Tools solver status (`OPTIMAL` / `INFEASIBLE`), execution latency, and per-node token usage.

### E. Micro-Interactions & UX Polish
* **Loading States:** Clean skeleton loaders while LangGraph executes.
* **Feedback:** Non-intrusive toast notifications when a workflow completes or a PO is approved/rejected.
* **Empty State:** Helpful onboarding card before any scenario is triggered explaining how to run Scenarios A, B, or C.

---

## 3. Technical & Token-Efficiency Constraints
* **Allowed Libraries Only:** React, Tailwind CSS, `recharts`, and `lucide-react` (no heavy UI component frameworks).
* **Concise Code Output:** Keep components modular, idiomatic, and free of verbose comments, placeholder `TODO`s, or redundant wrapper boilerplate.
* **Deliverables:** Output complete, drop-in replacement code for:
  * `frontend/src/App.jsx`
  * `frontend/src/components/PipelineStepper.jsx`
  * `frontend/src/components/RiskMonitorPanel.jsx`
  * `frontend/src/components/InventoryChart.jsx`
  * `frontend/src/components/ApprovalCard.jsx`
  * `frontend/src/components/AgentTraceLog.jsx`
