"""
ShopSphere AI Database Manager & Seeder.
Manages SQLite connection, schemas, and seeds the 4 demonstration scenarios.
"""
import os
import sqlite3
from typing import Dict, Any, List, Optional

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ecommerce.db")
DB_PATH = os.path.abspath(DB_PATH)


def get_db_connection() -> sqlite3.Connection:
    """Returns a SQLite connection with row factory enabled."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def initialize_database():
    """Initializes tables and seeds the 4 demonstration scenarios."""
    conn = get_db_connection()
    cur = conn.cursor()

    # Drop existing tables to ensure clean updated schema
    cur.execute("DROP TABLE IF EXISTS tracking_events;")
    cur.execute("DROP TABLE IF EXISTS customer_complaints;")
    cur.execute("DROP TABLE IF EXISTS compensation_audit_log;")
    cur.execute("DROP TABLE IF EXISTS pending_approvals;")
    cur.execute("DROP TABLE IF EXISTS orders;")
    cur.execute("DROP TABLE IF EXISTS customers;")

    # 1. Customers Table
    cur.execute("""
    CREATE TABLE customers (
        customer_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        email TEXT NOT NULL,
        tier TEXT NOT NULL,
        account_age_months INTEGER NOT NULL,
        lifetime_spend REAL NOT NULL,
        previous_complaints INTEGER NOT NULL,
        previous_compensation_count INTEGER NOT NULL
    );
    """)

    # 2. Orders Table
    cur.execute("""
    CREATE TABLE orders (
        order_id TEXT PRIMARY KEY,
        customer_id TEXT NOT NULL,
        item_name TEXT NOT NULL,
        order_amount REAL NOT NULL,
        order_date TEXT NOT NULL,
        expected_delivery TEXT NOT NULL,
        delay_hours INTEGER NOT NULL,
        status TEXT NOT NULL,
        courier_name TEXT NOT NULL,
        tracking_number TEXT NOT NULL,
        FOREIGN KEY(customer_id) REFERENCES customers(customer_id)
    );
    """)

    # 3. Tracking Events Table
    cur.execute("""
    CREATE TABLE tracking_events (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id TEXT NOT NULL,
        timestamp TEXT NOT NULL,
        location TEXT NOT NULL,
        status_update TEXT NOT NULL,
        exception_flag INTEGER DEFAULT 0,
        notes TEXT,
        FOREIGN KEY(order_id) REFERENCES orders(order_id)
    );
    """)

    # 4. Customer Complaints Table
    cur.execute("""
    CREATE TABLE customer_complaints (
        complaint_id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id TEXT NOT NULL,
        complaint_text TEXT NOT NULL,
        channel TEXT NOT NULL,
        contact_count INTEGER NOT NULL,
        urgency_indicator TEXT,
        FOREIGN KEY(order_id) REFERENCES orders(order_id)
    );
    """)

    # 5. Compensation Audit Log Table
    cur.execute("""
    CREATE TABLE compensation_audit_log (
        log_id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id TEXT NOT NULL,
        scenario_type TEXT NOT NULL,
        severity_level TEXT NOT NULL,
        fraud_risk_score REAL NOT NULL,
        refund_amount REAL NOT NULL,
        coupon_code TEXT,
        action_type TEXT NOT NULL,
        resolution_note TEXT NOT NULL,
        approved_by TEXT NOT NULL,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(order_id) REFERENCES orders(order_id)
    );
    """)

    # 6. Pending Approvals Table (Human-in-the-Loop)
    cur.execute("""
    CREATE TABLE pending_approvals (
        approval_id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id TEXT NOT NULL UNIQUE,
        customer_name TEXT NOT NULL,
        reason_for_escalation TEXT NOT NULL,
        proposed_refund REAL NOT NULL,
        proposed_action TEXT NOT NULL,
        status TEXT DEFAULT 'Pending',
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        reviewed_at DATETIME,
        reviewed_by TEXT,
        decision_notes TEXT,
        FOREIGN KEY(order_id) REFERENCES orders(order_id)
    );
    """)

    # --------------------------------------------------------------------------
    # Seed Data: 4 Distinct Scenarios
    # --------------------------------------------------------------------------
    
    # 1. Customers
    customers_data = [
        # Scenario A: Regular Customer, 0 claims, happy account
        ("CUST-101", "Alice Smith", "alice.smith@example.com", "Regular", 14, 420.00, 0, 0),
        # Scenario B: Premium Silver Member, 1 previous minor claim
        ("CUST-102", "Bob Jones", "bob.jones@example.com", "Silver", 28, 1850.00, 1, 1),
        # Scenario C: High-Value VIP Gold Customer, 2 claims
        ("CUST-103", "Charlie Brown", "charlie.brown@example.com", "Gold", 42, 4900.00, 2, 2),
        # Scenario D: Chronic Disputer / Standard Member, 4 previous claims (Fraud Alert!)
        ("CUST-104", "David Miller", "david.miller@example.com", "Standard", 3, 210.00, 4, 4),
    ]
    cur.executemany("""
    INSERT INTO customers (customer_id, name, email, tier, account_age_months, lifetime_spend, previous_complaints, previous_compensation_count)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, customers_data)

    # 2. Orders
    orders_data = [
        # Scenario A: Minor Delay (4 hours)
        ("ORD-1001", "CUST-101", "Wireless Ergonomic Mouse", 45.00, "2026-11-04 10:00", "2026-11-06 14:00", 4, "Delayed in Transit", "FastShip Express", "FS-889102"),
        # Scenario B: Moderate Delay (48 hours / 2 days)
        ("ORD-1002", "CUST-102", "Mechanical RGB Gaming Keyboard", 135.00, "2026-11-01 09:30", "2026-11-04 12:00", 48, "Delayed in Transit", "SwiftLogistics", "SL-441092"),
        # Scenario C: Critical Delivery Failure (168 hours / 7 days, Lost in Transit)
        ("ORD-1003", "CUST-103", "Noise-Cancelling Studio Pro Headphones", 350.00, "2026-10-27 15:00", "2026-10-30 18:00", 168, "Lost in Transit", "Apex Freight", "AF-992014"),
        # Scenario D: Extreme Incident / Delivery Disputed (288 hours / 12 days, Marked Delivered but disputed)
        ("ORD-1004", "CUST-104", "Ultra-HD 4K Action Camera", 280.00, "2026-10-20 11:00", "2026-10-25 17:00", 288, "Delivered - Disputed", "MetroCourier", "MC-773199"),
    ]
    cur.executemany("""
    INSERT INTO orders (order_id, customer_id, item_name, order_amount, order_date, expected_delivery, delay_hours, status, courier_name, tracking_number)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, orders_data)

    # 3. Tracking Events
    tracking_data = [
        # ORD-1001
        ("ORD-1001", "2026-11-04 14:00", "Central Hub", "Package Sorted", 0, "Normal dispatch"),
        ("ORD-1001", "2026-11-06 12:00", "Local Distribution Center", "Out for Delivery (Delayed traffic)", 0, "ETA shifted by 4 hours"),

        # ORD-1002
        ("ORD-1002", "2026-11-01 12:00", "Regional Sorting Depot", "Dispatched to regional hub", 0, "On schedule"),
        ("ORD-1002", "2026-11-03 08:00", "Highway Transfer Point", "Weather delay encountered", 1, "Severe rainstorm holding truck"),
        ("ORD-1002", "2026-11-05 10:00", "Local Depot", "Package Scanned at Arrival", 0, "Delayed 48 hours"),

        # ORD-1003
        ("ORD-1003", "2026-10-28 10:00", "Origin Hub", "Scanned at Departure", 0, "Dispatched"),
        ("ORD-1003", "2026-10-29 18:00", "Midway Crossdock", "Last Known Scan", 1, "Trailer uncoupled for maintenance"),
        ("ORD-1003", "2026-11-05 09:00", "Midway Crossdock", "Carrier Exception: Package Untraceable", 1, "Declared Lost in Transit by Carrier"),

        # ORD-1004
        ("ORD-1004", "2026-10-21 09:00", "Fulfillment Center", "Shipped", 0, "On schedule"),
        ("ORD-1004", "2026-10-25 16:30", "Customer Address", "Delivered to Porch - GPS Confirmed", 0, "Driver uploaded porch photo with geolocation match"),
    ]
    cur.executemany("""
    INSERT INTO tracking_events (order_id, timestamp, location, status_update, exception_flag, notes)
    VALUES (?, ?, ?, ?, ?, ?)
    """, tracking_data)

    # 4. Customer Complaints
    complaints_data = [
        ("ORD-1001", "My order ORD-1001 was supposed to arrive at 2 PM today. It is now 6 PM and not here yet. Can you check?", "Chat", 1, "Low"),
        ("ORD-1002", "Order ORD-1002 is 2 days late! I needed this keyboard for a client setup on Wednesday. Very frustrated.", "Email", 2, "Medium"),
        ("ORD-1003", "Where are my headphones (ORD-1003)? It has been a full week past delivery date! Tracking shows no movement for 6 days. I demand an immediate resolution!", "Phone", 3, "High"),
        ("ORD-1004", "Tracking says delivered on the 25th, but I never received anything! I checked everywhere. Give me a full refund immediately or I will charge back with my bank!", "Email", 4, "Extreme"),
    ]
    cur.executemany("""
    INSERT INTO customer_complaints (order_id, complaint_text, channel, contact_count, urgency_indicator)
    VALUES (?, ?, ?, ?, ?)
    """, complaints_data)

    conn.commit()
    conn.close()
    print(f"ShopSphere AI database initialized and seeded at: {DB_PATH}")


if __name__ == "__main__":
    initialize_database()
