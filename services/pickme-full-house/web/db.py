import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from config import (
    CASINO_DB,
    DB_TIMEOUT_SECONDS,
    EVENT_OUTCOMES,
    START_BALANCE,
    STORAGE_DIR,
    USERS_DB,
)

USERS_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS users (
        username TEXT PRIMARY KEY,
        password_hash TEXT NOT NULL,
        balance INTEGER NOT NULL,
        last_accrual INTEGER NOT NULL,
        chairs_survived INTEGER NOT NULL DEFAULT 0,
        chairs_pricked INTEGER NOT NULL DEFAULT 0
    )
    """,
)

CASINO_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS events (
        id TEXT PRIMARY KEY,
        author TEXT NOT NULL,
        question TEXT NOT NULL,
        deadline INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'active',
        meta_c TEXT NOT NULL,
        resolved_outcome TEXT,
        resolved_at INTEGER,
        pool_yes INTEGER NOT NULL DEFAULT 0,
        pool_no INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS bets (
        event_id TEXT NOT NULL,
        user TEXT NOT NULL,
        option TEXT NOT NULL,
        amount INTEGER NOT NULL,
        ts INTEGER NOT NULL,
        FOREIGN KEY (event_id) REFERENCES events (id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS spins (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user TEXT NOT NULL,
        event_id TEXT NOT NULL,
        reels TEXT NOT NULL,
        jackpot INTEGER NOT NULL DEFAULT 0,
        ts INTEGER NOT NULL,
        FOREIGN KEY (event_id) REFERENCES events (id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chair_picks (
        round_id INTEGER NOT NULL,
        user TEXT NOT NULL,
        chair INTEGER NOT NULL,
        PRIMARY KEY (round_id, user)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chair_rounds (
        round_id INTEGER PRIMARY KEY,
        spike_chair INTEGER NOT NULL,
        resolved_at INTEGER NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_bets_event ON bets (event_id)",
    "CREATE INDEX IF NOT EXISTS idx_spins_user ON spins (user, id)",
    "CREATE INDEX IF NOT EXISTS idx_events_status ON events (status)",
)


def _connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(
        str(path),
        timeout=DB_TIMEOUT_SECONDS,
        isolation_level=None,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def _connection(path: Path) -> Iterator[sqlite3.Connection]:
    connection = _connect(path)
    try:
        yield connection
    finally:
        connection.close()


@contextmanager
def _transaction(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield connection
    except Exception:
        connection.rollback()
        raise
    else:
        connection.commit()


def _apply_schema(path: Path, statements: tuple[str, ...]) -> None:
    with _connection(path) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        for statement in statements:
            connection.execute(statement)


def init_db() -> None:
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    _apply_schema(USERS_DB, USERS_SCHEMA)
    _apply_schema(CASINO_DB, CASINO_SCHEMA)


def create_user(username: str, password_hash: str, now: int) -> None:
    with _connection(USERS_DB) as connection:
        connection.execute(
            """
            INSERT INTO users (username, password_hash, balance, last_accrual, chairs_survived)
            VALUES (?, ?, ?, ?, 0)
            """,
            (username, password_hash, START_BALANCE, now),
        )


def get_user(username: str) -> sqlite3.Row | None:
    with _connection(USERS_DB) as connection:
        return connection.execute(
            "SELECT username, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()


def get_balance_state(username: str) -> tuple[int, int] | None:
    with _connection(USERS_DB) as connection:
        row = connection.execute(
            "SELECT balance, last_accrual FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    if row is None:
        return None
    return int(row["balance"]), int(row["last_accrual"])


def apply_accrual(
    username: str,
    new_balance: int,
    new_last_accrual: int,
    expected_last_accrual: int,
) -> bool:
    with _connection(USERS_DB) as connection:
        cursor = connection.execute(
            """
            UPDATE users
            SET balance = ?, last_accrual = ?
            WHERE username = ? AND last_accrual = ?
            """,
            (new_balance, new_last_accrual, username, expected_last_accrual),
        )
        return cursor.rowcount > 0


def get_balance(username: str) -> int:
    with _connection(USERS_DB) as connection:
        row = connection.execute(
            "SELECT balance FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    return int(row["balance"]) if row is not None else 0


def debit_balance(username: str, amount: int) -> bool:
    with _connection(USERS_DB) as connection:
        cursor = connection.execute(
            """
            UPDATE users
            SET balance = balance - ?
            WHERE username = ? AND balance >= ?
            """,
            (amount, username, amount),
        )
        return cursor.rowcount > 0


def credit_balance(username: str, amount: int) -> None:
    with _connection(USERS_DB) as connection:
        connection.execute(
            "UPDATE users SET balance = balance + ? WHERE username = ?",
            (amount, username),
        )


def debit_balance_up_to(username: str, amount: int) -> None:
    with _connection(USERS_DB) as connection:
        connection.execute(
            """
            UPDATE users
            SET balance = CASE WHEN balance >= ? THEN balance - ? ELSE 0 END
            WHERE username = ?
            """,
            (amount, amount, username),
        )


def get_chair_stats(username: str) -> tuple[int, int]:
    with _connection(USERS_DB) as connection:
        row = connection.execute(
            "SELECT chairs_survived, chairs_pricked FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    if row is None:
        return 0, 0
    return int(row["chairs_survived"]), int(row["chairs_pricked"])


def increment_chairs_survived(usernames: list[str]) -> None:
    if not usernames:
        return
    with _connection(USERS_DB) as connection:
        with _transaction(connection):
            connection.executemany(
                "UPDATE users SET chairs_survived = chairs_survived + 1 WHERE username = ?",
                [(username,) for username in usernames],
            )


def increment_chairs_pricked(usernames: list[str]) -> None:
    if not usernames:
        return
    with _connection(USERS_DB) as connection:
        with _transaction(connection):
            connection.executemany(
                "UPDATE users SET chairs_pricked = chairs_pricked + 1 WHERE username = ?",
                [(username,) for username in usernames],
            )


def create_event(
    event_id: str,
    author: str,
    question: str,
    deadline: int,
    created_at: int,
    meta_c: str,
) -> None:
    with _connection(CASINO_DB) as connection:
        connection.execute(
            """
            INSERT INTO events (
                id, author, question, deadline, created_at, status, meta_c
            )
            VALUES (?, ?, ?, ?, ?, 'active', ?)
            """,
            (event_id, author, question, deadline, created_at, meta_c),
        )


def get_event(event_id: str) -> sqlite3.Row | None:
    with _connection(CASINO_DB) as connection:
        return connection.execute(
            "SELECT * FROM events WHERE id = ?",
            (event_id,),
        ).fetchone()


def list_visible_events(result_window_seconds: int, now: int) -> list[sqlite3.Row]:
    with _connection(CASINO_DB) as connection:
        return connection.execute(
            """
            SELECT *
            FROM events
            WHERE (status = 'active' AND deadline > ?)
               OR (
                   status = 'resolved'
                   AND resolved_at IS NOT NULL
                   AND resolved_at + ? > ?
               )
            ORDER BY created_at DESC
            """,
            (now, result_window_seconds, now),
        ).fetchall()


def list_active_events(now: int) -> list[sqlite3.Row]:
    with _connection(CASINO_DB) as connection:
        return connection.execute(
            """
            SELECT id, question
            FROM events
            WHERE status = 'active' AND deadline > ?
            ORDER BY created_at DESC
            """,
            (now,),
        ).fetchall()


def list_due_active_events(now: int) -> list[sqlite3.Row]:
    with _connection(CASINO_DB) as connection:
        return connection.execute(
            """
            SELECT *
            FROM events
            WHERE status = 'active' AND deadline <= ?
            ORDER BY deadline
            """,
            (now,),
        ).fetchall()


def place_bet(
    event_id: str,
    user: str,
    option: str,
    amount: int,
    now: int,
) -> bool:
    if option not in EVENT_OUTCOMES:
        return False
    with _connection(CASINO_DB) as connection:
        with _transaction(connection):
            event = connection.execute(
                "SELECT status, deadline FROM events WHERE id = ?",
                (event_id,),
            ).fetchone()
            if event is None or event["status"] != "active" or event["deadline"] <= now:
                return False
            if option == "YES":
                connection.execute(
                    "UPDATE events SET pool_yes = pool_yes + ? WHERE id = ?",
                    (amount, event_id),
                )
            else:
                connection.execute(
                    "UPDATE events SET pool_no = pool_no + ? WHERE id = ?",
                    (amount, event_id),
                )
            connection.execute(
                """
                INSERT INTO bets (event_id, user, option, amount, ts)
                VALUES (?, ?, ?, ?, ?)
                """,
                (event_id, user, option, amount, now),
            )
            return True


def _calculate_payouts(
    bets: list[sqlite3.Row],
    outcome: str,
    winning_pool: int,
    losing_pool: int,
) -> list[tuple[str, int]]:
    stakes: dict[str, int] = {}
    for bet in bets:
        if winning_pool == 0 or bet["option"] == outcome:
            user = str(bet["user"])
            stakes[user] = stakes.get(user, 0) + int(bet["amount"])

    if winning_pool == 0:
        return list(stakes.items())
    return [
        (user, stake + stake * losing_pool // winning_pool)
        for user, stake in stakes.items()
    ]


def resolve_event(
    event_id: str,
    outcome: str,
    resolved_at: int,
) -> list[tuple[str, int]] | None:
    with _connection(CASINO_DB) as connection:
        with _transaction(connection):
            event = connection.execute(
                "SELECT status, deadline, pool_yes, pool_no FROM events WHERE id = ?",
                (event_id,),
            ).fetchone()
            if (
                event is None
                or event["status"] != "active"
                or event["deadline"] > resolved_at
            ):
                return None

            bets = connection.execute(
                "SELECT user, option, amount FROM bets WHERE event_id = ?",
                (event_id,),
            ).fetchall()
            winning_pool = event["pool_yes"] if outcome == "YES" else event["pool_no"]
            losing_pool = event["pool_no"] if outcome == "YES" else event["pool_yes"]
            payouts = _calculate_payouts(bets, outcome, winning_pool, losing_pool)
            connection.execute(
                """
                UPDATE events
                SET status = 'resolved', resolved_outcome = ?, resolved_at = ?
                WHERE id = ?
                """,
                (outcome, resolved_at, event_id),
            )
            return payouts


def add_spin(
    user: str,
    event_id: str,
    reels: list[str],
    jackpot: bool,
    ts: int,
) -> None:
    with _connection(CASINO_DB) as connection:
        connection.execute(
            """
            INSERT INTO spins (user, event_id, reels, jackpot, ts)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user, event_id, json.dumps(reels, ensure_ascii=False), int(jackpot), ts),
        )


