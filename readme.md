# WhatsApp Football Match Queue — Full Design Document

## 1. Problem Statement

We have a WhatsApp group of 24 members used for football planning.  
When a match is announced with N spots (e.g. 10 or 20), more players than available spots may want to join.

We need a **first-come, first-served (FCFS) queue system** where:
- The first N players who register are **confirmed**
- Any additional players are added to a **waiting queue** in order
- If a confirmed player cancels, the **first player in the waiting queue is automatically promoted**

---

## 2. Context

- **Platform:** WhatsApp group (existing group "Foot 🥅🥅", 24 members)
- **Interaction mode:** All commands and responses are **public in the group** — full transparency, no private DMs
- **Admin:** One admin controls the match lifecycle
- **Scale:** 24 players max, one active match at a time

---

## 3. Player States

```
         !join (spot free)           !join (match full)
            ↓                               ↓
        CONFIRMED  ←── promoted ──── WAITING
            |                           |
         !cancel                     !cancel
            ↓                           ↓
        CANCELLED                   CANCELLED
```

---

## 4. Match Lifecycle

```
Admin !create <N> <time>
        ↓
    Match OPEN
        ↓
Admin !close  OR  match_time arrives
        ↓
    Match DELETED (hard delete)
        ↓
Group notified: "Match has ended, see you next time! 👋"
        ↓
System ready for next !create
```

**Rules:**
- Only one active match at a time
- Admin cannot run `!create` if a match is already OPEN
- Must `!close` or `!cancel` current match first

---

## 5. Commands

| Actor | Command | Action |
|---|---|---|
| Admin | `!create <N> <time>` | Open match with N spots at given time |
| Admin | `!close` | Close match + notify all waiting players |
| Admin | `!cancel` | Delete match immediately |
| Admin | `!capacity <N>` | Update capacity (triggers auto-promote or bump) |
| Admin | `!remove <number>` | Kick a confirmed player → auto-promote from queue |
| Player | `!join` | Confirmed if spot free, else added to waiting |
| Player | `!cancel` | Exit from confirmed or waiting |
| Both | `!status` | Show confirmed list + waiting queue |

---

## 6. Capacity Change Logic

```
Increase (10 → 12):
  → 2 free spots open
  → auto-promote first 2 in waiting queue
  → notify group

Decrease (10 → 8):
  → last 2 confirmed get bumped to front of waiting queue
  → notify group they lost their spot
```

---

## 7. Notifications

All notifications go to the **group chat**. No private messages.

| Event | Notification |
|---|---|
| `!join` → confirmed | Player confirmed, spots remaining |
| `!join` → waiting | Player added to queue, their position |
| Player cancels / admin removes | Promoted player announced to group |
| `!close` or `!cancel` | All waiting players notified, match ended |
| Capacity increase | Promoted players announced |
| Capacity decrease | Bumped players announced |

---

## 8. Data Model

### Player Identification
- **Primary key:** phone number
- **Optional:** display name (for readability in group messages)

### Player Entity
```
phone_number    TEXT    PRIMARY KEY
display_name    TEXT    (nullable)
```

### Match Entity
```
match_id        INTEGER PRIMARY KEY
capacity        INTEGER
status          TEXT    (OPEN / CLOSED)
match_time      DATETIME
created_at      DATETIME
```

**Constraint:** only one row with status = OPEN at any time.

### Registration Entity
```
id              INTEGER  PRIMARY KEY
phone_number    TEXT     FK → player
status          TEXT     (CONFIRMED / WAITING / CANCELLED)
sequence_number INTEGER  (auto-increment, strict FCFS ordering)
joined_at       DATETIME (for display only)
```

**Note:** No `match_id` in registration — since only one match exists at a time, all registrations always belong to the current match. On delete, `DELETE FROM registration` wipes everything cleanly.

---

## 9. FCFS Ordering — Sequence Number

```
Match starts → seq_counter = 0

Player A joins → seq = 1, joined_at = 14:32:01.500
Player B joins → seq = 2, joined_at = 14:32:01.500  ← same ms, no conflict
Player C joins → seq = 3, joined_at = 14:33:45.000
```

- `sequence_number` → **single source of truth** for ordering (no ties possible)
- `joined_at` → display only, shown in group messages

---

## 10. Deletion / History

