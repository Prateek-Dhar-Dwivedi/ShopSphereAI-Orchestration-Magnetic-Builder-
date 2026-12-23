# ShopSphere AI — `v2_orchestrator` (`MagenticBuilder`)

## Why Do We Need This Project?
In e-commerce, delivery delays, lost parcels, and disputed deliveries happen every day. Handling them well matters because:
- **Slow manual support** frustrates genuine customers and drives churn.
- **No fraud checks** leads to refund abuse and double losses (e.g., issuing a store refund *and* losing a bank chargeback).
- **Inconsistent decisions** create unfair payouts and compliance gaps with no tamper-evident audit trail.

**ShopSphere AI** automates this end-to-end using **Microsoft Agent Framework (`MagenticBuilder`)**: a Manager Agent dynamically decides which specialist agents to call, masks customer PII, blocks high-risk payouts for human review, and seals every decision with a SHA-256 audit log.

---

## How Refunds Were Done Previously (Before ShopSphere AI)
1. **Customer files a complaint** (email/chat/phone) about a late, lost, or missing order.
2. **Support agent manually checks multiple systems** one by one: order history, customer tier/past claims, courier tracking, and delivery photos/GPS proof.
3. **Support agent manually guesses or looks up policy rules** to decide whether to give a voucher, partial refund, replacement, or escalate.
4. **Risky or disputed claims slip through** if repeat claims or chargeback threats aren't caught in time.
5. **No unified audit trail**: Decisions live scattered across tickets, emails, and spreadsheets.

---

## What `MagenticBuilder` Does
**`MagenticBuilder`** is Microsoft Agent Framework's **Manager-driven multi-agent orchestrator**.

Instead of drawing fixed arrows between agents (`A -> B -> C`), `MagenticBuilder` gives you a Manager loop:
1. **Takes your team of specialist agents** (`.participants(...)`).
2. **Takes a Manager** (`.with_standard_manager(...)`) that acts as the boss.
3. **Runs a repeating loop**:
   - Manager creates a plan.
   - Manager reads `chat_history` and picks **which single agent** to call next (`next_speaker`).
   - Only that chosen agent runs and sends its result back to the Manager.
   - Repeats until the Manager decides the task is complete and returns the final answer.

In short: **`MagenticBuilder` lets the Manager decide *who* runs *when* at runtime.**

---

## Other Orchestrator Types in Microsoft Agent Framework (`agent_framework`)
1. **`SequentialBuilder`**: Runs agents one after another in a straight line (`A → B → C`).
2. **`ConcurrentBuilder`**: Runs multiple agents **in parallel** at the same time and collects all their results.
3. **`HandoffBuilder`**: Agents explicitly **pass control ("hand off")** to another agent when needed (e.g., Support Agent hands off to Fraud Agent).
4. **`GroupChatBuilder`**: Multiple agents talk together in a **shared group chat** moderated by a manager/selector until they reach a conclusion.
5. **`WorkflowBuilder`**: You manually draw the exact graph using edges (`add_edge`, `add_fan_out_edges`, `add_fan_in_edges`, `add_switch_case_edge_group`).
6. **`MagenticBuilder`** *(used here in `v2_orchestrator/`)*: A **Manager Agent** dynamically plans, picks one agent per round based on `chat_history`, and loops until done.

---

## Folder Structure
- `workflows/magentic_orchestrator.py` — `MagenticBuilder` loop, `ShopSphereMagenticManager`, and `BaseAgent` specialists.
- `tools/recovery_tools.py` — Governed `@ai_function` tools (SQLite lookups, GPS proof, escalation, SHA-256 hash, PII masking).
- `database/db_manager.py` & `ecommerce.db` — Local SQLite schema and seeded demo scenarios (`ORD-1001`–`ORD-1004`).
- `dashboard/app.py` — Live Streamlit console for watching the Manager loop step-by-step.
- `reports/` — Auto-saved privacy-masked chat history (`chat_history_<ORDER_ID>.json`).

---

## How to Run

### CLI (Single Order)
```powershell
cd E:\Hamboll_Work\ShopSphereAI_Agentic\v2_orchestrator
& "E:\Hamboll_Work\Azure_Multi_Agent_Project\Microsoft-Agent-Framework-SkillTech\05multi-agent-sequential-wf\labenv\Scripts\python.exe" workflows/magentic_orchestrator.py ORD-1004
```

