"""
ShopSphere AI: Dynamic MagenticBuilder Orchestrator (Microsoft Agent Framework).

Unlike a fixed WorkflowBuilder graph, MagenticBuilder uses a Manager Agent loop:
  1. Manager creates a plan (plan()).
  2. On every round, Manager inspects MagenticContext & invokes create_progress_ledger()
     to dynamically pick the exact next participant agent (`next_speaker`).
  3. Only the chosen BaseAgent executes, responds back to the Manager, and the loop
     repeats until `is_request_satisfied=True` — skipping unnecessary agents (e.g.,
     skipping compensation_calculator on Fraud Hold cases like ORD-1004).
"""
import os
import sys
import json
import re
from typing import Any, AsyncIterable, Dict, List, Optional, Callable

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from agent_framework import (
    AgentRunResponse,
    AgentRunResponseUpdate,
    AgentThread,
    BaseAgent,
    ChatMessage,
    MagenticBuilder,
    MagenticContext,
    MagenticManagerBase,
    MagenticAgentMessageEvent,
    MagenticOrchestratorMessageEvent,
    MagenticFinalResultEvent,
    Role,
    TextContent,
    WorkflowOutputEvent,
)
from agent_framework._workflows._magentic import (
    _MagenticProgressLedger,
    _MagenticProgressLedgerItem,
)

from tools.recovery_tools import ( # Recovery(tools.recovery_tools) of ShopSphere incidents 
    fetch_order_tool,
    fetch_customer_tool,
    fetch_tracking_events_tool,
    fetch_complaint_tool,
    verify_gps_delivery_proof_tool,
    create_human_escalation_tool,
    commit_audit_record_tool,
    compute_sha256_hash_tool,
    sanitize_evidence_for_privacy,
)


# BaseAgent: Wraps each specialist so MagenticBuilder can call its run() / run_stream().
class MagenticSpecialistAgent(BaseAgent):
    """Wraps a ShopSphere specialist capability as an official agent_framework.BaseAgent."""

    def __init__(
        self,
        agent_id: str,
        description: str,
        fn: Callable[[Dict[str, Any]], Any],
        shared_state: Dict[str, Any],
    ):
        super().__init__(id=agent_id, name=agent_id, description=description)
        self._fn = fn
        self._shared_state = shared_state

    async def run(
        self,
        messages: str | ChatMessage | List[str] | List[ChatMessage] | None = None,
        *,
        thread: AgentThread | None = None,
        **kwargs: Any,
    ) -> AgentRunResponse:
        text = ""
        if isinstance(messages, list):
            text = " ".join(getattr(m, "text", str(m)) for m in messages)
        elif messages is not None:
            text = getattr(messages, "text", str(messages))

        m = re.search(r"ORD-[A-Z0-9-]+", text.upper())
        if m and "order_id" not in self._shared_state:
            self._shared_state["order_id"] = m.group(0)

        output = await self._fn(self._shared_state)
        safe_out = sanitize_evidence_for_privacy(output) if isinstance(output, dict) else output
        reply = ChatMessage(
            role=Role.ASSISTANT,
            text=json.dumps(safe_out, default=str),
            author_name=self.name,
        )
        return AgentRunResponse(messages=[reply])

    async def run_stream(
        self,
        messages: str | ChatMessage | List[str] | List[ChatMessage] | None = None,
        *,
        thread: AgentThread | None = None,
        **kwargs: Any,
    ) -> AsyncIterable[AgentRunResponseUpdate]:
        resp = await self.run(messages, thread=thread, **kwargs)
        text = resp.messages[0].text if resp.messages else ""
        yield AgentRunResponseUpdate(
            contents=[TextContent(text=text)],
            role=Role.ASSISTANT,
            author_name=self.name,
        )


