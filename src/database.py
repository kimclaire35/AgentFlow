"""Creates the sample inventory database and opens it safely.

Run `python -m src.database` to (re)build data/inventory.db.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "data" / "inventory.db"

# The LLM is shown this same text, so it always knows the real columns.
SCHEMA = """
CREATE TABLE inventory (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,          -- 'Electronics', 'Furniture' or 'Supplies'
    warehouse TEXT NOT NULL,         -- 'East' or 'West'
    quantity INTEGER NOT NULL,       -- units in stock
    reorder_level INTEGER NOT NULL,  -- low stock means quantity <= reorder_level
    unit_price REAL NOT NULL         -- US dollars
)
"""

# Made-up data: (name, category, warehouse, quantity, reorder_level, unit_price)
SAMPLE_ITEMS = [
    ("Laptop", "Electronics", "East", 15, 5, 899.99),
    ("Monitor", "Electronics", "East", 4, 10, 199.50),
    ("Keyboard", "Electronics", "West", 60, 20, 45.00),
    ("USB-C Cable", "Electronics", "West", 8, 50, 9.99),
    ("Desk", "Furniture", "East", 12, 4, 250.00),
    ("Office Chair", "Furniture", "West", 3, 6, 175.00),
    ("Bookshelf", "Furniture", "West", 9, 3, 120.00),
    ("Notebook", "Supplies", "East", 200, 75, 3.50),
    ("Pen Pack", "Supplies", "East", 25, 40, 6.25),
    ("Drop Cloth", "Supplies", "West", 30, 10, 14.00),
]


def create_database(db_path):
    """Build the database from scratch, replacing any existing inventory table."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # closing() closes the connection; the inner "with" commits the changes.
    with closing(sqlite3.connect(db_path)) as connection, connection:
        connection.execute("DROP TABLE IF EXISTS inventory")
        connection.execute(SCHEMA)
        # The ? placeholders let SQLite insert values safely.
        connection.executemany(
            "INSERT INTO inventory "
            "(name, category, warehouse, quantity, reorder_level, unit_price) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            SAMPLE_ITEMS,
        )


def open_read_only(db_path):
    """Open the database so that SQLite itself refuses every write."""
    if not db_path.exists():
        raise FileNotFoundError(
            f"No database at {db_path}. Create it with: python -m src.database"
        )
    return sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)


if __name__ == "__main__":
    create_database(DB_PATH)
    print(f"Created {DB_PATH} with {len(SAMPLE_ITEMS)} items")
