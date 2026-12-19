from __future__ import annotations

from typing import Any


def parse_calcom_booking_webhook(payload: dict[str, Any]) -> dict[str, Any]:
    """Parses Cal.com Free BOOKING_CREATED webhook payload safely."""
    data = payload.get("payload") or payload
    attendees = data.get("attendees") or []
    email = attendees[0].get("email", "").lower() if attendees else ""
    return {
        "trigger_event": payload.get("triggerEvent", "BOOKING_CREATED"),
        "attendee_email": email,
        "attendee_name": attendees[0].get("name", "") if attendees else "",
        "start_time": data.get("startTime"),
        "title": data.get("title", "Discovery Call — RK Media Works"),
    }
