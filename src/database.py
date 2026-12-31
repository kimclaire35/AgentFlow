"""Creates the sample inventory database and opens it safely.

Run `python -m src.database` to (re)build data/inventory.db.
All data is made up. A fixed random seed makes every build identical.
"""

import random
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "inventory.db"

# The LLM is shown this same text, so it always knows the real columns.
SCHEMA = """
CREATE TABLE suppliers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    lead_time_days INTEGER NOT NULL  -- promised days from order to delivery
);

CREATE TABLE inventory (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,          -- 'Electronics', 'Furniture' or 'Supplies'
    warehouse TEXT NOT NULL,         -- 'East' or 'West'
    quantity INTEGER NOT NULL,       -- units in stock at the end of 2026-06
    reorder_level INTEGER NOT NULL,  -- low stock means quantity <= reorder_level
    unit_price REAL NOT NULL,        -- selling price in US dollars
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id)  -- usual supplier
);

CREATE TABLE purchase_orders (
    id INTEGER PRIMARY KEY,
    inventory_id INTEGER NOT NULL REFERENCES inventory(id),
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
    quantity INTEGER NOT NULL,
    unit_cost REAL NOT NULL,         -- what we paid per unit in US dollars
    ordered_on TEXT NOT NULL,        -- dates look like '2026-01-31'
    promised_on TEXT NOT NULL,
    delivered_on TEXT NOT NULL       -- delayed means delivered_on > promised_on
);

CREATE TABLE sales (
    id INTEGER PRIMARY KEY,
    inventory_id INTEGER NOT NULL REFERENCES inventory(id),
    month TEXT NOT NULL,             -- '2025-07' to '2026-06', one row per month
    units_sold INTEGER NOT NULL
);
"""

# (name, lead_time_days, chance an order is late, cost as a share of unit_price)
SUPPLIERS = [
    ("Alder Supply", 7, 0.10, 0.70),
    ("Birch Trading", 14, 0.55, 0.52),
    ("Cedar Wholesale", 10, 0.30, 0.60),
    ("Dogwood Goods", 21, 0.75, 0.57),
]

# (name, category, warehouse, quantity, reorder_level, unit_price, supplier_id)
SAMPLE_ITEMS = [
    ("Laptop", "Electronics", "East", 15, 5, 899.99, 1),
    ("Monitor", "Electronics", "East", 4, 10, 199.50, 1),
    ("Keyboard", "Electronics", "West", 60, 20, 45.00, 2),
    ("USB-C Cable", "Electronics", "West", 8, 50, 9.99, 2),
    ("Desk", "Furniture", "East", 12, 4, 250.00, 3),
    ("Office Chair", "Furniture", "West", 3, 6, 175.00, 4),
    ("Bookshelf", "Furniture", "West", 9, 3, 120.00, 4),
    ("Notebook", "Supplies", "East", 200, 75, 3.50, 3),
    ("Pen Pack", "Supplies", "East", 25, 40, 6.25, 3),
    ("Drop Cloth", "Supplies", "West", 30, 10, 14.00, 2),
]

# For each item above: (units sold in the first month, growth per month)
DEMAND = [
    (6, 0.05),
    (8, 0.06),
    (30, -0.05),
    (40, 0.08),
    (5, -0.04),
    (6, 0.09),
    (4, -0.06),
    (90, 0.03),
    (35, 0.04),
    (12, -0.05),
]

MONTHS = [f"2025-{m:02}" for m in range(7, 13)] + [f"2026-{m:02}" for m in range(1, 7)]
ORDER_COUNT = 80


def make_sales(rng):
    """One row per item per month: a steady trend plus up to 10% noise."""
    rows = []
    for item_id, (first_month, growth) in enumerate(DEMAND, start=1):
        for month_number, month in enumerate(MONTHS):
            noise = 0.9 + 0.2 * rng.random()
            units = round(first_month * (1 + growth * month_number) * noise)
            rows.append((item_id, month, units))
    return rows


def make_purchase_orders(rng):
    """Orders spread over 11 months. One in four uses a different supplier."""
    rows = []
    for number in range(ORDER_COUNT):
        item_id = number % len(SAMPLE_ITEMS) + 1
        item = SAMPLE_ITEMS[item_id - 1]
        supplier_id = item[6]
        if rng.random() < 0.25:
            supplier_id = supplier_id % len(SUPPLIERS) + 1
        _, lead_time, late_chance, cost_share = SUPPLIERS[supplier_id - 1]

        ordered = date(2025, 7, 1) + timedelta(days=number * 4)
        promised = ordered + timedelta(days=lead_time)
        if rng.random() < late_chance:
            delivered = promised + timedelta(days=1 + int(rng.random() * 10))
        else:
            delivered = promised - timedelta(days=int(rng.random() * 3))

        quantity = max(1, round(DEMAND[item_id - 1][0] * (1 + rng.random())))
        unit_cost = round(item[5] * cost_share * (0.95 + 0.1 * rng.random()), 2)
        rows.append(
            (item_id, supplier_id, quantity, unit_cost)
            + (ordered.isoformat(), promised.isoformat(), delivered.isoformat())
        )
    return rows


def create_database(db_path):
    """Build the database from scratch, replacing any existing tables."""
    rng = random.Random(42)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # closing() closes the connection; the inner "with" commits the changes.
    with closing(sqlite3.connect(db_path)) as connection, connection:
        for table in ("sales", "purchase_orders", "inventory", "suppliers"):
            connection.execute(f"DROP TABLE IF EXISTS {table}")
        connection.executescript(SCHEMA)
        # The ? placeholders let SQLite insert values safely.
        connection.executemany(
            "INSERT INTO suppliers (name, lead_time_days) VALUES (?, ?)",
            [supplier[:2] for supplier in SUPPLIERS],
        )
        connection.executemany(
            "INSERT INTO inventory (name, category, warehouse, quantity, "
            "reorder_level, unit_price, supplier_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
            SAMPLE_ITEMS,
        )
        connection.executemany(
            "INSERT INTO sales (inventory_id, month, units_sold) VALUES (?, ?, ?)",
            make_sales(rng),
        )
        connection.executemany(
            "INSERT INTO purchase_orders (inventory_id, supplier_id, quantity, "
            "unit_cost, ordered_on, promised_on, delivered_on) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            make_purchase_orders(rng),
        )


def open_read_only(db_path):
    """Open the database so that SQLite itself refuses every write."""
    if not db_path.exists():
        raise FileNotFoundError(
            f"No database at {db_path}. Create it with: python -m src.database"
        )
    return sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)


def load_schema(db_path):
    """Read the table definitions from the database itself."""
    with closing(open_read_only(db_path)) as connection:
        rows = connection.execute("SELECT sql FROM sqlite_master WHERE type = 'table'")
        return "\n\n".join(row[0] for row in rows)


if __name__ == "__main__":
    create_database(DB_PATH)
    print(f"Created {DB_PATH} with {len(SAMPLE_ITEMS)} items")
