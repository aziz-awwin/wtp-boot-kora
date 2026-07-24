"""Command parsing and football queue business logic.

This module is intentionally independent from WhatsApp. ``process_command``
returns the group messages that should be sent, which lets us test all queue
logic before wiring it to Meta's API in Step 6.
"""

from __future__ import annotations

from datetime import datetime
import sqlite3

import database


ADMIN_ONLY_COMMANDS = {"!create", "!close", "!capacity", "!remove"}
KNOWN_COMMANDS = ADMIN_ONLY_COMMANDS | {"!join", "!cancel", "!status"}


def process_command(
    phone_number: str,
    display_name: str | None,
    text: str,
    admin_number: str,
    *,
    now: datetime | None = None,
) -> list[str]:
    """Process one command and return zero or more group reply messages.

    Returning a list supports commands such as ``!close`` that can produce a
    waiting-list notice followed by the final lineup.
    """
    command_text = text.strip()
    if not command_text.startswith("!"):
        return []

    parts = command_text.split()
    command = parts[0].lower()
    args = parts[1:]

    if command not in KNOWN_COMMANDS:
        return ["Unknown command."]

    sender = _normalize_phone(phone_number)
    admin = _normalize_phone(admin_number)
    is_admin = sender == admin

    if command in ADMIN_ONLY_COMMANDS and not is_admin:
        return ["Admin command only."]

    if command == "!create":
        return _create_match(args, now or datetime.now())
    if command == "!join":
        return _join_match(sender, display_name, args)
    if command == "!cancel":
        if args:
            return ["Usage: !cancel"]
        if is_admin:
            return _cancel_match()
        return _cancel_player(sender)
    if command == "!close":
        return _close_match(args)
    if command == "!capacity":
        return _change_capacity(args)
    if command == "!remove":
        return _remove_player(args)
    if command == "!status":
        return _show_status(args)

    return []


def _create_match(args: list[str], now: datetime) -> list[str]:
    if len(args) != 2:
        return ["Usage: !create <N> <HH:MM>"]

    try:
        capacity = int(args[0])
        match_clock = datetime.strptime(args[1], "%H:%M").time()
    except ValueError:
        return ["Usage: !create <N> <HH:MM>"]

    if capacity <= 0:
        return ["Capacity must be greater than 0."]

    match_time = datetime.combine(now.date(), match_clock)

    with database.transaction() as conn:
        if database.get_match(conn) is not None:
            return ["A match is already open. Use !close or !cancel first."]
        database.create_match(conn, capacity, match_time)

    return [
        "✅ Match created! "
        f"🕐 Today at {match_time:%H:%M} | 0/{capacity} spots taken. "
        "Send !join to register."
    ]


def _join_match(
    phone_number: str,
    display_name: str | None,
    args: list[str],
) -> list[str]:
    if args:
        return ["Usage: !join"]

    with database.transaction() as conn:
        match = database.get_match(conn)
        if match is None:
            return ["No active match. Wait for admin to create one."]
        if match["status"] != "OPEN":
            return ["Match is closed."]

        database.upsert_player(conn, phone_number, display_name)
        existing = database.get_registration(conn, phone_number)

        if existing is not None:
            if existing["status"] == "CONFIRMED":
                return ["You're already confirmed ✅"]
            position = database.get_waiting_position(conn, phone_number)
            return [f"You're already in the queue at position {position}"]

        confirmed_count = database.count_registrations(conn, "CONFIRMED")
        name = _player_name(display_name, phone_number)

        if confirmed_count < match["capacity"]:
            database.create_registration(conn, phone_number, "CONFIRMED")
            spot = confirmed_count + 1
            return [
                f"✅ {name} confirmed! "
                f"Spot {spot}/{match['capacity']} taken."
            ]

        database.create_registration(conn, phone_number, "WAITING")
        position = database.get_waiting_position(conn, phone_number)
        return [
            f"Match is full. {name} added to waiting list "
            f"at position {position} 🕐"
        ]


def _cancel_player(phone_number: str) -> list[str]:
    with database.transaction() as conn:
        match = database.get_match(conn)
        if match is None:
            return ["No active match. Wait for admin to create one."]

        registration = database.get_registration(conn, phone_number)
        if registration is None:
            return ["You're not registered for this match."]

        database.delete_registration(conn, phone_number)
        name = _row_name(registration)

        if registration["status"] == "WAITING":
            return [f"{name} left the waiting list."]

        promoted = database.promote_waiting_players(conn, 1)
        if promoted:
            promoted_name = _row_name(promoted[0])
            return [
                f"{name} cancelled. "
                f"{promoted_name} you're now confirmed! ✅"
            ]

        return [f"{name} cancelled. 1 spot now available."]


def _cancel_match() -> list[str]:
    with database.transaction() as conn:
        if database.get_match(conn) is None:
            return ["No active match."]
        database.delete_match_data(conn)

    return ["❌ Match cancelled by admin."]


