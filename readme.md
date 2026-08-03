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
| Admin | `!remove <number>` | Kick a player (CONFIRMED or WAITING) → auto-promote if CONFIRMED |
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
| Player cancels / admin removes confirmed | Promoted player announced to group |
| Admin removes waiting player | Player removed from waiting list |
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
status          TEXT     (CONFIRMED / WAITING)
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
YOUR SERVER (OCI Always Free VM — 84.235.169.237)
  ├── POST /webhook   (receives all group messages from Meta)
  ├── Bot logic       (parses commands, executes business logic)
  ├── SQLite          (persists match state)
  └── API call → Meta (sends replies back to group)
```

### Hosting
- **Provider:** Oracle Cloud Infrastructure (OCI) Always Free Tier
- **Shape:** VM.Standard.E2.1.Micro (1 OCPU, 1GB RAM, 0.48 Gbps)
- **OS:** Canonical Ubuntu 22.04 LTS (build 2026.06.29-0)
- **Public IP:** 84.235.169.237
- **Region:** Middle East
- **VCN:** vcn-20250614-1419-elk (root compartment)
- **Always on** — no cold starts (critical for Meta webhooks)
- **Free forever**

### Tech Stack
- **Language:** Python 3.10+
- **Framework:** FastAPI + uvicorn
- **Database:** SQLite (`sqlite3` built-in)
- **Scheduler:** APScheduler
- **Hosting:** OCI Always Free VM
- **Webhook:** Meta WhatsApp Cloud API (WhatsApp Business API)

---

## 13. Infrastructure Setup (Completed ✅)

### VM Environment Setup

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
pip install fastapi uvicorn requests apscheduler python-dotenv
```

### SSH Access
```bash
ssh -i ~/path/to/ssh-key.key ubuntu@84.235.169.237
```

---

## 14. Project Structure

```
wtp-bot/
├── main.py           # FastAPI server (Phase 1: test API / Phase 2: real webhook)
├── database.py       # SQLite connection, schema, and all queue operations
├── bot.py            # Command parser and business logic
├── whatsapp.py       # Meta API send_message() — Phase 2
├── scheduler.py      # APScheduler auto-delete at match_time — Phase 2
├── config.py         # Loads .env variables
├── simulate.sh       # End-to-end local test script (14 checks) ✅
├── .env              # Secrets (never commit)
├── .env.example      # Template for required variables
├── requirements.txt  # All dependencies
└── .gitignore        # Excludes .env, venv/, *.db
```

### GitHub Repository
`https://github.com/aziz-awwin/wtp-boot-kora`

---

## 15. Environment Variables

```dotenv
WHATSAPP_TOKEN=        # Meta permanent access token (Phase 2)
PHONE_NUMBER_ID=       # Meta phone number ID (Phase 2)
VERIFY_TOKEN=          # Any string for webhook verification (Phase 2)
GROUP_ID=              # WhatsApp group ID (Phase 2)
ADMIN_NUMBER=          # Admin phone number e.g. 212XXXXXXXXX (Phase 1+)
```

For Phase 1, only `ADMIN_NUMBER` is required.

---

## 16. Phase 1 API Endpoints (Completed ✅)

### `GET /health`
Checks whether the server is running.
```json
{"status": "ok"}
```

### `POST /command`
Simulates a WhatsApp command without calling Meta API.
```json
// Request
{"phone_number": "212600000001", "display_name": "Youssef", "text": "!join"}

// Response
{"messages": ["✅ Youssef confirmed! Spot 1/3 taken."]}
```

### `GET /match`
Returns current match state. Read-only, no authentication.
```json
{
  "match": {"capacity": 3, "status": "OPEN", "match_time": "19:00"},
  "confirmed": ["Youssef", "Omar", "Hassan"],
  "waiting": ["Karim"]
}
```
Returns `{"match": null}` when no active match exists.

---

## 17. simulate.sh — End-to-End Test Script (Completed ✅)

`simulate.sh` performs a full match lifecycle test against the running FastAPI server. No external dependencies — uses Python's built-in `urllib` only.

### What it tests (14 checks)

```
1.  GET /health → server running
2.  GET /match → no active match before test
3.  !create 3 19:00 → match created
4.  Youssef !join → confirmed spot 1/3
5.  Omar !join → confirmed spot 2/3
6.  Hassan !join → confirmed spot 3/3
7.  Karim !join → waiting list position 1
8.  GET /match → full match + waiting state
9.  Omar !cancel → Karim auto-promoted
10. GET /match → state after promotion
11. Admin !close → final lineup announced
12. GET /match → match status CLOSED
13. Admin !cancel → match deleted
14. GET /match → no active match after test
```

### How to run

```bash
# Make executable once
chmod +x simulate.sh

# Run with admin number
ADMIN_NUMBER=212600000000 ./simulate.sh
```

### Expected output

```
====================
Tests:  14
Passed: 14
Failed: 0
====================
All checks passed.
```

---

## 18. Phase 2 — WhatsApp Integration (Next Steps)

| Step | Task | Status |
|---|---|---|
| 1 | Meta Developer account + WhatsApp app setup | ⏳ |
| 2 | `whatsapp.py` — `send_message()` function | ⏳ |
| 3 | `scheduler.py` — auto-delete at match_time | ⏳ |
| 4 | Update `main.py` — real GET/POST webhook | ⏳ |
| 5 | Fill `.env` with Meta credentials | ⏳ |
| 6 | Deploy to OCI VM (SCP files, open port 8000) | ⏳ |
| 7 | Register webhook with Meta Developer Console | ⏳ |
| 8 | Test with Meta test phone number | ⏳ |
| 9 | Go live in the group ⚽ | ⏳ |