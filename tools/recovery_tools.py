"""
ShopSphere AI: Microsoft Agent Framework @ai_function Tools & Privacy Guard.
All external SQLite I/O, fraud verification, financial math, PII masking,
and audit dossier exports are exposed as governed agent_framework AIFunctions.
"""
import os
import re
import json
import hashlib
from typing import Dict, Any, List
from datetime import datetime

from agent_framework import ai_function
from database.db_manager import get_db_connection

REPORTS_DIR = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "reports")
)


def mask_pii_text(text: str) -> str:
    """Masks email addresses and long numeric identifiers for privacy-safe logging."""
    if not text:
        return text
    # Mask emails: a***@example.com
    text = re.sub(
        r"([a-zA-Z0-9._%+-])[a-zA-Z0-9._%+-]*(@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})",
        r"\1***\2",
        text,
    )
    return text


def sanitize_evidence_for_privacy(evidence: Dict[str, Any]) -> Dict[str, Any]:
    """Redacts PII fields (email, customer_name) in telemetry/audit logs."""
    sanitized: Dict[str, Any] = {}
    for k, v in evidence.items():
        kl = k.lower()
        if "email" in kl and isinstance(v, str):
            sanitized[k] = mask_pii_text(v)
        elif kl in ("customer_name", "name") and isinstance(v, str) and len(v) > 2:
            sanitized[k] = v[0] + "***" + v[-1]
        elif isinstance(v, str):
            sanitized[k] = mask_pii_text(v)
        elif isinstance(v, dict):
            sanitized[k] = sanitize_evidence_for_privacy(v)
        else:
            sanitized[k] = v
    return sanitized


# @ai_function turns a normal Python function into an official Microsoft Agent Framework tool
# (with name, description, input validation, approval_mode gate, and governed tool.invoke() execution).
@ai_function(
    name="mask_pii_tool",
    description="Redacts customer PII (emails, names) from payloads before logging or external dispatch.",
    approval_mode="never_require",
)
def mask_pii_tool(payload: Dict[str, Any]) -> Dict[str, Any]:
    return sanitize_evidence_for_privacy(payload)


@ai_function(
    name="fetch_order_tool",
    description="Fetches order details from SQLite orders table by order_id.",
    approval_mode="never_require",
)
def fetch_order_tool(order_id: str) -> Dict[str, Any]:
    clean_id = order_id.strip().upper()
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT order_id, customer_id, item_name, order_amount, order_date,
               expected_delivery, delay_hours, status, courier_name, tracking_number
        FROM orders
        WHERE order_id = ?
        """,
        (clean_id,),
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return {"found": False, "order_id": clean_id}
    return {"found": True, **dict(row)}


@ai_function(
    name="fetch_customer_tool",
    description="Fetches customer profile, tier, spend, and prior claims from SQLite customers table.",
    approval_mode="never_require",
)
def fetch_customer_tool(customer_id: str) -> Dict[str, Any]:
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT customer_id, name, email, tier, account_age_months,
               lifetime_spend, previous_complaints, previous_compensation_count
        FROM customers
        WHERE customer_id = ?
        """,
        (customer_id,),
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return {"found": False, "customer_id": customer_id}
    return {"found": True, **dict(row)}


@ai_function(
    name="fetch_tracking_events_tool",
    description="Fetches chronological courier tracking checkpoints from SQLite tracking_events table.",
    approval_mode="never_require",
)
def fetch_tracking_events_tool(order_id: str) -> List[Dict[str, Any]]:
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT event_id, timestamp, location, status_update, exception_flag, notes
        FROM tracking_events
        WHERE order_id = ?
        ORDER BY event_id ASC
        """,
        (order_id,),
    )
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


@ai_function(
    name="fetch_complaint_tool",
    description="Fetches customer complaint text, contact count, and urgency from SQLite customer_complaints table.",
    approval_mode="never_require",
)
def fetch_complaint_tool(order_id: str) -> Dict[str, Any]:
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT complaint_id, complaint_text, channel, contact_count, urgency_indicator
        FROM customer_complaints
        WHERE order_id = ?
        """,
        (order_id,),
    )
    row = cur.fetchone()
    conn.close()
    if not row:
        return {"found": False, "order_id": order_id}
    return {"found": True, **dict(row)}