def _make_specialists(shared_state: Dict[str, Any]) -> Dict[str, MagenticSpecialistAgent]:
    """Creates specialist BaseAgent participants backed by governed @ai_function tools."""

    async def order_fn(state: Dict[str, Any]) -> Dict[str, Any]:
        oid = state.get("order_id", "ORD-1001")
        order = await fetch_order_tool.invoke(order_id=oid)
        state["order"] = order
        return {"agent": "order_investigator", "order": order}

    async def customer_fn(state: Dict[str, Any]) -> Dict[str, Any]:
        cid = (state.get("order") or {}).get("customer_id", "")
        cust = await fetch_customer_tool.invoke(customer_id=cid)
        state["customer"] = cust
        return {"agent": "customer_profiler", "customer": cust}

    async def tracking_fn(state: Dict[str, Any]) -> Dict[str, Any]:
        oid = state.get("order_id", "")
        events = await fetch_tracking_events_tool.invoke(order_id=oid)
        status = (state.get("order") or {}).get("status", "")
        gps = await verify_gps_delivery_proof_tool.invoke(status=status, checkpoints=events)
        state["tracking"] = events
        state["gps_proof"] = gps
        return {"agent": "delivery_tracker", "checkpoint_count": len(events), "gps_proof": gps}

    async def complaint_fn(state: Dict[str, Any]) -> Dict[str, Any]:
        oid = state.get("order_id", "")
        comp = await fetch_complaint_tool.invoke(order_id=oid)
        txt = (comp.get("complaint_text") or "").lower()
        chargeback = "chargeback" in txt
        state["complaint"] = comp
        state["chargeback_threat"] = chargeback
        return {"agent": "complaint_analyzer", "urgency": comp.get("urgency_indicator"), "chargeback_threat": chargeback}

    async def fraud_fn(state: Dict[str, Any]) -> Dict[str, Any]:
        cust = state.get("customer") or {}
        order = state.get("order") or {}
        gps = state.get("gps_proof") or {}
        score = 5
        flags: List[str] = []
        claims = int(cust.get("previous_compensation_count", 0))
        if claims >= 4:
            score += 45
            flags.append(f"{claims} prior claims")
        elif claims >= 2:
            score += 15
            flags.append(f"{claims} prior claims")
        if gps.get("is_disputed_delivery"):
            score += 35
            flags.append("disputed delivery with GPS proof")
        if int(cust.get("account_age_months", 12)) < 6 and float(order.get("order_amount", 0)) > 200:
            score += 15
            flags.append("new account high-value order")
        if state.get("chargeback_threat"):
            score += 10
            flags.append("chargeback threat")
        score = min(100, score)
        state["fraud"] = {"score": score, "flags": flags, "requires_human": score >= 70}
        return {"agent": "fraud_detector", **state["fraud"]}

    async def calc_fn(state: Dict[str, Any]) -> Dict[str, Any]:
        order = state.get("order") or {}
        delay = int(order.get("delay_hours", 0))
        amount = float(order.get("order_amount", 0))
        if delay >= 168 or "lost" in (order.get("status") or "").lower():
            refund, coupon = round(amount * 0.25, 2), "CONCIERGE50"
        elif delay >= 48:
            refund, coupon = round(amount * 0.15, 2), "VIP20REFUND"
        else:
            refund, coupon = 0.0, "SHOPSPHERE10"
        state["settlement"] = {"refund_amount": refund, "coupon_code": coupon}
        return {"agent": "compensation_calculator", **state["settlement"]}

    async def escalation_fn(state: Dict[str, Any]) -> Dict[str, Any]:
        oid = state.get("order_id", "")
        cust = state.get("customer") or {}
        fraud = state.get("fraud") or {}
        res = await create_human_escalation_tool.invoke(
            order_id=oid,
            customer_name=cust.get("name", "Unknown"),
            reason=f"Magentic Manager Fraud Escalation (Score: {fraud.get('score')}/100)",
            proposed_refund=0.0,
            proposed_action="Freeze Payout & Human Review",
        )
        state["escalation"] = res
        return {"agent": "human_escalation", **res}

    async def audit_fn(state: Dict[str, Any]) -> Dict[str, Any]:
        oid = state.get("order_id", "")
        order = state.get("order") or {}
        fraud = state.get("fraud") or {}
        settlement = state.get("settlement") or {}
        requires_human = bool(fraud.get("requires_human", False))
        fraud_score = float(fraud.get("score", 0))
        delay = int(order.get("delay_hours", 0))
        status_lower = (order.get("status") or "").lower()

        if requires_human:
            sev_level = "Extreme"
            action_type = "Fraud Hold & Manual Audit"
            selected_action = "Freeze Payout & Human Review"
            approver = "Human Operations Manager (Fraud Team)"
        elif delay >= 168 or "lost" in status_lower:
            sev_level = "Critical"
            action_type = "Critical Delivery Failure Recovery"
            selected_action = "Free Replacement + Partial Refund + VIP Voucher"
            approver = "Automated System (Magentic Manager)"
        elif delay >= 48:
            sev_level = "Moderate"
            action_type = "Moderate Recovery"
            selected_action = "Partial Refund + Priority Voucher"
            approver = "Automated System (Magentic Manager)"
        else:
            sev_level = "Minor"
            action_type = "Automated Minor Recovery"
            selected_action = "Formal Apology + Goodwill Voucher"
            approver = "Automated System (Magentic Manager)"

        refund_amount = float(settlement.get("refund_amount", 0.0))
        coupon_code = settlement.get("coupon_code", "N/A")

        db_res = await commit_audit_record_tool.invoke(
            order_id=oid,
            action_type=action_type,
            severity_level=sev_level,
            fraud_risk_score=fraud_score,
            refund_amount=refund_amount,
            coupon_code=coupon_code,
            selected_action=selected_action,
            executive_summary=f"MagenticBuilder run: {action_type} (Fraud Score: {fraud_score}/100)",
            approver=approver,
            requires_human_approval=requires_human,
        )

        payload = {
            "order_id": oid,
            "audit_log_id": db_res.get("audit_log_id"),
            "fraud": fraud,
            "settlement": state.get("settlement"),
            "escalation": state.get("escalation"),
        }
        digest = await compute_sha256_hash_tool.invoke(payload=payload)
        state["audit_hash"] = digest
        state["audit_log_id"] = db_res.get("audit_log_id")
        return {
            "agent": "audit_logger",
            "audit_log_id": db_res.get("audit_log_id"),
            "sha256": digest,
            "status": "finalized",
        }

    return {
        "order_investigator": MagenticSpecialistAgent("order_investigator", "Fetches order details from SQLite", order_fn, shared_state),
        "customer_profiler": MagenticSpecialistAgent("customer_profiler", "Fetches customer tier & claim history", customer_fn, shared_state),
        "delivery_tracker": MagenticSpecialistAgent("delivery_tracker", "Checks courier checkpoints & GPS proof", tracking_fn, shared_state),
        "complaint_analyzer": MagenticSpecialistAgent("complaint_analyzer", "Analyzes complaint text & chargeback threats", complaint_fn, shared_state),
        "fraud_detector": MagenticSpecialistAgent("fraud_detector", "Scores fraud risk index (0-100)", fraud_fn, shared_state),
        "compensation_calculator": MagenticSpecialistAgent("compensation_calculator", "Calculates refund & coupon", calc_fn, shared_state),
        "human_escalation": MagenticSpecialistAgent("human_escalation", "Creates pending human review ticket", escalation_fn, shared_state),
        "audit_logger": MagenticSpecialistAgent("audit_logger", "Computes SHA-256 audit hash & finalizes case", audit_fn, shared_state),
    }


