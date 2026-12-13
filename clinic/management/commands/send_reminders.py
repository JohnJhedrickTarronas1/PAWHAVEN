"""Send in-app + email reminders for appointments/checkups starting within 24 hours.

Run it hourly, e.g. with cron:
    0 * * * * cd /path/to/vetcare && python manage.py send_reminders

Each item is reminded once (reminder_sent_at). Anything that enters the 24 hour
window is picked up on the next run, so a reminder reaches the owner between
23 and 24 hours before the visit (or immediately if booked less than 24h ahead).
"""
from datetime import datetime, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from clinic.models import Appointment, ScheduleEvent
from clinic.services import notify


class Command(BaseCommand):
    help = "Send 24-hour advance reminders for appointments and recommended checkups."

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=settings.REMINDER_HOURS, help="Lead time in hours (default 24)")
        parser.add_argument("--dry-run", action="store_true", help="List reminders without sending them")

    def handle(self, *args, **opts):
        now = timezone.now()
        horizon = now + timedelta(hours=opts["hours"])
        dry = opts["dry_run"]
        sent = 0

        events = ScheduleEvent.objects.filter(
            reminder_sent_at__isnull=True, starts_at__gt=now, starts_at__lte=horizon,
        ).select_related("owner", "pet", "branch")
        for ev in events:
            sent += self._remind(
                ev, ev.owner,
                f"Reminder: {ev.pet.name}'s checkup is tomorrow",
                f"{ev.pet.name} is due for a checkup on {timezone.localtime(ev.starts_at):%A, %b %d at %-I:%M %p}"
                + (f" at {ev.branch.name}." if ev.branch else ".") + " Bring any recent records and the food label.",
                "/schedule/", dry,
            )

        appts = Appointment.objects.filter(
            reminder_sent_at__isnull=True, status__in=["pending", "confirmed"],
            date__gte=timezone.localdate(), date__lte=horizon.astimezone(timezone.get_current_timezone()).date(),
        ).select_related("owner", "pet", "service", "branch")
        for a in appts:
            if not (now < a.starts_at <= horizon):
                continue
            sent += self._remind(
                a, a.owner, f"Reminder: {a.service.name} for {a.pet.name} is tomorrow",
                f"{a.service.name} for {a.pet.name} at {a.branch.name} on {timezone.localtime(a.starts_at):%A, %b %d at %-I:%M %p}.",
                "/appointments/", dry,
            )

        verb = "Would send" if dry else "Sent"
        self.stdout.write(self.style.SUCCESS(f"{verb} {sent} reminder(s)."))

    def _remind(self, obj, user, title, message, link, dry):
        if dry:
            self.stdout.write(f"  [dry-run] {user.username}: {title}")
            return 1
        with transaction.atomic():
            notify(user, title, message, link=link, email=True)
            obj.reminder_sent_at = timezone.now()
            obj.save(update_fields=["reminder_sent_at"])
        self.stdout.write(f"  sent -> {user.username}: {title}")
        return 1
