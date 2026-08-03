"""Phase 1 FastAPI server for testing bot commands without WhatsApp."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime
import os
from pathlib import Path

import database
from bot import process_command
from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel, Field


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

ADMIN_NUMBER = os.getenv("ADMIN_NUMBER", "").strip()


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
    """Initialize the database when the FastAPI application starts."""
    if not ADMIN_NUMBER:
        raise RuntimeError("ADMIN_NUMBER is missing from the .env file.")

    database.init_db()
    yield


app = FastAPI(
    title="WhatsApp Football Queue Bot - Phase 1",
    lifespan=lifespan,
)


@app.get("/health")
def health() -> dict[str, str]:
    """Return a simple health check response."""
    return {"status": "ok"}


@app.post("/command", response_model=CommandResponse)
def command(payload: CommandRequest) -> CommandResponse:
    """Run one bot command without sending anything to WhatsApp."""
    messages = process_command(
        phone_number=payload.phone_number,
        display_name=payload.display_name,
        text=payload.text,
        admin_number=ADMIN_NUMBER,
    )

    return CommandResponse(messages=messages)


@app.get("/match")
def get_match_state():
    """Return the current match and queue state."""
    conn = database.get_connection()

    try:
        match = database.get_match(conn)

        if match is None:
            return {"match": None}

        confirmed_rows = database.list_registrations(
            conn,
            "CONFIRMED",
        )

        waiting_rows = database.list_registrations(
            conn,
            "WAITING",
        )

        match_time = datetime.fromisoformat(
            match["match_time"],
        )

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