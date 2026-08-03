"""APScheduler setup for automatic match cleanup."""

from datetime import datetime

from apscheduler.jobstores.base import JobLookupError
from apscheduler.schedulers.background import BackgroundScheduler

import database
import whatsapp


MATCH_END_JOB_ID = "match_end"

scheduler = BackgroundScheduler(
    timezone="Africa/Casablanca",
)


def _end_match_job() -> None:
    """Delete the active match and notify the WhatsApp group."""
    with database.transaction() as conn:
        if database.get_match(conn) is None:
            return

        database.delete_match_data(conn)

    whatsapp.send_message(
        "⚽ Match time! Have fun everyone. See you next time 👋"
    )


def schedule_match_end(match_time: datetime) -> None:
    """Schedule or replace the one-time match-end job."""
    if not scheduler.running:
        scheduler.start()

    scheduler.add_job(
        _end_match_job,
        trigger="date",
        run_date=match_time,
        id=MATCH_END_JOB_ID,
        replace_existing=True,
    )


def cancel_scheduled_job() -> None:
    """Cancel the match-end job after admin !cancel or !close."""
    try:
        scheduler.remove_job(MATCH_END_JOB_ID)
    except JobLookupError:
        pass