### Streamlit Live Console
```powershell
cd E:\Hamboll_Work\ShopSphereAI_Agentic\v2_orchestrator
& "E:\Hamboll_Work\Azure_Multi_Agent_Project\Microsoft-Agent-Framework-SkillTech\05multi-agent-sequential-wf\labenv\Scripts\streamlit.exe" run dashboard/app.py
```
Open **[http://localhost:8501](http://localhost:8501)**.


---

## 4 Distinct Demo Scenarios (Dynamic Agent Routing)
`ShopSphereMagenticManager` inspects each order and **only calls the agents needed**:

| Order | Scenario | Agents Called | Fraud Score | Human Review | Skipped |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **`ORD-1001`** | Minor Delay (4h, $45) | **5** | `0` *(skipped)* | `False` | `complaint_analyzer`, `fraud_detector`, `human_escalation` |
| **`ORD-1002`** | Moderate Delay (48h, $135) | **6** | `0` *(skipped)* | `False` | `fraud_detector`, `human_escalation` |
| **`ORD-1003`** | Critical / Lost ($350) | **7** | **`20`** | `False` | `human_escalation` |
| **`ORD-1004`** | Disputed / GPS Proof ($280) | **7** | **`100`** | **`True`** | `compensation_calculator` |

---

## How the Fraud Score Works (`fraud_detector`)
`fraud_detector` runs only on high-risk/high-value orders (`delay >= 168h`, `amount >= $200`, `lost`, or `disputed`). Otherwise it is skipped (`0`).

When it runs, it starts at **`5`** and adds points:

| Check | Condition | Points |
| :--- | :--- | :---: |
| **Prior Claims** | `>= 4` claims / `2–3` claims | **`+45`** / **`+15`** |
| **Disputed + GPS Proof** | `orders.status` contains `"disputed"` | **`+35`** |
| **New Account + High Value** | `account_age < 6 mos` **and** `order > $200` | **`+15`** |
| **Chargeback Threat** | `"chargeback"` in complaint text | **`+10`** |

- Score is capped at **`100`**.
- If **`score >= 70`**, `requires_human = True` $\rightarrow$ Manager skips `compensation_calculator` and calls **`human_escalation`**.
- Example (`ORD-1004`): `5 + 45 + 35 + 15 = 100` $\rightarrow$ **Fraud Escalation**.

---

## Privacy, Safety & Audit Logging
- **PII(Personally Identifiable Information) Masking**: `sanitize_evidence_for_privacy()` masks emails (`d***@example.com`) and names (`D***r`) before replies enter `chat_history` or the UI.
- **Approval Mode**: Safe read-only tools use `approval_mode="never_require"`; sensitive writes (`commit_audit_record_tool`) use `approval_mode="always_require"`.
- **SQLite Audit Log**: `audit_logger` writes every run to `compensation_audit_log` in `ecommerce.db` and updates `orders.status`.
- **SHA-256 Fingerprint**: `compute_sha256_hash_tool` seals each final decision with a tamper-evident hash.
- **Chat History Export**: Every run saves the full privacy-masked conversation to `reports/chat_history_<ORDER_ID>.json`.


---

## Why This Project Uses `@ai_function` Tools (Microsoft Agent Framework)

### 1. Why Not Plain Python Functions?
An LLM only understands **text / JSON**, not live Python code. When a function is decorated with **`@ai_function`** from `agent_framework`, the framework automatically reads its `name`, `description`, and Python type hints (e.g., `order_id: str`) and generates a **JSON Schema**.
- That schema tells an LLM / `ChatAgent` exactly what the tool does and what arguments it expects.
- When an agent needs data (e.g., an order or tracking event), it requests that tool using structured JSON, and the framework validates inputs, executes it, and returns the result.
- Without `@ai_function`, the framework cannot automatically discover, validate, govern, or expose the function to agents.

### 2. Safety Gates with `approval_mode="always_require"`
`approval_mode` is a **built-in parameter** of `agent_framework.ai_function`:
```python
ai_function(..., approval_mode: Optional[Literal['always_require', 'never_require']] = None, ...)
```
We use `approval_mode="always_require"` on sensitive actions (such as `commit_audit_record_tool`) so the framework can intercept and verify clearance/human approval **before** executing database mutations or financial payouts.

### 3. Hosted Azure Tools vs. MCP Tools vs. Local `@ai_function` Tools

| Tool Type | Examples | Cost | Why / When to Use |
| :--- | :--- | :--- | :--- |
| **Local `@ai_function` Tools** *(used in this project)* | `fetch_order_tool`, `verify_gps_delivery_proof_tool`, `commit_audit_record_tool` | **100% Free** | Runs locally on SQLite (`ecommerce.db`). Zero cloud cost, zero PII leakage, deterministic & audit-safe. |
| **MCP Tools** | `MCPStdioTool`, `MCPStreamableHTTPTool`, `MCPWebsocketTool` | **Connector is Free** | Free when connecting to local open-source MCP servers (filesystem, SQLite, etc.); only paid if the external MCP server charges. |
| **Azure Hosted Tools** | `HostedWebSearchTool`, `HostedCodeInterpreterTool`, `HostedFileSearchTool` | **Paid** *(Azure AI Foundry)* | Runs on Microsoft's cloud infrastructure; requires an Azure subscription or free credits (e.g., $200 30-day free trial or $100 Azure for Students). |

### 4. Free Local Alternatives to Paid Hosted Tools
To keep this project **$0 cost and privacy-first**, every capability can be run locally inside `agent_framework`:
- **Local MCP (`MCPStdioTool`)** instead of cloud `HostedMCPTool`.
- **Local DB/File Search (`@ai_function`)** instead of `HostedFileSearchTool` *(already implemented in `tools/recovery_tools.py`)*.
- **Local Web Search (`@ai_function`)** wrapping a free search package/API instead of `HostedWebSearchTool`.
- **Local Code Execution (`@ai_function`)** inside a sandboxed Python function instead of `HostedCodeInterpreterTool`.

---

## Why `MagenticBuilder` Uses a Loop (How Autonomous Agents Work)

Every autonomous AI agent—including Antigravity—works inside a **Think → Act → Observe → Repeat** loop:

```text
THINK (what do I know? what do I need next?)
  ↓
ACT (call a tool or specialist agent)
  ↓
OBSERVE (read the result that came back)
  ↓
REPEAT until the task is completely done!
```

### Why a Loop Is Necessary
When you ask *"Resolve `ORD-1004`"*, the agent doesn't know the whole story upfront. It has to act first, read what comes back, and then decide the next step based on what it discovered—for example, it only learns `ORD-1004` is a fraud risk *after* checking tracking GPS proof and customer claim history.

### LLM-Backed Autonomous Agent vs. Local `ShopSphereMagenticManager`
- **The loop is the exact same** (`Think → Act → Observe → Repeat`).
- **Only the "THINK" step differs**:
  - **Antigravity / LLM-backed `StandardMagenticManager`**: An **LLM** reads the observations and reasons freely to pick the next tool or agent—ideal for open-ended, unexpected tasks.
  - **Current local `ShopSphereMagenticManager`**: Uses **deterministic rules** in the Think step—so it runs **100% locally, free, and predictably** with zero risk of hallucinating a wrong refund.

---

## What an LLM-Backed `StandardMagenticManager` Does Differently
1. **Free Reasoning Instead of Fixed `if/else`**:
   - After reading `order_investigator`'s reply (`Delivered - Disputed`, `$280`), the LLM can immediately decide: *"This is disputed—skip `complaint_analyzer` for now and check `delivery_tracker` GPS proof first."*
   - On unexpected complaints (e.g., *"I got a cracked screen AND the wrong color, and I'm moving tomorrow"*), the LLM understands nuance even without exact keywords like `"chargeback"` or `"lost"`.
2. **Dynamic Re-Planning (`replan()`)**:
   - If a tool returns an error or missing data, the LLM adapts—retries with a different tool, asks for clarification, or reorders the remaining agents.
3. **Natural-Language Decisions & Replies**:
   - Writes custom explanations of *why* it picked each agent and crafts personalized customer responses instead of fixed templates.

**Trade-off**: More flexible and intelligent, **but** costs API credits per round, adds latency (~1–3s per step), and requires guardrails (such as `approval_mode="always_require"`) so it can never approve an unauthorized refund.

---

## Why `ShopSphereMagenticManager` (Local) Is Used Instead of `StandardMagenticManager` (LLM) by Default
There is no technical blocker to using an LLM-backed `StandardMagenticManager`. The local deterministic manager is used by default for three practical reasons:
1. **Cost & Azure Login**: `StandardMagenticManager` calls the Azure AI model (`gpt-5-mini` in `.env`) on **every round** (~8–10 LLM calls per order), requiring active `az login` and consuming API credits.
2. **Speed**: Each order takes ~10–25 seconds with an LLM versus ~15 milliseconds locally.
3. **Predictable, Audit-Safe Demos**: Deterministic rules guarantee the exact same result every time, even offline, with zero risk of hallucinated routing.

Both modes can be paired with a UI toggle to switch between **Local `ShopSphereMagenticManager`** (free, instant, deterministic) and **Azure LLM `StandardMagenticManager`** (free-form AI reasoning via `.env`).

---

## What Happens When You Enable an LLM Brain (`StandardMagenticManager`)
If you want **zero manual wiring and true agent-driven decisions**, use **`MagenticBuilder` + LLM-backed `StandardMagenticManager`** (using `gpt-5-mini` from `.env`):
- **Zero manual edge wiring**: No `add_edge`, no `add_fan_out_edges`, and no `add_fan_in_edges`.
- **Zero manual `if/else` routing**: The Manager LLM reads `MagenticContext.chat_history` and **decides by itself** which specialist agent to trigger next, whether to re-plan, and when to stop.
- **Safe by design**: Your existing `@ai_function` tools in `v2_orchestrator/tools/recovery_tools.py` keep PII masking, SHA-256 hashing, and `approval_mode="always_require"` intact.
- **Best setup**: Keep a toggle in Streamlit between the **Azure LLM `StandardMagenticManager`** (autonomous AI routing) and the **local `ShopSphereMagenticManager`** (free offline fallback).
