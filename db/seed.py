import os
import random
from datetime import datetime, timedelta
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv
from passlib.context import CryptContext

load_dotenv()

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

SEGMENTS = ["Enterprise", "Mid-Market", "SMB", "Consumer"]
CITIES = [
    ("New York", "USA"),
    ("San Francisco", "USA"),
    ("Austin", "USA"),
    ("London", "UK"),
    ("Berlin", "Germany"),
    ("Toronto", "Canada"),
    ("Singapore", "Singapore"),
    ("Bengaluru", "India"),
    ("Sydney", "Australia"),
    ("Paris", "France"),
]
FIRST_NAMES = [
    "Ava", "Liam", "Noah", "Emma", "Sophia", "Mason", "Olivia", "Ethan",
    "Mia", "Lucas", "Amelia", "Logan", "Harper", "Elijah", "Priya", "Arjun",
    "Clara", "Mateo", "Zoe", "Daniel",
]
LAST_NAMES = [
    "Patel", "Smith", "Johnson", "Chen", "Garcia", "Miller", "Kim", "Brown",
    "Wilson", "Taylor", "Anderson", "Thomas", "Moore", "Martin", "Lee", "Walker",
]
PRODUCT_CATALOG = [
    ("SKU-EL-101", "ProBook 14 Laptop", "Electronics", 1299.00, 880.00),
    ("SKU-EL-102", "UltraView 27 Monitor", "Electronics", 449.00, 275.00),
    ("SKU-EL-103", "NoiseCancel Studio Headphones", "Electronics", 299.00, 145.00),
    ("SKU-EL-104", "MechKey Wireless Keyboard", "Electronics", 149.00, 72.00),
    ("SKU-EL-105", "Precision Ergonomic Mouse", "Electronics", 89.00, 38.00),
    ("SKU-EL-106", "Thunderbolt 4 Dock", "Electronics", 249.00, 128.00),
    ("SKU-EL-107", "4K Conferencing Webcam", "Electronics", 179.00, 85.00),
    ("SKU-EL-108", "Portable SSD 2TB", "Electronics", 199.00, 105.00),
    ("SKU-SW-201", "CloudSync Pro Annual", "Software", 240.00, 35.00),
    ("SKU-SW-202", "DataGuard Endpoint Suite", "Software", 180.00, 28.00),
    ("SKU-SW-203", "TeamFlow Project Seat", "Software", 144.00, 20.00),
    ("SKU-SW-204", "SQL Insights BI License", "Software", 499.00, 60.00),
    ("SKU-SW-205", "VaultPass Enterprise", "Software", 120.00, 18.00),
    ("SKU-SW-206", "DesignForge Creative Pack", "Software", 360.00, 48.00),
    ("SKU-OF-301", "ErgoMesh Task Chair", "Office", 420.00, 230.00),
    ("SKU-OF-302", "Motorized Standing Desk", "Office", 680.00, 390.00),
    ("SKU-OF-303", "Dual Monitor Arm", "Office", 129.00, 58.00),
    ("SKU-OF-304", "Acoustic Desk Partition", "Office", 159.00, 74.00),
    ("SKU-OF-305", "LED Architect Desk Lamp", "Office", 79.00, 32.00),
    ("SKU-OF-306", "Executive Whiteboard 48x36", "Office", 199.00, 95.00),
    ("SKU-AC-401", "Braided USB-C Cable 2m", "Accessories", 24.00, 6.00),
    ("SKU-AC-402", "Aluminum Laptop Stand", "Accessories", 59.00, 22.00),
    ("SKU-AC-403", "Leather Tech Organizer", "Accessories", 49.00, 19.00),
    ("SKU-AC-404", "Privacy Screen Filter 14in", "Accessories", 45.00, 15.00),
    ("SKU-AC-405", "GaN Fast Charger 100W", "Accessories", 69.00, 27.00),
    ("SKU-AC-406", "Travel Sleeve 15in", "Accessories", 39.00, 14.00),
    ("SKU-HM-501", "Smart Air Purifier", "Home", 229.00, 118.00),
    ("SKU-HM-502", "Wi-Fi Mesh Router Pair", "Home", 279.00, 150.00),
    ("SKU-HM-503", "Smart Thermostat Hub", "Home", 169.00, 82.00),
    ("SKU-HM-504", "Precision Coffee Scale", "Home", 65.00, 25.00),
]
PAYMENT_METHODS = ["credit_card", "bank_transfer", "paypal", "wire"]
REFUND_REASONS = [
    "Damaged during shipping",
    "Wrong item ordered",
    "Product did not meet expectations",
    "Duplicate order",
    "Late delivery",
]


