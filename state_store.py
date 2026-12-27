from contextlib import contextmanager
import json
import os
import sqlite3
import time

DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shop_sentinel_state.db")

SEARCH_TOKEN_TTL_SECONDS = 600  # 10 minutes
PENDING_ORDER_TTL_SECONDS = 1800  # 30 minutes


def get_db_path():
    return os.environ.get("SHOP_SENTINEL_DB_PATH", DEFAULT_DB_PATH)


@contextmanager
def _connect():
    conn = sqlite3.connect(get_db_path(), timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        yield conn
    finally:
        conn.close()


def init_db():
    """Initialize SQLite tables for shared state across workers."""
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS spending_mandates (
                mandate_id TEXT PRIMARY KEY,
                max_amount REAL NOT NULL,
                allowed_category TEXT NOT NULL,
                expires_at REAL NOT NULL,
                approved_at REAL NOT NULL,
                revoked_at REAL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS search_tokens (
                token TEXT PRIMARY KEY,
                product_json TEXT NOT NULL,
                max_price REAL,
                security_flag INTEGER NOT NULL,
                mandate_id TEXT,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                used_at REAL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS pending_orders (
                order_id TEXT PRIMARY KEY,
                amount REAL NOT NULL,
                amount_paise INTEGER NOT NULL,
                product_name TEXT NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                verified_at REAL
            )
            """
        )


def purge_expired(now=None):
    """Delete expired search tokens and old orders."""
    current = now if now is not None else time.time()
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM search_tokens WHERE expires_at <= ?", (current,))
        conn.execute("DELETE FROM pending_orders WHERE expires_at <= ?", (current,))
        conn.execute("COMMIT")


def create_mandate(mandate_id, max_amount, allowed_category, duration_minutes, now=None):
    current = now if now is not None else time.time()
    expires_at = current + (float(duration_minutes) * 60.0)
    normalized_category = str(allowed_category or "any").strip().lower() or "any"
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO spending_mandates (
                mandate_id, max_amount, allowed_category, expires_at, approved_at, revoked_at
            ) VALUES (?, ?, ?, ?, ?, NULL)
            """,
            (mandate_id, float(max_amount), normalized_category, expires_at, current),
        )
        conn.execute("COMMIT")
    return {
        "mandate_id": mandate_id,
        "max_amount": float(max_amount),
        "allowed_category": normalized_category,
        "approved_at": current,
        "expires_at": expires_at,
        "revoked_at": None,
    }


def get_mandate(mandate_id):
    if not isinstance(mandate_id, str) or not mandate_id:
        return None
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM spending_mandates WHERE mandate_id = ?",
            (mandate_id,),
        ).fetchone()
    return dict(row) if row else None


def revoke_mandate(mandate_id, now=None):
    if not isinstance(mandate_id, str) or not mandate_id:
        return False
    current = now if now is not None else time.time()
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            """
            UPDATE spending_mandates
            SET revoked_at = ?
            WHERE mandate_id = ? AND revoked_at IS NULL
            """,
            (current, mandate_id),
        )
        conn.execute("COMMIT")
        return cur.rowcount > 0


def save_search_token(
    token,
    product,
    max_price,
    security_flag,
    mandate_id=None,
    ttl_seconds=SEARCH_TOKEN_TTL_SECONDS,
    now=None,
):
    current = now if now is not None else time.time()
    expires_at = current + float(ttl_seconds)
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO search_tokens (
                token, product_json, max_price, security_flag, mandate_id, created_at, expires_at, used_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                token,
                json.dumps(product),
                float(max_price) if max_price is not None else None,
                1 if security_flag else 0,
                mandate_id,
                current,
                expires_at,
            ),
        )
        conn.execute("COMMIT")
    return expires_at


def get_search_token(token):
    if not isinstance(token, str) or not token:
        return None
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM search_tokens WHERE token = ?",
            (token,),
        ).fetchone()
    if not row:
        return None
    record = dict(row)
    record["product"] = json.loads(record.pop("product_json"))
    record["security_flag"] = bool(record["security_flag"])
    return record


def consume_search_token(token, now=None):
    """
    Atomically inspect and consume a single-use search token.

    Returns (status, record):
      - ("missing", None): token does not exist
      - ("expired", record): token exists but expired
      - ("used", record): token was already used to create an order
      - ("ok", record): valid token; marked used_at atomically
    """
    if not isinstance(token, str) or not token:
        return "missing", None

    current = now if now is not None else time.time()
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM search_tokens WHERE token = ?",
            (token,),
        ).fetchone()
        if not row:
            conn.execute("ROLLBACK")
            return "missing", None

        record = dict(row)
        record["product"] = json.loads(record.pop("product_json"))
        record["security_flag"] = bool(record["security_flag"])

        if record["expires_at"] <= current:
            conn.execute("ROLLBACK")
            return "expired", record

        if record["used_at"] is not None:
            conn.execute("ROLLBACK")
            return "used", record

        cur = conn.execute(
            """
            UPDATE search_tokens
            SET used_at = ?
            WHERE token = ? AND used_at IS NULL AND expires_at > ?
            """,
            (current, token, current),
        )
        if cur.rowcount != 1:
            conn.execute("ROLLBACK")
            return "used", record
        conn.execute("COMMIT")

    record["used_at"] = current
    return "ok", record


def save_pending_order(
    order_id,
    amount,
    amount_paise,
    product_name,
    ttl_seconds=PENDING_ORDER_TTL_SECONDS,
    now=None,
):
    current = now if now is not None else time.time()
    expires_at = current + float(ttl_seconds)
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO pending_orders (
                order_id, amount, amount_paise, product_name, created_at, expires_at, verified_at
            ) VALUES (?, ?, ?, ?, ?, ?, NULL)
            """,
            (order_id, float(amount), int(amount_paise), str(product_name), current, expires_at),
        )
        conn.execute("COMMIT")


def claim_pending_order(order_id, now=None):
    """
    Atomically claim a pending order for one-time payment verification.

    Returns (status, record):
      - ("missing", None)
      - ("expired", record)
      - ("already_verified", record)
      - ("ok", record)
    """
    if not isinstance(order_id, str) or not order_id:
        return "missing", None

    current = now if now is not None else time.time()
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM pending_orders WHERE order_id = ?",
            (order_id,),
        ).fetchone()
        if not row:
            conn.execute("ROLLBACK")
            return "missing", None

        record = dict(row)
        if record["expires_at"] <= current:
            conn.execute("ROLLBACK")
            return "expired", record

        if record["verified_at"] is not None:
            conn.execute("ROLLBACK")
            return "already_verified", record

        cur = conn.execute(
            """
            UPDATE pending_orders
            SET verified_at = ?
            WHERE order_id = ? AND verified_at IS NULL AND expires_at > ?
            """,
            (current, order_id, current),
        )
        if cur.rowcount != 1:
            conn.execute("ROLLBACK")
            return "already_verified", record
        conn.execute("COMMIT")

    record["verified_at"] = current
    return "ok", record


def release_pending_order_claim(order_id):
    """Release verified_at claim if signature verification fails so invalid attempts don't lock or succeed."""
    if not isinstance(order_id, str) or not order_id:
        return
    with _connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE pending_orders SET verified_at = NULL WHERE order_id = ?",
            (order_id,),
        )
        conn.execute("COMMIT")
