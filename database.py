"""Small SQLite data layer for the WhatsApp football queue bot.

Every bot command should open one ``transaction()`` and pass that connection to
these functions. This keeps multi-step actions such as cancel-and-promote
atomic without adding connection-management wrappers to every CRUD function.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import sqlite3
from typing import Iterator


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "wtp_bot.db"


def get_connection() -> sqlite3.Connection:
    """Open a configured SQLite connection."""
    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=30,
        check_same_thread=False,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """Open one atomic transaction for a complete bot command."""
    connection = get_connection()
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    """Create the finalized database schema."""
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = get_connection()
    try:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS match (
                match_id    INTEGER PRIMARY KEY AUTOINCREMENT,
                capacity    INTEGER NOT NULL,
                status      TEXT NOT NULL DEFAULT 'OPEN',
                match_time  DATETIME NOT NULL,
                created_at  DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS player (
                phone_number  TEXT PRIMARY KEY,
                display_name  TEXT
            );

            CREATE TABLE IF NOT EXISTS registration (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                phone_number    TEXT NOT NULL REFERENCES player(phone_number),
                status          TEXT NOT NULL DEFAULT 'WAITING',
                sequence_number INTEGER NOT NULL,
                joined_at       DATETIME DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        connection.execute("PRAGMA journal_mode = WAL")
        connection.commit()
    finally:
        connection.close()


# Match operations


def get_match(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """Return the single active match, if one exists."""
    return conn.execute(
        'SELECT * FROM "match" ORDER BY match_id LIMIT 1'
    ).fetchone()


def create_match(
    conn: sqlite3.Connection,
    capacity: int,
    match_time: datetime,
) -> sqlite3.Row:
    """Create the only allowed match row."""
    if get_match(conn) is not None:
        raise RuntimeError("A match already exists.")

    cursor = conn.execute(
        """
        INSERT INTO "match" (capacity, status, match_time)
        VALUES (?, 'OPEN', ?)
        """,
        (capacity, match_time.replace(microsecond=0).isoformat(sep=" ")),
    )

    return conn.execute(
        'SELECT * FROM "match" WHERE match_id = ?',
        (cursor.lastrowid,),
    ).fetchone()


def update_match_status(
    conn: sqlite3.Connection,
    status: str,
) -> None:
    """Set the active match status."""
    conn.execute(
        'UPDATE "match" SET status = ?',
        (status,),
    )


def update_match_capacity(
    conn: sqlite3.Connection,
    capacity: int,
) -> None:
    """Set the active match capacity."""
    conn.execute(
        'UPDATE "match" SET capacity = ?',
        (capacity,),
    )


def delete_match_data(conn: sqlite3.Connection) -> None:
    """Hard-delete the current match and all registrations."""
    conn.execute("DELETE FROM registration")
    conn.execute('DELETE FROM "match"')
    conn.execute(
        "DELETE FROM sqlite_sequence "
        "WHERE name IN ('registration', 'match')"
    )


# Player and registration operations


def upsert_player(
    conn: sqlite3.Connection,
    phone_number: str,
    display_name: str | None,
) -> None:
    """Create a player profile or refresh its display name."""
    name = display_name.strip() if display_name else None

    conn.execute(
        """
        INSERT INTO player (phone_number, display_name)
        VALUES (?, ?)
        ON CONFLICT(phone_number) DO UPDATE SET
            display_name = COALESCE(
                excluded.display_name,
                player.display_name
            )
        """,
        (phone_number, name or None),
    )


def get_registration(
    conn: sqlite3.Connection,
    phone_number: str,
) -> sqlite3.Row | None:
    """Return one registration with its player's display name."""
    return conn.execute(
        """
        SELECT
            r.id,
            r.phone_number,
            p.display_name,
            r.status,
            r.sequence_number,
            r.joined_at
        FROM registration AS r
        JOIN player AS p
            ON p.phone_number = r.phone_number
        WHERE r.phone_number = ?
        """,
        (phone_number,),
    ).fetchone()


def create_registration(
    conn: sqlite3.Connection,
    phone_number: str,
    status: str,
) -> sqlite3.Row:
    """Register a player with the next match-scoped sequence number."""
    if get_registration(conn, phone_number) is not None:
        raise RuntimeError("Player is already registered.")

    sequence_row = conn.execute(
        """
        SELECT seq
        FROM sqlite_sequence
        WHERE name = 'registration'
        """
    ).fetchone()

    sequence_number = (
        sequence_row["seq"] if sequence_row else 0
    ) + 1

    conn.execute(
        """
        INSERT INTO registration (
            phone_number,
            status,
            sequence_number
        )
        VALUES (?, ?, ?)
        """,
        (
            phone_number,
            status,
            sequence_number,
        ),
    )

    return get_registration(conn, phone_number)