def _get_admin_connection(database: str | None = None):
    return mysql.connector.connect(
        host=os.getenv("MYSQL_HOST", "localhost"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_ADMIN_USER", "root"),
        password=os.getenv("MYSQL_ADMIN_PASSWORD", ""),
        database=database,
    )


def apply_schema() -> None:
    schema_path = Path(__file__).resolve().parent / "schema.sql"
    sql_script = schema_path.read_text(encoding="utf-8")
    conn = _get_admin_connection()
    try:
        cursor = conn.cursor()
        for statement in sql_script.split(";"):
            stmt = statement.strip()
            if stmt:
                cursor.execute(stmt)
        conn.commit()
        cursor.close()
    finally:
        conn.close()


def seed_database() -> dict[str, int]:
    rng = random.Random(42)
    base_date = datetime(2025, 1, 1, 9, 0, 0)
    db_name = os.getenv("MYSQL_DATABASE", "sql_copilot_db")

    conn = _get_admin_connection(database=db_name)
    try:
        cursor = conn.cursor()
        # Reset tables in reverse FK order for idempotent deterministic seeding.
        cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
        for tbl in ("refunds", "payments", "order_items", "orders", "products", "customers", "users"):
            cursor.execute(f"TRUNCATE TABLE {tbl}")
        cursor.execute("SET FOREIGN_KEY_CHECKS = 1")

        customers = []
        for idx in range(1, 201):
            first = rng.choice(FIRST_NAMES)
            last = rng.choice(LAST_NAMES)
            city, country = rng.choice(CITIES)
            created_at = base_date + timedelta(days=rng.randint(0, 300), hours=rng.randint(0, 23))
            customers.append((
                f"{first} {last}",
                f"{first.lower()}.{last.lower()}{idx}@example.com",
                rng.choices(SEGMENTS, weights=[20, 30, 30, 20])[0],
                city,
                country,
                created_at,
            ))
        cursor.executemany(
            "INSERT INTO customers (full_name, email, segment, city, country, created_at) VALUES (%s, %s, %s, %s, %s, %s)",
            customers,
        )

        cursor.executemany(
            "INSERT INTO products (sku, name, category, unit_price, cost_price) VALUES (%s, %s, %s, %s, %s)",
            PRODUCT_CATALOG,
        )

        orders = []
        order_items = []
        payments = []
        refunds = []

        for order_id in range(1, 421):
            customer_id = rng.randint(1, 200)
            order_dt = base_date.date() + timedelta(days=rng.randint(0, 360))
            status = rng.choices(
                ["completed", "processing", "cancelled", "refunded"],
                weights=[68, 12, 10, 10],
            )[0]
            shipping_dt = (
                order_dt + timedelta(days=rng.randint(1, 5))
                if status in ("completed", "refunded")
                else None
            )

            item_count = rng.randint(1, 3)
            chosen_products = rng.sample(range(1, len(PRODUCT_CATALOG) + 1), k=item_count)
            total_amount = 0.0
            for prod_id in chosen_products:
                qty = rng.randint(1, 4)
                price = PRODUCT_CATALOG[prod_id - 1][3]
                total_amount += qty * price
                order_items.append((order_id, prod_id, qty, price))

            total_amount = round(total_amount, 2)
            orders.append((customer_id, order_dt, status, shipping_dt, total_amount))

            if status != "cancelled":
                pay_status = "refunded" if status == "refunded" else ("paid" if status == "completed" else "pending")
                paid_at = datetime.combine(order_dt, datetime.min.time()) + timedelta(hours=rng.randint(1, 36))
                payments.append((order_id, rng.choice(PAYMENT_METHODS), pay_status, total_amount, paid_at))

            if status == "refunded":
                refund_amt = round(total_amount * rng.choice([0.5, 1.0, 1.0]), 2)
                refunded_at = datetime.combine(order_dt, datetime.min.time()) + timedelta(days=rng.randint(3, 14))
                refunds.append((order_id, refund_amt, rng.choice(REFUND_REASONS), refunded_at))

        cursor.executemany(
            "INSERT INTO orders (customer_id, order_date, status, shipping_date, total_amount) VALUES (%s, %s, %s, %s, %s)",
            orders,
        )
        cursor.executemany(
            "INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES (%s, %s, %s, %s)",
            order_items,
        )
        cursor.executemany(
            "INSERT INTO payments (order_id, payment_method, payment_status, paid_amount, paid_at) VALUES (%s, %s, %s, %s, %s)",
            payments,
        )
        cursor.executemany(
            "INSERT INTO refunds (order_id, refund_amount, reason, refunded_at) VALUES (%s, %s, %s, %s)",
            refunds,
        )

        demo_users = [
            ("analyst_demo", pwd_context.hash("analyst123"), "analyst"),
            ("admin_demo", pwd_context.hash("admin123"), "admin"),
        ]
        cursor.executemany(
            "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, %s)",
            demo_users,
        )
        conn.commit()
        cursor.close()
        return {
            "customers": len(customers),
            "products": len(PRODUCT_CATALOG),
            "orders": len(orders),
            "order_items": len(order_items),
            "payments": len(payments),
            "refunds": len(refunds),
            "users": len(demo_users),
        }
    finally:
        conn.close()


if __name__ == "__main__":
    apply_schema()
    counts = seed_database()
    total_analytics = sum(v for k, v in counts.items() if k != "users")
    print(f"Seeded sql_copilot_db successfully ({total_analytics} analytics rows): {counts}")
