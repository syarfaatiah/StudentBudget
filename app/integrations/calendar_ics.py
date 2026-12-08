"""iCalendar (.ics) export so reminders land in Google / Apple / Outlook calendar without OAuth."""
from datetime import date, datetime, timezone


def _esc(s):
    return str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def build_ics(reminders):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//StudentBudget//EN", "CALSCALE:GREGORIAN"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for r in reminders:
        d = date.fromisoformat(r["due_date"])
        title = r["title"] + (f" (RM{r['amount']:.2f})" if r["amount"] else "")
        lines += [
            "BEGIN:VEVENT",
            f"UID:studentbudget-{r['id']}@local",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{d.strftime('%Y%m%d')}",
            f"SUMMARY:{_esc(title)}",
            "BEGIN:VALARM", "TRIGGER:-P1D", "ACTION:DISPLAY", f"DESCRIPTION:{_esc(title)}", "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