# MagenticManagerBase: Manager loop class (plan, replan, pick next agent, final answer).
class ShopSphereMagenticManager(MagenticManagerBase):
    """
    Custom MagenticManagerBase implementing the Manager Agent's planning loop
    inside agent_framework.MagenticBuilder (no fixed workflow edges).
    """

    def __init__(self, max_round_count: int = 12):
        super().__init__(max_stall_count=3, max_round_count=max_round_count)
        self.called: List[str] = []
        self.order_info: Dict[str, Any] = {}
        self.latest_fraud_score: int = 0
        self.requires_human: bool = False

    def _update_from_context(self, magentic_context: MagenticContext) -> None:
        for msg in magentic_context.chat_history:
            if msg.author_name and msg.author_name not in ("magentic_manager", "user"):
                if msg.author_name not in self.called:
                    self.called.append(msg.author_name)
                if msg.author_name == "order_investigator":
                    try:
                        data = json.loads(msg.text or "{}")
                        self.order_info = data.get("order") or {}
                    except Exception:
                        pass
                if msg.author_name == "fraud_detector":
                    try:
                        data = json.loads(msg.text or "{}")
                        self.latest_fraud_score = int(data.get("score", 0))
                        self.requires_human = bool(data.get("requires_human", False))
                    except Exception:
                        pass

    async def plan(self, magentic_context: MagenticContext) -> ChatMessage:
        return ChatMessage(
            role=Role.ASSISTANT,
            author_name="magentic_manager",
            text=(
                "Dynamic Magentic Plan: Investigate the order first, gather customer/tracking/complaint "
                "evidence, run fraud detection, then dynamically choose either human_escalation (skipping "
                "compensation_calculator) or compensation_calculator, and finish with audit_logger."
            ),
        )

    async def replan(self, magentic_context: MagenticContext) -> ChatMessage:
        return await self.plan(magentic_context)

    # MagenticContext holds the shared chat_history (ChatMessage list) between Manager and agents.
    async def create_progress_ledger(self, magentic_context: MagenticContext) -> _MagenticProgressLedger:
        self._update_from_context(magentic_context)
        order_id_match = re.search(r"ORD-[A-Z0-9-]+", (magentic_context.task.text or "").upper())
        order_id = order_id_match.group(0) if order_id_match else "ORD-1001"

        delay = int(self.order_info.get("delay_hours", 0))
        amount = float(self.order_info.get("order_amount", 0.0))
        status_lower = (self.order_info.get("status") or "").lower()
        needs_complaint = delay >= 24 or "lost" in status_lower or "disputed" in status_lower
        needs_fraud = delay >= 168 or amount >= 200 or "lost" in status_lower or "disputed" in status_lower

        if "order_investigator" not in self.called:
            nxt, instr = "order_investigator", f"Fetch order details for {order_id}."
        elif "customer_profiler" not in self.called:
            nxt, instr = "customer_profiler", f"Profile customer for {order_id}."
        elif "delivery_tracker" not in self.called:
            nxt, instr = "delivery_tracker", f"Verify tracking checkpoints and GPS proof for {order_id}."
        elif needs_complaint and "complaint_analyzer" not in self.called:
            nxt, instr = "complaint_analyzer", f"Analyze complaint text for {order_id}."
        elif needs_fraud and "fraud_detector" not in self.called:
            nxt, instr = "fraud_detector", f"High-risk/value case: compute fraud risk score for {order_id}."
        elif self.requires_human and "human_escalation" not in self.called:
            nxt, instr = "human_escalation", f"Fraud score {self.latest_fraud_score}/100: escalate {order_id} and SKIP compensation calculation."
        elif (not self.requires_human) and "compensation_calculator" not in self.called:
            nxt, instr = "compensation_calculator", f"Calculate eligible compensation for {order_id}."
        elif "audit_logger" not in self.called:
            nxt, instr = "audit_logger", f"Commit audit log, compute SHA-256 hash, and finalize {order_id}."
        else:
            return _MagenticProgressLedger(
                is_request_satisfied=_MagenticProgressLedgerItem(reason="All required specialist agents completed and case audited.", answer=True),
                is_in_loop=_MagenticProgressLedgerItem(reason="No loop.", answer=False),
                is_progress_being_made=_MagenticProgressLedgerItem(reason="Done.", answer=True),
                next_speaker=_MagenticProgressLedgerItem(reason="Complete.", answer="audit_logger"),
                instruction_or_question=_MagenticProgressLedgerItem(reason="Complete.", answer=""),
            )

        return _MagenticProgressLedger(
            is_request_satisfied=_MagenticProgressLedgerItem(reason=f"Still need {nxt}.", answer=False),
            is_in_loop=_MagenticProgressLedgerItem(reason="No loop.", answer=False),
            is_progress_being_made=_MagenticProgressLedgerItem(reason=f"Delegating to {nxt}.", answer=True),
            next_speaker=_MagenticProgressLedgerItem(reason=f"Next needed specialist: {nxt}.", answer=nxt),
            instruction_or_question=_MagenticProgressLedgerItem(reason="Task instruction.", answer=instr),
        )

    async def prepare_final_answer(self, magentic_context: MagenticContext) -> ChatMessage:
        self._update_from_context(magentic_context)
        route = "FRAUD ESCALATION (skipped compensation_calculator)" if self.requires_human else "ELIGIBLE SETTLEMENT"
        return ChatMessage(
            role=Role.ASSISTANT,
            author_name="magentic_manager",
            text=f"Magentic orchestration finished. Route: {route}. Agents called: {self.called}",
        )