- **Hard delete** — no history kept
- On match end: `DELETE FROM registration` → `DELETE FROM match`
- Player table persists (grows over time as new members interact)

---

## 11. Storage

- **SQLite** — file-based, zero extra services, built into Python
- Survives server restarts (state persists on disk)
- Auto-clear triggered at `match_time` via scheduled job:

```python
if current_time >= match_time:
    clear_match_state()
```

---

## 12. Architecture

```
WhatsApp Group
     ↕
Meta Cloud API (WhatsApp Cloud API)
     ↕
YOUR SERVER (OCI Always Free VM)
  ├── POST /webhook   (receives all group messages from Meta)
  ├── Bot logic       (parses commands, executes business logic)
  ├── SQLite          (persists match state)
  └── API call → Meta (sends replies back to group)
```

### Hosting
- **OCI Always Free Tier** (VM.Standard.E2.1.Micro)
- Always on — no cold starts (critical for Meta webhooks)
- Free forever
- Python + FastAPI server

### Tech Stack
- **Language:** Python
- **Framework:** FastAPI
- **Database:** SQLite (`sqlite3` built-in)
- **Hosting:** OCI Always Free VM
- **Webhook:** Meta WhatsApp Cloud API

---

## 13. Infrastructure Setup (Completed ✅)

### OCI VM
- **Provider:** Oracle Cloud Infrastructure (OCI) Always Free Tier
- **Shape:** VM.Standard.E2.1.Micro (1 OCPU, 1GB RAM, 0.48 Gbps)
- **OS:** Canonical Ubuntu 22.04 LTS (build 2026.06.29-0)
- **Public IP:** 84.235.169.237
- **Region:** Middle East
- **VCN:** vcn-20250614-1419-elk (existing, root compartment)
- **SSH:** Key pair generated and downloaded at VM creation

### VM Environment Setup
The following was installed and configured on the VM:

```bash
# 1. System update
sudo apt update && sudo apt upgrade -y

# 2. Python + pip + venv
sudo apt install python3-pip python3-venv -y

# 3. Project folder + virtual environment
mkdir wtp-bot && cd wtp-bot
python3 -m venv venv
source venv/bin/activate

# 4. Python packages installed
pip install fastapi uvicorn requests apscheduler
```

### Project Location on VM
```
/home/ubuntu/wtp-bot/
└── venv/   ← virtual environment (active)
```

---

## 14. Current Project Structure (Phase 1)

```
wtp-bot/
├── main.py           # Phase 1 FastAPI test API
├── database.py       # SQLite connection, schema, and queue operations
├── bot.py            # Command parser and business logic
├── whatsapp.py       # Meta API integration (deferred during Phase 1)
├── scheduler.py      # APScheduler integration (not implemented yet)
├── config.py         # Load .env variables
├── simulate.sh       # End-to-end local match simulation
├── .env              # Secrets and ADMIN_NUMBER (never commit)
└── requirements.txt  # fastapi uvicorn requests apscheduler python-dotenv
```

The simulation file may also be named `simulate_match.sh`. The examples below
use `simulate.sh`.

---

## 15. Environment Variables Required

```
WHATSAPP_TOKEN=        # Meta permanent access token
PHONE_NUMBER_ID=       # Meta phone number ID
VERIFY_TOKEN=          # Any string you choose for webhook verification
GROUP_ID=              # WhatsApp group ID
ADMIN_NUMBER=          # Admin's phone number (e.g. 212XXXXXXXXX)
```

For Phase 1 API testing, only `ADMIN_NUMBER` is required. The number must be
stored without `+`, spaces, or dashes.

Example:

```dotenv
ADMIN_NUMBER=212600000000
```

---

## 16. Phase 1 Testing API

Phase 1 exposes a small HTTP API so the command and database logic can be tested
before connecting the project to WhatsApp.

Start the server from the project directory:

```bash
cd ~/wtp-bot
source venv/bin/activate
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Interactive FastAPI documentation is available at:

```
http://127.0.0.1:8000/docs
```

### `GET /health`

Checks whether the FastAPI server is running.

Request:

```bash
curl http://127.0.0.1:8000/health
```

Response:

```json
{
  "status": "ok"
}
```

### `POST /command`

Simulates a WhatsApp command without calling the Meta API.

Request body:

```json
{
  "phone_number": "212600000001",
  "display_name": "Youssef",
  "text": "!join"
}
```

Example request:

```bash
curl -X POST http://127.0.0.1:8000/command \
  -H "Content-Type: application/json" \
  -d '{
    "phone_number": "212600000001",
    "display_name": "Youssef",
    "text": "!join"
  }'
