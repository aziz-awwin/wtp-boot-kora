"""Phase 1 FastAPI server for testing bot commands without WhatsApp."""

from __future__ import annotations

from contextlib import asynccontextmanager
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel, Field

from bot import process_command
from database import init_db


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

    init_db()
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