def list_user_spins(user: str, limit: int) -> list[dict[str, object]]:
    with _connection(CASINO_DB) as connection:
        rows = connection.execute(
            """
            SELECT s.event_id, s.reels, s.jackpot, e.question
            FROM spins AS s
            LEFT JOIN events AS e ON e.id = s.event_id
            WHERE s.user = ?
            ORDER BY s.id DESC
            LIMIT ?
            """,
            (user, limit),
        ).fetchall()
    return [
        {
            "event_id": row["event_id"],
            "question": row["question"] or "",
            "reels": json.loads(row["reels"]),
            "jackpot": bool(row["jackpot"]),
        }
        for row in rows
    ]


def list_unresolved_chair_rounds(before_round: int) -> list[int]:
    with _connection(CASINO_DB) as connection:
        rows = connection.execute(
            """
            SELECT DISTINCT p.round_id
            FROM chair_picks AS p
            WHERE p.round_id < ?
              AND NOT EXISTS (
                  SELECT 1 FROM chair_rounds AS r WHERE r.round_id = p.round_id
              )
            ORDER BY p.round_id
            """,
            (before_round,),
        ).fetchall()
    return [int(row["round_id"]) for row in rows]


def finalize_chair_round(
    round_id: int,
    spike_chair: int,
    now: int,
) -> tuple[list[str], list[str]] | None:
    with _connection(CASINO_DB) as connection:
        with _transaction(connection):
            existing = connection.execute(
                "SELECT 1 FROM chair_rounds WHERE round_id = ?",
                (round_id,),
            ).fetchone()
            if existing is not None:
                return None
            connection.execute(
                """
                INSERT INTO chair_rounds (round_id, spike_chair, resolved_at)
                VALUES (?, ?, ?)
                """,
                (round_id, spike_chair, now),
            )
            picks = connection.execute(
                "SELECT user, chair FROM chair_picks WHERE round_id = ?",
                (round_id,),
            ).fetchall()
            return (
                [row["user"] for row in picks if row["chair"] != spike_chair],
                [row["user"] for row in picks if row["chair"] == spike_chair],
            )


