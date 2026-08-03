


"""Meta WhatsApp Cloud API client."""

import requests

from config import settings


API_URL = (
    f"https://graph.facebook.com/v19.0/"
    f"{settings.phone_number_id}/messages"
)


def send_message(text: str) -> dict:
    """Send a text message to the configured WhatsApp group."""
    headers = {
        "Authorization": f"Bearer {settings.whatsapp_token}",
        "Content-Type": "application/json",
    }

    payload = {
        "messaging_product": "whatsapp",
        "to": settings.group_id,
        "type": "text",
        "text": {"body": text},
    }

    response = requests.post(
        API_URL,
        headers=headers,
        json=payload,
        timeout=15,
    )
    response.raise_for_status()
    return response.json()