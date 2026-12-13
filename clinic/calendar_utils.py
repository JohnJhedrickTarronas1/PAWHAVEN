"""Calendar helpers (.ics + Google Calendar quick-add). No model imports."""
from datetime import timezone as dt_timezone
from urllib.parse import urlencode

from django.utils import timezone


def _utc(dt):
    return dt.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _esc(text):
    return (
        (text or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def build_ics(items):
    """items: iterable of dicts(uid, title, start, end, details, location)."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//PawHaven//Preventive Care//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    stamp = _utc(timezone.now())
    for it in items:
        lines += [
            "BEGIN:VEVENT",
            f"UID:{it['uid']}",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_utc(it['start'])}",
            f"DTEND:{_utc(it['end'])}",
            f"SUMMARY:{_esc(it['title'])}",
            f"DESCRIPTION:{_esc(it.get('details', ''))}",
            f"LOCATION:{_esc(it.get('location', ''))}",
            "BEGIN:VALARM",
            "TRIGGER:-P1D",
            "ACTION:DISPLAY",
            "DESCRIPTION:Appointment tomorrow",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def google_calendar_url(item):
    params = {
        "action": "TEMPLATE",
        "text": item["title"],
        "dates": f"{_utc(item['start'])}/{_utc(item['end'])}",
        "details": item.get("details", ""),
        "location": item.get("location", ""),
    }
    return "https://calendar.google.com/calendar/render?" + urlencode(params)


class CalendarMixin:
    """Models implement calendar_fields(); the mixin gives .ics and Google links."""

    def calendar_fields(self):  # pragma: no cover
        raise NotImplementedError

    def ics_text(self):
        return build_ics([self.calendar_fields()])

    @property
    def google_url(self):
        return google_calendar_url(self.calendar_fields())