def save_chair_pick(round_id: int, user: str, chair: int) -> None:
    with _connection(CASINO_DB) as connection:
        connection.execute(
            """
            INSERT INTO chair_picks (round_id, user, chair)
            VALUES (?, ?, ?)
            ON CONFLICT (round_id, user) DO UPDATE SET chair = excluded.chair
            """,
            (round_id, user, chair),
        )


def get_chair_pick(round_id: int, user: str) -> int | None:
    with _connection(CASINO_DB) as connection:
        row = connection.execute(
            "SELECT chair FROM chair_picks WHERE round_id = ? AND user = ?",
            (round_id, user),
        ).fetchone()
    return int(row["chair"]) if row is not None else None


def get_chair_counts(round_id: int) -> dict[int, int]:
    with _connection(CASINO_DB) as connection:
        rows = connection.execute(
            """
            SELECT chair, COUNT(*) AS amount
            FROM chair_picks
            WHERE round_id = ?
            GROUP BY chair
            """,
            (round_id,),
        ).fetchall()
    return {int(row["chair"]): int(row["amount"]) for row in rows}


def list_chair_history(limit: int) -> list[dict[str, object]]:
    with _connection(CASINO_DB) as connection:
        rounds = connection.execute(
            """
            SELECT round_id, spike_chair
            FROM chair_rounds
            ORDER BY round_id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        history: list[dict[str, object]] = []
        for round_row in rounds:
            round_id = int(round_row["round_id"])
            counts = connection.execute(
                """
                SELECT chair, COUNT(*) AS amount
                FROM chair_picks
                WHERE round_id = ?
                GROUP BY chair
                """,
                (round_id,),
            ).fetchall()
            history.append(
                {
                    "round_id": round_id,
                    "spike_chair": int(round_row["spike_chair"]),
                    "counts": {
                        int(count_row["chair"]): int(count_row["amount"])
                        for count_row in counts
                    },
                }
            )
    return history