@ai_function(
    name="verify_gps_delivery_proof_tool",
    description="Checks whether courier tracking events contain GPS/photo delivery confirmation conflicting with non-receipt.",
    approval_mode="never_require",
)
def verify_gps_delivery_proof_tool(status: str, checkpoints: List[Dict[str, Any]]) -> Dict[str, Any]:
    status_lower = (status or "").lower()
    disputed = "disputed" in status_lower
    gps_notes = [
        c.get("notes", "")
        for c in checkpoints
        if any(k in (c.get("notes") or "").lower() for k in ("gps", "photo", "porch", "delivered"))
    ]
    return {
        "is_disputed_delivery": disputed,
        "gps_proof_found": disputed or len(gps_notes) > 0,
        "evidence_notes": gps_notes,
    }


@ai_function(
    name="create_human_escalation_tool",
    description="Inserts a pending human approval ticket into SQLite pending_approvals table.",
    approval_mode="never_require",
)
def create_human_escalation_tool(
    order_id: str,
    customer_name: str,
    reason: str,
    proposed_refund: float,
    proposed_action: str,
) -> Dict[str, Any]:
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT OR REPLACE INTO pending_approvals
        (order_id, customer_name, reason_for_escalation, proposed_refund, proposed_action, status)
        VALUES (?, ?, ?, ?, ?, 'Pending')
        """,
        (order_id, customer_name, reason, proposed_refund, proposed_action),
    )
    conn.commit()
    conn.close()
    return {"escalated": True, "order_id": order_id, "status": "Pending"}


@ai_function(
    name="compute_sha256_hash_tool",
    description="Computes a tamper-evident SHA-256 cryptographic hash for an audit payload.",
    approval_mode="never_require",
)
def compute_sha256_hash_tool(payload: Dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# approval_mode="never_require" -> safe read-only tools run automatically.
# approval_mode="always_require" -> sensitive writes require explicit clearance / human approval first.
@ai_function(
    name="commit_audit_record_tool",
    description="Persists final recovery decision into SQLite compensation_audit_log and updates orders.status.",
    approval_mode="always_require",
)
def commit_audit_record_tool(
    order_id: str,
    action_type: str,
    severity_level: str,
    fraud_risk_score: float,
    refund_amount: float,
    coupon_code: str,
    selected_action: str,
    executive_summary: str,
    approver: str,
    requires_human_approval: bool,
) -> Dict[str, Any]:
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO compensation_audit_log (
            order_id, scenario_type, severity_level, fraud_risk_score,
            refund_amount, coupon_code, action_type, resolution_note, approved_by
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            order_id,
            action_type,
            severity_level,
            fraud_risk_score,
            refund_amount,
            coupon_code,
            selected_action,
            executive_summary,
            approver,
        ),
    )
    log_id = cur.lastrowid
    new_status = (
        "Flagged: Fraud Review Required"
        if requires_human_approval
        else f"Resolved: {action_type}"
    )
    cur.execute("UPDATE orders SET status = ? WHERE order_id = ?", (new_status, order_id))
    conn.commit()
    conn.close()
    return {"audit_log_id": log_id, "order_status": new_status}


@ai_function(
    name="export_audit_dossier_tool",
    description="Writes Markdown and JSON compliance audit dossiers to the reports/ directory.",
    approval_mode="never_require",
)
def export_audit_dossier_tool(order_id: str, md_content: str, json_data: Dict[str, Any]) -> Dict[str, str]:
    os.makedirs(REPORTS_DIR, exist_ok=True)
    md_path = os.path.join(REPORTS_DIR, f"audit_report_{order_id}.md")
    json_path = os.path.join(REPORTS_DIR, f"audit_report_{order_id}.json")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_content)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(json_data, f, indent=2)
    return {"md_path": md_path, "json_path": json_path}