def delete_registration(
    conn: sqlite3.Connection,
    phone_number: str,
) -> sqlite3.Row | None:
    """Delete and return a player's registration."""
    registration = get_registration(conn, phone_number)

    if registration is not None:
        conn.execute(
            """
            DELETE FROM registration
            WHERE phone_number = ?
            """,
            (phone_number,),
        )

    return registration


def count_registrations(
    conn: sqlite3.Connection,
    status: str | None = None,
) -> int:
    """Count all registrations or registrations with one status."""
    if status is None:
        row = conn.execute(
            """
            SELECT COUNT(*) AS count
            FROM registration
            """
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT COUNT(*) AS count
            FROM registration
            WHERE status = ?
            """,
            (status,),
        ).fetchone()

    return row["count"]


def list_registrations(
    conn: sqlite3.Connection,
    status: str | None = None,
) -> list[sqlite3.Row]:
    """List registrations in sequence-number order."""
    if status is None:
        rows = conn.execute(
            """
            SELECT
                r.id,
                r.phone_number,
                p.display_name,
                r.status,
                r.sequence_number,
                r.joined_at
            FROM registration AS r
            JOIN player AS p
                ON p.phone_number = r.phone_number
            ORDER BY r.sequence_number ASC
            """
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT
                r.id,
                r.phone_number,
                p.display_name,
                r.status,
                r.sequence_number,
                r.joined_at
            FROM registration AS r
            JOIN player AS p
                ON p.phone_number = r.phone_number
            WHERE r.status = ?
            ORDER BY r.sequence_number ASC
            """,
            (status,),
        ).fetchall()

    return list(rows)


def get_waiting_position(
    conn: sqlite3.Connection,
    phone_number: str,
) -> int | None:
    """Return a waiting player's one-based queue position."""
    registration = get_registration(
        conn,
        phone_number,
    )

    if (
        registration is None
        or registration["status"] != "WAITING"
    ):
        return None

    row = conn.execute(
        """
        SELECT COUNT(*) AS position
        FROM registration
        WHERE status = 'WAITING'
          AND sequence_number <= ?
        """,
        (registration["sequence_number"],),
    ).fetchone()

    return row["position"]


def promote_waiting_players(
    conn: sqlite3.Connection,
    limit: int,
) -> list[sqlite3.Row]:
    """Promote up to ``limit`` waiting players in FCFS order."""
    selected = conn.execute(
        """
        SELECT phone_number
        FROM registration
        WHERE status = 'WAITING'
        ORDER BY sequence_number ASC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()

    promoted = []

    for row in selected:
        conn.execute(
            """
            UPDATE registration
            SET status = 'CONFIRMED'
            WHERE phone_number = ?
            """,
            (row["phone_number"],),
        )

        promoted.append(
            get_registration(
                conn,
                row["phone_number"],
            )
        )

    return promoted


def bump_last_confirmed_players(
    conn: sqlite3.Connection,
    count: int,
) -> list[sqlite3.Row]:
    """Move the last confirmed players to the front of the waiting queue."""
    selected = conn.execute(
        """
        SELECT
            id,
            phone_number
        FROM registration
        WHERE status = 'CONFIRMED'
        ORDER BY sequence_number DESC
        LIMIT ?
        """,
        (count,),
    ).fetchall()

    if not selected:
        return []

    # Reverse the DESC selection so the earlier-confirmed
    # player stays first within the bumped group.
    bumped = list(reversed(selected))

    bumped_ids = [
        row["id"]
        for row in bumped
    ]

    existing_waiting_ids = [
        row["id"]
        for row in conn.execute(
            """
            SELECT id
            FROM registration
            WHERE status = 'WAITING'
            ORDER BY sequence_number ASC
            """
        ).fetchall()
    ]

    for registration_id in bumped_ids:
        conn.execute(
            """
            UPDATE registration
            SET status = 'WAITING'
            WHERE id = ?
            """,
            (registration_id,),
        )

    row = conn.execute(
        """
        SELECT
            COALESCE(
                MAX(sequence_number),
                0
            ) AS max_sequence
        FROM registration
        WHERE status = 'CONFIRMED'
        """
    ).fetchone()

    next_sequence = row["max_sequence"] + 1

    for registration_id in (
        bumped_ids + existing_waiting_ids
    ):
        conn.execute(
            """
            UPDATE registration
            SET sequence_number = ?
            WHERE id = ?
            """,
            (
                next_sequence,
                registration_id,
            ),
        )

        next_sequence += 1

    return [
        get_registration(
            conn,
            row["phone_number"],
        )
        for row in bumped
    ]