```

Response:

```json
{
  "messages": [
    "✅ Youssef confirmed! Spot 1/3 taken."
  ]
}
```

The endpoint passes the request to `bot.process_command()` and returns the
generated group messages as a JSON list. Admin commands only succeed when
`phone_number` exactly matches the backend `ADMIN_NUMBER`.

### `GET /match`

Returns the current match and queue state. This endpoint is read-only and does
not require authentication.

Example request:

```bash
curl http://127.0.0.1:8000/match
```

Response when a match exists:

```json
{
  "match": {
    "capacity": 3,
    "status": "OPEN",
    "match_time": "19:00"
  },
  "confirmed": [
    "Youssef",
    "Omar",
    "Hassan"
  ],
  "waiting": [
    "Karim"
  ]
}
```

Confirmed and waiting players are returned in `sequence_number` order. When a
player has no display name, their phone number is returned instead.

Response when no match exists:

```json
{
  "match": null
}
```

---

## 17. Local Match Simulation Script

`simulate.sh` performs an end-to-end Phase 1 test against a running FastAPI
server. It sends real HTTP requests to `/health`, `/command`, and `/match`, then
compares every response with an expected JSON result.

### Simulated Flow

1. Check server health.
2. Delete any existing active or closed test match.
3. Create a three-player match.
4. Register Youssef, Omar, and Hassan as confirmed.
5. Add Karim to the waiting queue.
6. Verify the full match state through `GET /match`.
7. Cancel Omar and verify that Karim is promoted automatically.
8. Close the match and verify the final lineup.
9. Delete the test match.
10. Verify that `GET /match` returns `{"match": null}`.

The current script performs 14 checks and prints `PASS` or `FAIL` for each one.

### Requirements

- macOS or Linux
- Bash
- Python 3
- The Phase 1 FastAPI server already running
- The same `ADMIN_NUMBER` used by the backend

### Run the Script

Make it executable once:

```bash
chmod +x simulate.sh
```

Run it from the project directory, where `.env` is available:

```bash
./simulate.sh
```

The script first checks the `ADMIN_NUMBER` environment variable. If it is not
set, it looks for `ADMIN_NUMBER` in a `.env` file located in the same directory
as the script.

It can also be supplied directly:

```bash
ADMIN_NUMBER=212600000000 ./simulate.sh
```

The value must exactly match the number loaded by the running FastAPI server.
If the numbers differ, admin commands return:

```json
{
  "messages": [
    "Admin command only."
  ]
}
```

After changing the backend `.env`, restart Uvicorn so the server reloads the
new admin number.

Optional settings:

```bash
BASE_URL=http://127.0.0.1:8000 \
MATCH_TIME=19:00 \
ADMIN_NUMBER=212600000000 \
./simulate.sh
```

Successful output ends with:

```text
====================
Tests:  14
Passed: 14
Failed: 0
====================
All checks passed.
```

The script attempts cleanup before and after the simulation so test data does
not remain in SQLite.

---

## 18. Implementation Order (Next Steps)

| Step | File | Status |
|---|---|---|
| 1 | Project structure + requirements.txt + config.py | ✅ Complete |
| 2 | database.py — SQLite connection + init_db() + CRUD | ✅ Complete |
| 3 | whatsapp.py — send_message() function | ⏸ Deferred for Phase 1 |
| 4 | bot.py — command parser + all business logic | ✅ Complete |
| Phase 1 | main.py — `/health`, `/command`, and `/match` test API | ✅ Complete |
| Phase 1 | simulate.sh — end-to-end local logic test | ✅ Complete |
| 5 | scheduler.py — APScheduler + match_time auto-delete | ⏳ |
| 6 | main.py — Meta GET/POST webhook integration | ⏳ |
| 7 | systemd service — keep bot running after SSH disconnect | ⏳ |
| 8 | OCI Security List — open port 8000 for Meta webhook | ⏳ |
| 9 | Meta Developer Console — register webhook URL | ⏳ |
| 10 | Test with Meta test phone number | ⏳ |
| 11 | Go live in group | ⏳ |
