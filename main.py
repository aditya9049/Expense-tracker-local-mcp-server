from fastmcp import FastMCP
import os
import sqlite3
import json
import calendar
from datetime import datetime
from typing import Optional, Any

DB_PATH = os.path.join(os.path.dirname(__file__), "expenses.db")
CATEGORIES_PATH = os.path.join(os.path.dirname(__file__), "categories.json")

mcp = FastMCP("ExpenseTracker")


# ---------------------------------------------------------------------------
# Database & Category Helpers
# ---------------------------------------------------------------------------

def init_db():
    with sqlite3.connect(DB_PATH) as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS expenses(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                amount REAL NOT NULL,
                category TEXT NOT NULL,
                subcategory TEXT DEFAULT '',
                note TEXT DEFAULT '',
                updated_at TEXT DEFAULT ''
            )
        """)
        try:
            c.execute("ALTER TABLE expenses ADD COLUMN updated_at TEXT DEFAULT ''")
        except sqlite3.OperationalError:
            pass


DEFAULT_CATEGORIES = {
    "Food": ["Groceries", "Dining Out", "Tea & Snacks"],
    "Transport": ["Fuel", "Public Transit", "Auto/Rickshaw", "Parking"],
    "Housing": ["Rent", "Electricity", "Water", "Maintenance"],
    "Entertainment": ["Movies", "OTT Subscriptions", "Games", "Outings"],
    "Healthcare": ["Doctor", "Pharmacy", "Lab Tests", "Insurance"],
    "Shopping": ["Clothing", "Electronics", "Household", "Online Shopping"],
    "Education": ["Courses", "Books", "Stationery"],
    "Bills & Utilities": ["Mobile Recharge", "Internet", "Credit Card"],
    "Other": [],
}


def _ensure_categories():
    if not os.path.exists(CATEGORIES_PATH):
        with open(CATEGORIES_PATH, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CATEGORIES, f, indent=2, ensure_ascii=False)


def load_categories() -> dict:
    _ensure_categories()
    with open(CATEGORIES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_categories(categories: dict):
    with open(CATEGORIES_PATH, "w", encoding="utf-8") as f:
        json.dump(categories, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Validation Helpers
# ---------------------------------------------------------------------------

def _validate_date(date_str: str) -> str:
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
        return date_str
    except ValueError:
        raise ValueError(f"Invalid date '{date_str}'. Expected YYYY-MM-DD.")


def _validate_amount(amount: float) -> float:
    if not isinstance(amount, (int, float)):
        raise ValueError("Amount must be a number.")
    if amount <= 0:
        raise ValueError(f"Amount must be greater than 0, got {amount}.")
    return float(amount)


def _validate_category(category: str) -> str:
    cats = load_categories()
    if category not in cats:
        raise ValueError(
            f"Category '{category}' not found. Available: {', '.join(sorted(cats.keys()))}"
        )
    return category


def _row_to_dict(row: tuple, cols: list[str]) -> dict[str, Any]:
    return dict(zip(cols, row))


# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------

init_db()
_ensure_categories()


# ---------------------------------------------------------------------------
# CRUD Tools
# ---------------------------------------------------------------------------

@mcp.tool()
def add_expense(
    amount: float,
    category: str,
    date: Optional[str] = None,
    subcategory: str = "",
    note: str = "",
) -> dict:
    '''Add a new expense entry. Date defaults to today if not provided.'''
    if date is None:
        date = datetime.now().strftime("%Y-%m-%d")
    valid_date = _validate_date(date)
    valid_amount = _validate_amount(amount)
    valid_category = _validate_category(category)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(
            "INSERT INTO expenses(date, amount, category, subcategory, note, updated_at) VALUES (?,?,?,?,?,?)",
            (valid_date, valid_amount, valid_category, subcategory, note, now),
        )
        return {"status": "ok", "id": cur.lastrowid}


@mcp.tool()
def get_expense(id: int) -> dict:
    '''Fetch a single expense by its ID.'''
    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(
            "SELECT id, date, amount, category, subcategory, note, updated_at FROM expenses WHERE id = ?",
            (id,),
        )
        row = cur.fetchone()
        if not row:
            raise ValueError(f"Expense with id {id} not found.")
        cols = [d[0] for d in cur.description]
        return _row_to_dict(row, cols)


@mcp.tool()
def update_expense(
    id: int,
    date: Optional[str] = None,
    amount: Optional[float] = None,
    category: Optional[str] = None,
    subcategory: Optional[str] = None,
    note: Optional[str] = None,
) -> dict:
    '''Update an existing expense. Only provided fields are changed.'''
    sets = []
    params: list[Any] = []

    if date is not None:
        sets.append("date = ?")
        params.append(_validate_date(date))
    if amount is not None:
        sets.append("amount = ?")
        params.append(_validate_amount(amount))
    if category is not None:
        sets.append("category = ?")
        params.append(_validate_category(category))
    if subcategory is not None:
        sets.append("subcategory = ?")
        params.append(subcategory)
    if note is not None:
        sets.append("note = ?")
        params.append(note)

    if not sets:
        raise ValueError("No fields provided to update.")

    sets.append("updated_at = ?")
    params.append(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    params.append(id)

    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(
            f"UPDATE expenses SET {', '.join(sets)} WHERE id = ?",
            params,
        )
        if cur.rowcount == 0:
            raise ValueError(f"Expense with id {id} not found.")
        return {"status": "ok", "id": id}


@mcp.tool()
def delete_expense(id: int) -> dict:
    '''Delete an expense by its ID.'''
    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute("DELETE FROM expenses WHERE id = ?", (id,))
        if cur.rowcount == 0:
            raise ValueError(f"Expense with id {id} not found.")
        return {"status": "ok", "deleted_id": id}


@mcp.tool()
def list_expenses(start_date: str, end_date: str) -> list:
    '''List expenses within an inclusive date range.'''
    _validate_date(start_date)
    _validate_date(end_date)
    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(
            "SELECT id, date, amount, category, subcategory, note FROM expenses WHERE date BETWEEN ? AND ? ORDER BY date ASC, id ASC",
            (start_date, end_date),
        )
        cols = [d[0] for d in cur.description]
        return [_row_to_dict(r, cols) for r in cur.fetchall()]


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

@mcp.tool()
def search_expenses(
    query: str,
    field: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> list:
    '''Search expenses by keyword across note, category, and subcategory. Optionally narrow by field or date range.'''
    if field is not None and field not in ("note", "category", "subcategory"):
        raise ValueError("field must be one of: note, category, subcategory")

    wheres = []
    params: list[Any] = []

    if field:
        wheres.append(f"{field} LIKE ?")
        params.append(f"%{query}%")
    else:
        wheres.append("(note LIKE ? OR category LIKE ? OR subcategory LIKE ?)")
        params.extend([f"%{query}%"] * 3)

    if start_date is not None:
        _validate_date(start_date)
        wheres.append("date >= ?")
        params.append(start_date)
    if end_date is not None:
        _validate_date(end_date)
        wheres.append("date <= ?")
        params.append(end_date)

    sql = "SELECT id, date, amount, category, subcategory, note FROM expenses WHERE "
    sql += " AND ".join(wheres)
    sql += " ORDER BY date ASC, id ASC"

    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(sql, params)
        cols = [d[0] for d in cur.description]
        return [_row_to_dict(r, cols) for r in cur.fetchall()]


# ---------------------------------------------------------------------------
# Categories Management + Resource
# ---------------------------------------------------------------------------

@mcp.tool()
def manage_categories(
    action: str,
    category: str,
    subcategories: Optional[list[str]] = None,
) -> dict:
    '''Manage expense categories. Actions: list, add, remove, add_sub, remove_sub.'''
    cats = load_categories()

    if action == "list":
        return {"categories": cats}

    if action == "add":
        if category in cats:
            raise ValueError(f"Category '{category}' already exists.")
        cats[category] = subcategories or []
        _save_categories(cats)
        return {"status": "ok", "message": f"Category '{category}' added."}

    if action == "remove":
        if category not in cats:
            raise ValueError(f"Category '{category}' not found.")
        del cats[category]
        _save_categories(cats)
        return {"status": "ok", "message": f"Category '{category}' removed."}

    if action == "add_sub":
        if category not in cats:
            raise ValueError(f"Category '{category}' not found.")
        if not subcategories:
            raise ValueError("Provide at least one subcategory to add.")
        existing = cats[category]
        for s in subcategories:
            if s not in existing:
                existing.append(s)
        _save_categories(cats)
        return {"status": "ok", "message": f"Subcategories added to '{category}'."}

    if action == "remove_sub":
        if category not in cats:
            raise ValueError(f"Category '{category}' not found.")
        if not subcategories:
            raise ValueError("Provide at least one subcategory to remove.")
        cats[category] = [s for s in cats[category] if s not in subcategories]
        _save_categories(cats)
        return {"status": "ok", "message": f"Subcategories removed from '{category}'."}

    raise ValueError(f"Unknown action '{action}'. Use: list, add, remove, add_sub, remove_sub")


@mcp.resource("expense://categories", mime_type="application/json")
def categories() -> str:
    '''Serve category definitions as a JSON resource.'''
    _ensure_categories()
    with open(CATEGORIES_PATH, "r", encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------------------
# Summarize (existing, with type hints)
# ---------------------------------------------------------------------------

@mcp.tool()
def summarize(start_date: str, end_date: str, category: Optional[str] = None) -> list:
    '''Summarize expenses by category within an inclusive date range.'''
    _validate_date(start_date)
    _validate_date(end_date)

    query = "SELECT category, SUM(amount) AS total_amount FROM expenses WHERE date BETWEEN ? AND ?"
    params: list[Any] = [start_date, end_date]

    if category is not None:
        query += " AND category = ?"
        params.append(category)

    query += " GROUP BY category ORDER BY category ASC"

    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(query, params)
        cols = [d[0] for d in cur.description]
        return [_row_to_dict(r, cols) for r in cur.fetchall()]


# ---------------------------------------------------------------------------
# Analytics Tools
# ---------------------------------------------------------------------------

@mcp.tool()
def daily_spending(date: str) -> dict:
    '''Get all expenses for a specific day with the total.'''
    _validate_date(date)
    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(
            "SELECT id, date, amount, category, subcategory, note FROM expenses WHERE date = ? ORDER BY id ASC",
            (date,),
        )
        cols = [d[0] for d in cur.description]
        items = [_row_to_dict(r, cols) for r in cur.fetchall()]
        total = round(sum(e["amount"] for e in items), 2)
        return {"date": date, "total": total, "count": len(items), "expenses": items}


@mcp.tool()
def monthly_summary(year: int, month: int) -> dict:
    '''Comprehensive monthly report: total, category breakdown with %, daily average, top categories.'''
    _ = _validate_date(f"{year:04d}-{month:02d}-01")
    _, days_in_month = calendar.monthrange(year, month)
    start = f"{year:04d}-{month:02d}-01"
    end = f"{year:04d}-{month:02d}-{days_in_month:02d}"

    with sqlite3.connect(DB_PATH) as c:
        total = c.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE date BETWEEN ? AND ?",
            (start, end),
        ).fetchone()[0]
        total = round(total, 2)

        cur = c.execute(
            "SELECT category, SUM(amount) AS total FROM expenses WHERE date BETWEEN ? AND ? GROUP BY category ORDER BY total DESC",
            (start, end),
        )
        cols = [d[0] for d in cur.description]
        breakdown = [_row_to_dict(r, cols) for r in cur.fetchall()]

        count = c.execute(
            "SELECT COUNT(*) FROM expenses WHERE date BETWEEN ? AND ?",
            (start, end),
        ).fetchone()[0]

        daily_avg = round(total / days_in_month, 2) if days_in_month > 0 else 0.0

        for b in breakdown:
            b["percentage"] = round((b["total"] / total) * 100, 1) if total > 0 else 0.0

        daily_cur = c.execute(
            "SELECT date, SUM(amount) AS total FROM expenses WHERE date BETWEEN ? AND ? GROUP BY date ORDER BY date ASC",
            (start, end),
        )
        daily_cols = [d[0] for d in daily_cur.description]
        daily = [_row_to_dict(r, daily_cols) for r in daily_cur.fetchall()]

        return {
            "year": year,
            "month": month,
            "total": total,
            "transaction_count": count,
            "daily_average": daily_avg,
            "top_categories": breakdown[:3],
            "category_breakdown": breakdown,
            "daily_spending": daily,
        }


@mcp.tool()
def yearly_comparison(year: int) -> dict:
    '''Month-by-month spending comparison for a given year.'''
    start = f"{year:04d}-01-01"
    end = f"{year:04d}-12-31"
    month_names = [
        "Jan", "Feb", "Mar", "Apr", "May", "Jun",
        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    ]

    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(
            "SELECT strftime('%m', date) AS month, SUM(amount) AS total, COUNT(*) AS count FROM expenses WHERE date BETWEEN ? AND ? GROUP BY month ORDER BY month ASC",
            (start, end),
        )
        cols = [d[0] for d in cur.description]
        rows = [_row_to_dict(r, cols) for r in cur.fetchall()]

        month_map = {r["month"]: r for r in rows}
        monthly = []
        for i in range(1, 13):
            key = f"{i:02d}"
            if key in month_map:
                m = dict(month_map[key])
                m["month_name"] = month_names[i - 1]
                monthly.append(m)
            else:
                monthly.append({
                    "month": key,
                    "month_name": month_names[i - 1],
                    "total": 0.0,
                    "count": 0,
                })

        grand_total = c.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE date BETWEEN ? AND ?",
            (start, end),
        ).fetchone()[0]

        total_count = c.execute(
            "SELECT COUNT(*) FROM expenses WHERE date BETWEEN ? AND ?",
            (start, end),
        ).fetchone()[0]

        return {
            "year": year,
            "grand_total": round(grand_total, 2),
            "total_transactions": total_count,
            "monthly_breakdown": monthly,
        }


@mcp.tool()
def category_trends(category: str, months: int = 6) -> dict:
    '''Monthly spending trend for a category over the last N months.'''
    if months < 1:
        raise ValueError("months must be at least 1.")
    _validate_category(category)

    now = datetime.now()
    target_month = now.month - months + 1
    target_year = now.year
    while target_month <= 0:
        target_month += 12
        target_year -= 1

    start = f"{target_year:04d}-{target_month:02d}-01"
    end = now.strftime("%Y-%m-%d")

    with sqlite3.connect(DB_PATH) as c:
        cur = c.execute(
            "SELECT strftime('%Y-%m', date) AS month, SUM(amount) AS total, COUNT(*) AS count FROM expenses WHERE category = ? AND date BETWEEN ? AND ? GROUP BY month ORDER BY month ASC",
            (category, start, end),
        )
        cols = [d[0] for d in cur.description]
        trend = [_row_to_dict(r, cols) for r in cur.fetchall()]

        overall = c.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE category = ? AND date BETWEEN ? AND ?",
            (category, start, end),
        ).fetchone()[0]

        return {
            "category": category,
            "period_months": months,
            "overall_total": round(overall, 2),
            "monthly_average": round(overall / months, 2) if months > 0 else 0.0,
            "trend": trend,
        }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    mcp.run()
