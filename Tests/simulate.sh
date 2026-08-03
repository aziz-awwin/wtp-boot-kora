#!/usr/bin/env bash

# Simulate one match against the Phase 1 FastAPI server.
# The server must already be running. Only python3 is required.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"
MATCH_TIME="${MATCH_TIME:-19:00}"

python3 - "$BASE_URL" "$MATCH_TIME" "$SCRIPT_DIR" <<'PY'
import json
import os
from pathlib import Path
import sys
from urllib.request import Request, urlopen


base_url = sys.argv[1].rstrip("/")
match_time = sys.argv[2]
project_dir = Path(sys.argv[3])


def read_admin_number():
    admin = os.getenv("ADMIN_NUMBER", "").strip()
    if admin:
        return admin

    env_file = project_dir / ".env"
    if env_file.exists():
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if line.startswith("ADMIN_NUMBER="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


admin_number = read_admin_number()
if not admin_number:
    print("ERROR: Set ADMIN_NUMBER in .env or in your shell.", file=sys.stderr)
    raise SystemExit(1)


def api(method, path, body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = Request(
        f"{base_url}{path}",
        data=data,
        headers=headers,
        method=method,
    )
    with urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


total = 0
passed = 0
failed = 0


def check(label, actual, expected):
    global total, passed, failed
    total += 1

    if actual == expected:
        passed += 1
        print(f"PASS: {label}")
        return

    failed += 1
    print(f"FAIL: {label}")
    print("  Expected:")
    print(json.dumps(expected, ensure_ascii=False, indent=4))
    print("  Actual:")
    print(json.dumps(actual, ensure_ascii=False, indent=4))


def command(label, phone_number, display_name, text, expected_messages):
    print(f"\n{display_name}: {text}")
    actual = api(
        "POST",
        "/command",
        {
            "phone_number": phone_number,
            "display_name": display_name,
            "text": text,
        },
    )
    check(label, actual, {"messages": expected_messages})


def match_state(label, expected):
    actual = api("GET", "/match")
    check(label, actual, expected)


def cleanup():
    try:
        api(
            "POST",
            "/command",
            {
                "phone_number": admin_number,
                "display_name": "Admin",
                "text": "!cancel",
            },
        )
    except Exception:
        pass


print("Football match simulation")
print(f"Server: {base_url}")
print(f"Admin:  {admin_number}")
print("This script resets any active match before testing.\n")

try:
    check("Health endpoint", api("GET", "/health"), {"status": "ok"})

    cleanup()
    match_state("No match before test", {"match": None})

    command(
        "Create match",
        admin_number,
        "Admin",
        f"!create 3 {match_time}",
        [
            "✅ Match created! "
            f"🕐 Today at {match_time} | 0/3 spots taken. "
            "Send !join to register."
        ],
    )

    command(
        "Youssef joins",
        "212600100001",
        "Youssef",
        "!join",
        ["✅ Youssef confirmed! Spot 1/3 taken."],
    )

    command(
        "Omar joins",
        "212600100002",
        "Omar",
        "!join",
        ["✅ Omar confirmed! Spot 2/3 taken."],
    )

    command(
        "Hassan joins",
        "212600100003",
        "Hassan",
        "!join",
        ["✅ Hassan confirmed! Spot 3/3 taken."],
    )

    command(
        "Karim waits",
        "212600100004",
        "Karim",
        "!join",
        [
            "Match is full. Karim added to waiting list "
            "at position 1 🕐"
        ],
    )

    match_state(
        "Full match and waiting list",
        {
            "match": {
                "capacity": 3,
                "status": "OPEN",
                "match_time": match_time,
            },
            "confirmed": ["Youssef", "Omar", "Hassan"],
            "waiting": ["Karim"],
        },
    )

    command(
        "Omar cancels and Karim is promoted",
        "212600100002",
        "Omar",
        "!cancel",
        ["Omar cancelled. Karim you're now confirmed! ✅"],
    )

    match_state(
        "State after promotion",
        {
            "match": {
                "capacity": 3,
                "status": "OPEN",
                "match_time": match_time,
            },
            "confirmed": ["Youssef", "Hassan", "Karim"],
            "waiting": [],
        },
    )

    command(
        "Close match",
        admin_number,
        "Admin",
        "!close",
        ["🔒 Match closed. Final lineup: Youssef, Hassan, Karim"],
    )

    match_state(
        "Closed match state",
        {
            "match": {
                "capacity": 3,
                "status": "CLOSED",
                "match_time": match_time,
            },
            "confirmed": ["Youssef", "Hassan", "Karim"],
            "waiting": [],
        },
    )

    command(
        "Delete test match",
        admin_number,
        "Admin",
        "!cancel",
        ["❌ Match cancelled by admin."],
    )

    match_state("No match after test", {"match": None})
finally:
    cleanup()

print("\n====================")
print(f"Tests:  {total}")
print(f"Passed: {passed}")
print(f"Failed: {failed}")
print("====================")

if failed:
    raise SystemExit(1)

print("All checks passed.")
PY