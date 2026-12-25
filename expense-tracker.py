import os
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from fastmcp import FastMCP
from dotenv import load_dotenv


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")

CATEGORIES_PATH = BASE_DIR / "categories.json"

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is missing")


# --------------------------------------------------
# MCP SERVER
# --------------------------------------------------

mcp = FastMCP(name="Expense Tracker Server")


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

def get_connection():

    return psycopg.connect(
        DATABASE_URL,
        row_factory=dict_row,
        connect_timeout=10
    )


# --------------------------------------------------
# DATABASE INITIALIZATION
# --------------------------------------------------

def init_db():

    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS expenses (

                id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

                date DATE NOT NULL,

                amount NUMERIC(12, 2) NOT NULL
                    CHECK (amount > 0),

                category TEXT NOT NULL,

                subcategory TEXT DEFAULT '',

                note TEXT DEFAULT '',

                created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_expenses_date
            ON expenses(date)
        """)


# --------------------------------------------------
# INPUT VALIDATION
# --------------------------------------------------

def validate_date(value: str):

    try:
        return date.fromisoformat(value)

    except ValueError:
        raise ValueError(
            "Invalid date format. Use YYYY-MM-DD."
        )


def validate_amount(value: float):

    try:
        amount = Decimal(str(value))

    except (InvalidOperation, ValueError):
        raise ValueError("Invalid expense amount.")

    if not amount.is_finite() or amount <= 0:
        raise ValueError("Amount must be greater than zero.")

    if amount > Decimal("9999999999.99"):
        raise ValueError("Amount exceeds the supported limit.")

    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError("Amount cannot have more than two decimal places.")

    return amount


# --------------------------------------------------
# TOOL 1: ADD EXPENSE
# --------------------------------------------------

@mcp.tool()
def add_expense(
    date: str,
    amount: float,
    category: str,
    subcategory: str = "",
    note: str = ""
):
    """Add a new expense entry to PostgreSQL."""

    expense_date = validate_date(date)
    expense_amount = validate_amount(amount)

    if not category.strip():
        raise ValueError("Category cannot be empty.")

    with get_connection() as conn:

        result = conn.execute(
            """
            INSERT INTO expenses
            (date, amount, category, subcategory, note)

            VALUES (%s, %s, %s, %s, %s)

            RETURNING id
            """,
            (
                expense_date,
                expense_amount,
                category.strip(),
                subcategory.strip(),
                note.strip()
            )
        )

        expense_id = result.fetchone()["id"]

        return {
            "status": "ok",
            "message": "Expense added successfully.",
            "id": expense_id
        }


# --------------------------------------------------
# TOOL 2: LIST EXPENSES
# --------------------------------------------------

@mcp.tool()
def list_expenses(
    start_date: str,
    end_date: str
):
    """List expenses within an inclusive date range."""

    start = validate_date(start_date)
    end = validate_date(end_date)

    if start > end:
        raise ValueError("Start date cannot be after end date.")

    with get_connection() as conn:

        result = conn.execute(
            """
            SELECT
                id,
                date,
                amount,
                category,
                subcategory,
                note

            FROM expenses

            WHERE date BETWEEN %s AND %s

            ORDER BY date DESC, id DESC
            """,
            (start, end)
        )

        expenses = result.fetchall()

        return [
            {
                **expense,
                "date": expense["date"].isoformat(),
                "amount": str(expense["amount"])
            }
            for expense in expenses
        ]


# --------------------------------------------------
# TOOL 3: SUMMARIZE EXPENSES
# --------------------------------------------------

@mcp.tool()
def summarize(
    start_date: str,
    end_date: str,
    category: str = None
):
    """Summarize expenses by category within a date range."""

    start = validate_date(start_date)
    end = validate_date(end_date)

    if start > end:
        raise ValueError("Start date cannot be after end date.")

    query = """
        SELECT
            category,
            SUM(amount) AS total_amount,
            COUNT(*) AS expense_count

        FROM expenses

        WHERE date BETWEEN %s AND %s
    """

    params = [start, end]

    if category:

        query += " AND category = %s"

        params.append(category)

    query += """
        GROUP BY category
        ORDER BY total_amount DESC
    """

    with get_connection() as conn:

        result = conn.execute(query, params)

        summaries = result.fetchall()

        return [
            {
                "category": item["category"],
                "total_amount": str(item["total_amount"]),
                "expense_count": item["expense_count"]
            }
            for item in summaries
        ]


# --------------------------------------------------
# TOOL 4: DELETE EXPENSE
# --------------------------------------------------

@mcp.tool()
def delete_expense(expense_id: int):
    """Delete an expense using its ID."""

    if expense_id <= 0:
        raise ValueError("Expense ID must be positive.")

    with get_connection() as conn:

        result = conn.execute(
            """
            DELETE FROM expenses

            WHERE id = %s

            RETURNING id
            """,
            (expense_id,)
        )

        deleted = result.fetchone()

        if not deleted:

            return {
                "status": "error",
                "message": "Expense not found."
            }

        return {
            "status": "ok",
            "message": "Expense deleted successfully.",
            "id": deleted["id"]
        }


# --------------------------------------------------
# RESOURCE: EXPENSE CATEGORIES
# --------------------------------------------------

@mcp.resource(
    "expense://categories",
    mime_type="application/json"
)
def categories():
    """Return available expense categories."""

    if not CATEGORIES_PATH.exists():

        raise FileNotFoundError(
            "categories.json file not found."
        )

    return CATEGORIES_PATH.read_text(encoding="utf-8")


# --------------------------------------------------
# SERVER STARTUP
# --------------------------------------------------

if __name__ == "__main__":

    init_db()

    mcp.run()
