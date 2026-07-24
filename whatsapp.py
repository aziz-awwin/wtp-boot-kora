"""Small client for sending text messages through Meta's WhatsApp API."""

# from __future__ import annotations

# import requests

# from config import settings


# GRAPH_API_VERSION = "v19.0"
# REQUEST_TIMEOUT_SECONDS = 15


# class WhatsAppAPIError(RuntimeError):
#     """Raised when Meta rejects a message or the HTTP request fails."""


# def send_message(group_id: str, text: str) -> dict:
#     """Send one text message to the configured WhatsApp group.

#     Returns Meta's decoded JSON response. Raises ``WhatsAppAPIError`` when the
#     request cannot be completed or Meta returns a non-success status code.
#     """
#     url = (
#         f"https://graph.facebook.com/{GRAPH_API_VERSION}/"
#         f"{settings.phone_number_id}/messages"
#     )
#     headers = {
#         "Authorization": f"Bearer {settings.whatsapp_token}",
#         "Content-Type": "application/json",
#     }
#     payload = {
#         "messaging_product": "whatsapp",
#         "to": group_id,
#         "type": "text",
#         "text": {"body": text},
#     }

#     try:
#         response = requests.post(
#             url,
#             json=payload,
#             headers=headers,
#             timeout=REQUEST_TIMEOUT_SECONDS,
#         )
#     except requests.RequestException as exc:
#         raise WhatsAppAPIError(f"Could not reach Meta WhatsApp API: {exc}") from exc

#     if not response.ok:
#         try:
#             error_details = response.json()
#         except ValueError:
#             error_details = response.text
#         raise WhatsAppAPIError(
#             f"Meta WhatsApp API returned HTTP {response.status_code}: "
#             f"{error_details}"
#         )

#     try:
#         return response.json()
#     except ValueError as exc:
#         raise WhatsAppAPIError("Meta returned a non-JSON success response.") from exc
