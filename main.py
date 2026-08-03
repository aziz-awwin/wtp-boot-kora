"""FastAPI server for local testing and Meta WhatsApp webhooks."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

import database
import whatsapp
from bot import process_command
from config import settings
from scheduler import scheduler


class CommandRequest(BaseModel):
    """JSON body accepted by POST /command."""

    phone_number: str = Field(min_length=1)
    display_name: str | None = None
    text: str = Field(min_length=1)


class CommandResponse(BaseModel):
    """Messages returned by the command processor."""

    messages: list[str]


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize SQLite and start APScheduler."""
    database.init_db()

    if not scheduler.running:
        scheduler.start()

    yield

    if scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="WhatsApp Football Queue Bot",
    lifespan=lifespan,
)


@app.get("/health")
def health() -> dict[str, str]:
    """Return a simple health check response."""
    return {"status": "ok"}


@app.post("/command", response_model=CommandResponse)
def command(payload: CommandRequest) -> CommandResponse:
    """Run one bot command without receiving it from WhatsApp."""
    messages = process_command(
        phone_number=payload.phone_number,
        display_name=payload.display_name,
        text=payload.text,
        admin_number=settings.admin_number,
    )
    return CommandResponse(messages=messages)


@app.get("/match")
def get_match_state() -> dict[str, object | None]:
    """Return the current match and queue state without modifying it."""
    conn = database.get_connection()

    try:
        match = database.get_match(conn)

        if match is None:
            return {"match": None}

        confirmed_rows = database.list_registrations(conn, "CONFIRMED")
        waiting_rows = database.list_registrations(conn, "WAITING")
        match_time = datetime.fromisoformat(match["match_time"])

        confirmed = [
            row["display_name"] or row["phone_number"]
            for row in confirmed_rows
        ]
        waiting = [
            row["display_name"] or row["phone_number"]
            for row in waiting_rows
        ]

        return {
            "match": {
                "capacity": match["capacity"],
                "status": match["status"],
                "match_time": match_time.strftime("%H:%M"),
            },
            "confirmed": confirmed,
            "waiting": waiting,
        }
    finally:
        conn.close()


@app.get("/webhook")
def verify_webhook(
    mode: str | None = Query(default=None, alias="hub.mode"),
    verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> Response:
    """Verify the webhook callback URL for Meta."""
    if mode == "subscribe" and verify_token == settings.verify_token:
        return Response(content=challenge or "", media_type="text/plain")

    raise HTTPException(status_code=403, detail="Webhook verification failed.")


@app.post("/webhook")
async def receive_webhook(request: Request) -> dict[str, str]:
    """Process incoming WhatsApp text messages and send bot replies."""
    payload = await request.json()

    for phone_number, display_name, text in _extract_text_messages(payload):
        if not text.strip().startswith("!"):
            continue

        replies = process_command(
            phone_number=phone_number,
            display_name=display_name,
            text=text,
            admin_number=settings.admin_number,
        )

        for reply in replies:
            whatsapp.send_message(reply)

    return {"status": "ok"}


def _extract_text_messages(
    payload: dict,
) -> list[tuple[str, str | None, str]]:
    """Extract sender, display name, and body from Meta webhook payloads."""
    extracted: list[tuple[str, str | None, str]] = []

    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})

            names_by_id = {
                contact.get("wa_id"): contact.get("profile", {}).get("name")
                for contact in value.get("contacts", [])
                if contact.get("wa_id")
            }

            for message in value.get("messages", []):
                if message.get("type") != "text":
                    continue

                phone_number = message.get("from")
                text = message.get("text", {}).get("body")

                if not phone_number or not isinstance(text, str):
                    continue

                extracted.append(
                    (
                        phone_number,
                        names_by_id.get(phone_number),
                        text,
                    )
                )

    return extracted