async def run_magentic_orchestration(
    order_id: str,
    on_event: Optional[Callable[[str, str], None]] = None,
) -> Dict[str, Any]:
    """Runs the ShopSphere AI incident recovery using agent_framework.MagenticBuilder."""
    shared_state: Dict[str, Any] = {"order_id": order_id.strip().upper()}
    participants = _make_specialists(shared_state)
    manager = ShopSphereMagenticManager()

    # MagenticBuilder: Builds the Manager-driven loop with no fixed edges.
    workflow = (
        MagenticBuilder()
        .participants(**participants)
        .with_standard_manager(manager=manager)
        .build()
    )

    trace: List[Dict[str, str]] = []
    final_answer = ""

    # workflow.run_stream: Runs the loop async and streams live Manager and agent events.
    async for ev in workflow.run_stream(f"Resolve incident for order {order_id.strip().upper()}."):
        if isinstance(ev, MagenticOrchestratorMessageEvent):
            msg = ev.message.text if ev.message else ""
            trace.append({"role": "manager", "kind": ev.kind, "text": msg})
            if on_event:
                on_event("manager", f"[{ev.kind}] {msg}")
        elif isinstance(ev, MagenticAgentMessageEvent):
            msg = ev.message.text if ev.message else ""
            trace.append({"role": ev.agent_id, "kind": "agent_reply", "text": msg})
            if on_event:
                on_event(ev.agent_id, msg)
        elif isinstance(ev, MagenticFinalResultEvent):
            final_answer = ev.message.text if ev.message else ""
        elif isinstance(ev, WorkflowOutputEvent) and not final_answer:
            final_answer = str(ev.data)

    # Save privacy-masked chat history to reports/chat_history_<ORDER_ID>.json
    clean_oid = order_id.strip().upper()
    reports_dir = os.path.join(BASE_DIR, "reports")
    os.makedirs(reports_dir, exist_ok=True)
    history_path = os.path.join(reports_dir, f"chat_history_{clean_oid}.json")
    with open(history_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "order_id": clean_oid,
                "agents_called": manager.called,
                "fraud_score": manager.latest_fraud_score,
                "requires_human": manager.requires_human,
                "final_answer": final_answer,
                "chat_history": trace,
            },
            f,
            indent=2,
        )

    return {
        "order_id": clean_oid,
        "agents_called": manager.called,
        "requires_human": manager.requires_human,
        "fraud_score": manager.latest_fraud_score,
        "final_answer": final_answer,
        "chat_history_path": history_path,
        "state": shared_state,
        "trace": trace,
    }


if __name__ == "__main__":
    import asyncio
    target = sys.argv[1] if len(sys.argv) > 1 else "ORD-1004"
    print(f"=== Running MagenticBuilder Orchestrator for {target} ===")
    res = asyncio.run(
        run_magentic_orchestration(
            target,
            on_event=lambda who, txt: print(f"  [{who}] {txt[:180]}"),
        )
    )
    print(f"\nAgents Called: {res['agents_called']}")
    print(f"Final Answer:  {res['final_answer']}")