def _close_match(args: list[str]) -> list[str]:
    if args:
        return ["Usage: !close"]

    with database.transaction() as conn:
        match = database.get_match(conn)
        if match is None:
            return ["No active match."]
        if match["status"] == "CLOSED":
            return ["Match is already closed."]

        waiting = database.list_registrations(conn, "WAITING")
        confirmed = database.list_registrations(conn, "CONFIRMED")
        database.update_match_status(conn, "CLOSED")

    messages: list[str] = []
    if waiting:
        waiting_names = ", ".join(_row_name(row) for row in waiting)
        messages.append(
            "Match closed. Sorry to the following players who didn't make it: "
            f"{waiting_names}"
        )

    confirmed_names = ", ".join(_row_name(row) for row in confirmed)
    messages.append(
        "🔒 Match closed. Final lineup: "
        f"{confirmed_names or 'No confirmed players.'}"
    )
    return messages


def _change_capacity(args: list[str]) -> list[str]:
    if len(args) != 1:
        return ["Usage: !capacity <N>"]

    try:
        new_capacity = int(args[0])
    except ValueError:
        return ["Usage: !capacity <N>"]

    if new_capacity <= 0:
        return ["Capacity must be greater than 0."]

    with database.transaction() as conn:
        match = database.get_match(conn)
        if match is None:
            return ["No active match."]
        if match["status"] != "OPEN":
            return ["Match is closed."]

        old_capacity = match["capacity"]
        if new_capacity == old_capacity:
            return [f"Capacity is already {new_capacity}."]

        promoted: list[sqlite3.Row] = []
        bumped: list[sqlite3.Row] = []

        if new_capacity > old_capacity:
            free_spots = new_capacity - old_capacity
            promoted = database.promote_waiting_players(conn, free_spots)
        else:
            confirmed_count = database.count_registrations(conn, "CONFIRMED")
            excess = max(0, confirmed_count - new_capacity)
            bumped = database.bump_last_confirmed_players(conn, excess)

        database.update_match_capacity(conn, new_capacity)

    if promoted:
        names = ", ".join(_row_name(row) for row in promoted)
        return [f"Capacity changed to {new_capacity}. Promoted: {names} ✅"]

    if bumped:
        names = ", ".join(_row_name(row) for row in bumped)
        return [
            f"Capacity changed to {new_capacity}. "
            f"Moved to waiting list: {names}."
        ]

    return [f"Capacity changed to {new_capacity}."]


def _remove_player(args: list[str]) -> list[str]:
    if len(args) != 1:
        return ["Usage: !remove <phone_number>"]

    target_phone = _normalize_phone(args[0])
    if not target_phone:
        return ["Usage: !remove <phone_number>"]

    with database.transaction() as conn:
        match = database.get_match(conn)
        if match is None:
            return ["No active match."]
        if match["status"] != "OPEN":
            return ["Match is closed."]

        registration = database.get_registration(conn, target_phone)
        if registration is None:
            return ["That player is not registered for this match."]

        database.delete_registration(conn, target_phone)
        removed_name = _row_name(registration)

        if registration["status"] == "WAITING":
            return [f"{removed_name} removed from the waiting list by admin."]

        promoted = database.promote_waiting_players(conn, 1)

    if promoted:
        promoted_name = _row_name(promoted[0])
        return [
            f"{removed_name} removed by admin. "
            f"{promoted_name} you're now confirmed! ✅"
        ]

    return [f"{removed_name} removed by admin. 1 spot now available."]


def _show_status(args: list[str]) -> list[str]:
    if args:
        return ["Usage: !status"]

    with database.transaction() as conn:
        match = database.get_match(conn)
        if match is None:
            return ["No active match."]

        confirmed = database.list_registrations(conn, "CONFIRMED")
        waiting = database.list_registrations(conn, "WAITING")

    match_time = datetime.fromisoformat(match["match_time"])
    lines = [
        f"📋 Match Status — Today at {match_time:%H:%M}",
        f"Capacity: {match['capacity']} spots",
        "",
        f"✅ Confirmed ({len(confirmed)}/{match['capacity']}):",
    ]

    if confirmed:
        lines.extend(
            f"{index}. {_row_name(row)} ({_phone_label(row['phone_number'])})"
            for index, row in enumerate(confirmed, start=1)
        )
    else:
        lines.append("None")

    lines.extend(["", f"⏳ Waiting list ({len(waiting)}):"])

    if waiting:
        lines.extend(
            f"{index}. {_row_name(row)} ({_phone_label(row['phone_number'])})"
            for index, row in enumerate(waiting, start=1)
        )
    else:
        lines.append("None")

    return ["\n".join(lines)]


def _normalize_phone(phone_number: str) -> str:
    return phone_number.strip().replace(" ", "").lstrip("+")


def _phone_label(phone_number: str) -> str:
    return f"+{_normalize_phone(phone_number)}"


def _player_name(display_name: str | None, phone_number: str) -> str:
    if display_name and display_name.strip():
        return display_name.strip()

    return _phone_label(phone_number)


def _row_name(row: sqlite3.Row) -> str:
    return _player_name(row["display_name"], row["phone_number"])