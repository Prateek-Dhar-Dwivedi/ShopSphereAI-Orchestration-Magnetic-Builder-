"""
ShopSphere AI (v2_orchestrator): MagenticBuilder Live Console.
Streams the dynamic Microsoft Agent Framework MagenticBuilder Manager loop
in real time with configurable visual step delay and zero fixed workflow edges.
"""
import os
import sys
import json
import time
import asyncio
import pandas as pd
import streamlit as st

V2_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if V2_ROOT not in sys.path:
    sys.path.insert(0, V2_ROOT)

from workflows.magentic_orchestrator import run_magentic_orchestration
from database.db_manager import get_db_connection, initialize_database

st.set_page_config(
    page_title="ShopSphere AI v2 — MagenticBuilder Console",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    .stApp { background-color: #F8FAFC; color: #0F172A; }
    .hero-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 1.1rem 1.4rem;
        margin-bottom: 1rem;
    }
</style>
""", unsafe_allow_html=True)

st.markdown("""
<div class="hero-card">
    <div style="font-size:0.75rem; font-weight:700; color:#2563EB; text-transform:uppercase; letter-spacing:0.06em;">
        Microsoft Agent Framework &bull; MagenticBuilder (v2_orchestrator)
    </div>
    <h2 style="margin:0.2rem 0 0.25rem 0; color:#0F172A;">Dynamic Manager-Driven Incident Recovery</h2>
    <div style="color:#475569; font-size:0.9rem;">
        Zero fixed graph edges: <b>ShopSphereMagenticManager</b> inspects <code>MagenticContext</code> on every round and dynamically invokes only the specialist <code>BaseAgent</code> needed next.
    </div>
</div>
""", unsafe_allow_html=True)

with st.sidebar:
    st.markdown("### Case Selection")
    order_id = st.radio(
        "Select Order",
        options=["ORD-1001", "ORD-1002", "ORD-1003", "ORD-1004"],
        format_func=lambda x: {
            "ORD-1001": "ORD-1001 — Minor Delay (Alice)",
            "ORD-1002": "ORD-1002 — Moderate Delay (Bob)",
            "ORD-1003": "ORD-1003 — Critical / Lost (Charlie)",
            "ORD-1004": "ORD-1004 — Disputed / Fraud (David)",
        }[x],
    )
    with st.expander("Create New Customer Incident", expanded=False):
        c_name = st.text_input("Customer Name", "")
        c_email = st.text_input("Customer Email", "")
        c_tier = st.selectbox("Customer Tier", ["Standard", "Regular", "Silver", "Gold", "Platinum"])
        c_age = st.number_input("Account Age (months)", min_value=0, value=12, step=1)
        c_claims = st.number_input("Previous Claims", min_value=0, value=0, step=1)
        o_item = st.text_input("Item Name", "")
        o_amount = st.number_input("Order Amount ($)", min_value=0.0, value=120.0, step=10.0)
        o_delay = st.number_input("Delay Hours", min_value=0, value=48, step=1)
        o_status = st.selectbox("Carrier Status", ["Delayed in Transit", "On Time", "Lost in Transit", "Delivered - Disputed"])
        comp_text = st.text_area("Complaint Text", "")
        if st.button("Submit & Run MagenticBuilder", width="stretch"):
            if not c_name.strip() or not o_item.strip():
                st.error("Please enter Customer Name and Item Name.")
            else:
                import uuid
                from datetime import datetime
                cid = f"CUST-{uuid.uuid4().hex[:6].upper()}"
                new_oid = f"ORD-{uuid.uuid4().hex[:6].upper()}"
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute(
                    "INSERT INTO customers (customer_id, name, email, tier, account_age_months, lifetime_spend, previous_complaints, previous_compensation_count) VALUES (?,?,?,?,?,?,?,?)",
                    (cid, c_name.strip(), c_email.strip() or "customer@example.com", c_tier, int(c_age), float(o_amount) * 2, int(c_claims), int(c_claims)),
                )
                cur.execute(
                    "INSERT INTO orders (order_id, customer_id, item_name, order_amount, order_date, expected_delivery, delay_hours, status, courier_name, tracking_number) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (new_oid, cid, o_item.strip(), float(o_amount), now_str, now_str, int(o_delay), o_status, "FastShip Express", f"TRK-{uuid.uuid4().hex[:8].upper()}"),
                )
                cur.execute(
                    "INSERT INTO tracking_events (order_id, timestamp, location, status_update, exception_flag, notes) VALUES (?,?,?,?,?,?)",
                    (new_oid, now_str, "Local Hub", o_status, 1 if o_delay > 0 else 0, "Driver uploaded porch photo with GPS" if "disputed" in o_status.lower() else "User-submitted tracking event"),
                )
                cur.execute(
                    "INSERT INTO customer_complaints (order_id, complaint_text, channel, contact_count, urgency_indicator) VALUES (?,?,?,?,?)",
                    (new_oid, comp_text.strip() or f"Issue reported for {o_item.strip()}", "chat", 1, "High" if o_delay >= 48 else "Medium"),
                )
                conn.commit()
                conn.close()
                st.session_state["v2_custom_order"] = new_oid
                st.session_state.pop("v2_result", None)
                st.success(f"Created {new_oid}!")
                st.rerun()

    if "v2_custom_order" in st.session_state:
        st.caption(f"Active custom order: `{st.session_state['v2_custom_order']}`")
        if st.button("Back to Demo Orders", width="stretch"):
            st.session_state.pop("v2_custom_order", None)
            st.session_state.pop("v2_result", None)
            st.rerun()
        order_id = st.session_state["v2_custom_order"]

    delay = st.slider("Orchestration Step Delay (s)", 0.0, 1.0, 0.3, 0.05)
    run_btn = st.button("Run MagenticBuilder", type="primary", width="stretch")
    reseed_btn = st.button("Re-seed Demo DB", width="stretch")
    if reseed_btn:
        initialize_database()
        st.session_state.pop("v2_custom_order", None)
        st.session_state.pop("v2_result", None)
        st.success("Database re-seeded cleanly!")
        st.rerun()

if run_btn or st.session_state.get("v2_last_order") != order_id or "v2_result" not in st.session_state:
    with st.status(f"Running MagenticBuilder Manager loop for {order_id}...", expanded=True) as status:
        def on_ev(who: str, text: str):
            if who == "manager":
                st.write(f"**[Manager]** {text}")
            else:
                st.write(f"&nbsp;&nbsp;**[{who}]** `{text[:180]}`")
            if delay > 0:
                time.sleep(delay)

        res = asyncio.run(run_magentic_orchestration(order_id, on_event=on_ev))
        st.session_state["v2_result"] = res
        st.session_state["v2_last_order"] = order_id
        status.update(
            label=f"MagenticBuilder finished {order_id} — {len(res['agents_called'])} agents called",
            state="complete",
            expanded=(delay > 0),
        )

res = st.session_state.get("v2_result")

if res:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Order", res["order_id"])
    c2.metric("Fraud Score", f"{res['fraud_score']} / 100")
    c3.metric("Human Escalation", "REQUIRED" if res["requires_human"] else "Not Needed")
    c4.metric("Agents Called", len(res["agents_called"]))

    st.info(f"**Final Manager Decision**: {res['final_answer']}")

    tab_trace, tab_state, tab_db = st.tabs(["Manager Conversation Trace", "Final Shared State", "SQLite Database"])

    with tab_trace:
        st.dataframe(pd.DataFrame(res["trace"]), width="stretch", hide_index=True)

    with tab_state:
        st.json({
            "agents_called": res["agents_called"],
            "settlement": res["state"].get("settlement"),
            "escalation": res["state"].get("escalation"),
            "fraud": res["state"].get("fraud"),
            "audit_hash": res["state"].get("audit_hash"),
        })

    with tab_db:
        conn = get_db_connection()
        for tbl in ["orders", "customers", "pending_approvals", "compensation_audit_log"]:
            st.markdown(f"**`{tbl}`**")
            st.dataframe(pd.read_sql_query(f"SELECT * FROM {tbl}", conn), width="stretch", hide_index=True)
        conn.close()
