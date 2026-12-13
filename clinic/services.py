"""Business logic: capacity, atomic booking, pricing, recommendations, publishing."""
import math
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import (
    ACTIVE_STATUSES, Appointment, Branch, BranchStock, DietCategory, DietItem,
    Notification, Promo, ScheduleEvent, TAG_LABELS,
)

RESOURCE_CATEGORIES = {
    "vet": ["consultation", "vaccination"],
    "grooming": ["grooming"],
    "kennel": ["boarding"],
}


def _fmt_time(dt_or_time):
    return dt_or_time.strftime("%I:%M %p").lstrip("0")


class BookingError(Exception):
    """Raised when a booking cannot be made (full, closed, invalid)."""


# --------------------------------------------------------------------- notify
def notify(user, title, message, link="", email=True):
    Notification.objects.create(user=user, title=title, message=message, link=link)
    if email and user.email:
        send_mail(title, message, settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=True)


def grant_admin_perms(user):
    user.user_permissions.set(Permission.objects.filter(content_type__app_label="clinic"))


# ------------------------------------------------------------------- capacity
def capacity_for(branch, resource):
    return {"vet": branch.vet_rooms, "grooming": branch.grooming_stations, "kennel": branch.kennel_capacity}[resource]


def slot_times(branch, service):
    """Start times a service can be booked at, on the branch's 30/60 minute grid."""
    step = 30 if service.resource == "vet" else 60
    needed = 60 if service.is_boarding else (service.duration_minutes or 30)
    anchor = date(2000, 1, 1)
    cur = datetime.combine(anchor, branch.opens)
    last = datetime.combine(anchor, branch.closes) - timedelta(minutes=needed)
    out = []
    while cur <= last:
        out.append(cur.time())
        cur += timedelta(minutes=step)
    return out


def used_in_slot(branch, resource, day, t, exclude_pk=None):
    qs = Appointment.objects.filter(
        branch=branch, date=day, time=t,
        service__category__in=RESOURCE_CATEGORIES[resource], status__in=ACTIVE_STATUSES,
    )
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return qs.count()


def kennel_nights_used(branch, start, end, exclude_pk=None):
    """Peak number of occupied kennels on any night in [start, end)."""
    appts = list(Appointment.objects.filter(
        branch=branch, service__category="boarding", status__in=ACTIVE_STATUSES,
        date__lt=end, end_date__gt=start,
    ).exclude(pk=exclude_pk or 0))
    peak, d = 0, start
    while d < end:
        peak = max(peak, sum(1 for a in appts if a.date <= d < a.end_date))
        d += timedelta(days=1)
    return peak


def slots_for(branch, service, day):
    """Slot list with live remaining capacity for the booking screen."""
    if day < timezone.localdate() or not branch.is_open_on(day):
        return []
    now = timezone.localtime()
    out = []
    for t in slot_times(branch, service):
        if day == now.date() and datetime.combine(day, t) <= now.replace(tzinfo=None) + timedelta(minutes=30):
            continue
        if service.is_boarding:
            remaining = branch.kennel_capacity - kennel_nights_used(branch, day, day + timedelta(days=1))
        else:
            remaining = capacity_for(branch, service.resource) - used_in_slot(branch, service.resource, day, t)
        out.append({"value": t.strftime("%H:%M"), "label": _fmt_time(t), "remaining": max(remaining, 0)})
    return out


def branch_availability(branch, day=None):
    """Live numbers shown on the map and landing page."""
    day = day or timezone.localdate()
    now = timezone.localtime()
    result = {"vet_slots_left": 0, "grooming_slots_left": 0, "kennels_free": 0, "open_today": branch.is_open_on(day)}
    result["kennels_free"] = max(branch.kennel_capacity - kennel_nights_used(branch, day, day + timedelta(days=1)), 0)
    if not result["open_today"]:
        return result
    booked = {}
    for a in Appointment.objects.filter(branch=branch, date=day, status__in=ACTIVE_STATUSES).select_related("service"):
        booked[(a.service.resource, a.time)] = booked.get((a.service.resource, a.time), 0) + 1
    for resource, key, probe in (("vet", "vet_slots_left", "consultation"), ("grooming", "grooming_slots_left", "grooming")):
        class _S:  # lightweight stand-in so slot_times can compute the grid
            pass
        s = _S(); s.resource = resource; s.is_boarding = False; s.duration_minutes = 30 if resource == "vet" else 60
        total = 0
        for t in slot_times(branch, s):
            if datetime.combine(day, t) <= now.replace(tzinfo=None):
                continue
            total += max(capacity_for(branch, resource) - booked.get((resource, t), 0), 0)
        result[key] = total
    return result


def branch_payload(branch):
    return {
        "id": branch.pk, "name": branch.name, "address": branch.address, "city": branch.city,
        "phone": branch.phone, "email": branch.email, "lat": branch.latitude, "lng": branch.longitude,
        "hours": branch.hours_label, **branch_availability(branch),
    }


def haversine_km(lat1, lng1, lat2, lng2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# -------------------------------------------------------------------- pricing
def quote(service, day, end_date=None, promo_code=""):
    nights = 1
    if service.is_boarding and end_date and day:
        nights = max((end_date - day).days, 0)
    subtotal = (service.price * nights).quantize(Decimal("0.01"))
    promo, discount, message, ok = None, Decimal("0.00"), "", True
    code = (promo_code or "").strip()
    if code:
        try:
            promo = Promo.objects.get(code__iexact=code)
            ok, message = promo.validate_for(service)
            if ok:
                discount = promo.discount_for(subtotal)
            else:
                promo = None
        except Promo.DoesNotExist:
            ok, message = False, "That promo code was not found."
    return {"subtotal": subtotal, "discount": discount, "total": subtotal - discount,
            "nights": nights, "promo": promo, "promo_ok": ok, "message": message}


# -------------------------------------------------------------------- booking
def create_booking(owner, pet, branch, service, day, t, end_date=None, promo_code="", notes=""):
    """Create an appointment without ever overbooking.

    Everything happens inside transaction.atomic(). The branch row is locked
    (select_for_update on databases that support it) and SQLite runs the
    transaction in IMMEDIATE mode, so concurrent bookings are serialised: the
    capacity count we read is still true when we insert.
    """
    if not service.is_active or not branch.is_active:
        raise BookingError("That service or branch is not available.")
    with transaction.atomic():
        branch = Branch.objects.select_for_update().get(pk=branch.pk)
        if day < timezone.localdate():
            raise BookingError("Please choose a date that is today or later.")
        if not branch.is_open_on(day):
            raise BookingError(f"{branch.name} is closed on that day ({branch.hours_label}).")
        if t not in slot_times(branch, service):
            raise BookingError("That time is outside the branch's booking hours.")
        if datetime.combine(day, t) <= timezone.localtime().replace(tzinfo=None):
            raise BookingError("That time has already passed.")

        if service.is_boarding:
            if not end_date or end_date <= day:
                raise BookingError("Choose a check-out date after the check-in date.")
            if end_date - day > timedelta(days=30):
                raise BookingError("Boarding stays are limited to 30 nights online. Please call the branch.")
            peak = kennel_nights_used(branch, day, end_date)
            if peak >= branch.kennel_capacity:
                raise BookingError("No kennels are free for all of those nights. Try different dates or another branch.")
        else:
            end_date = None
            if used_in_slot(branch, service.resource, day, t) >= capacity_for(branch, service.resource):
                raise BookingError("That slot was just taken. Please pick another time.")

        duplicate = Appointment.objects.filter(
            pet=pet, date=day, time=t, status__in=ACTIVE_STATUSES
        ).exists()
        if duplicate:
            raise BookingError(f"{pet.name} already has a booking at that time.")

        q = quote(service, day, end_date, promo_code)
        if (promo_code or "").strip() and not q["promo_ok"]:
            raise BookingError(q["message"])
        promo = None
        if q["promo"]:
            promo = Promo.objects.select_for_update().get(pk=q["promo"].pk)
            ok, msg = promo.validate_for(service)
            if not ok:
                raise BookingError(msg)
            Promo.objects.filter(pk=promo.pk).update(times_used=F("times_used") + 1)

        appt = Appointment.objects.create(
            owner=owner, pet=pet, branch=branch, service=service, date=day, time=t, end_date=end_date,
            promo=promo, subtotal=q["subtotal"], discount=q["discount"], total=q["total"], notes=notes,
            status=Appointment.Status.CONFIRMED,
        )
    notify(
        owner, "Booking confirmed",
        f"{service.name} for {pet.name} at {branch.name} on {day:%b %d, %Y} at {_fmt_time(t)}.",
        link="/appointments/",
    )
    return appt


# ------------------------------------------------------------ recommendations
DIET_TEXT = {
    "growth": "Feed a complete puppy/kitten growth diet in 3-4 small meals a day. Move to adult food only when your vet says growth is complete.",
    "dental": "Use a dental-care diet with an abrasive kibble texture, and add daily tooth brushing. Avoid sticky treats and table scraps.",
    "weight": "Switch to a calorie-controlled weight-management diet. Measure each meal with a scoop, limit treats to 10% of daily calories, and weigh in every 2-4 weeks.",
    "hypoallergenic": "Feed a hydrolysed or novel-protein diet exclusively for 8-12 weeks. No flavoured treats, chews, or flavoured medications during the trial.",
    "renal": "Use a kidney-support diet with controlled phosphorus and high-quality protein. Keep fresh water available at all times.",
    "senior": "Feed a senior formula with joint support and moderate calories. Smaller, more frequent meals can help digestion.",
    "adult": "Continue a complete and balanced adult maintenance diet. Measure portions to hold a lean body condition.",
}
DIET_PRIORITY = ["hypoallergenic", "renal", "weight", "dental", "growth", "senior", "adult"]


def recommend(pet, tags, weight=None, previous_weight=None, today=None):
    """Rule-based suggestion for the vet to adjust: next checkup date + diet category."""
    today = today or timezone.localdate()
    tags = set(tags or [])
    age = pet.age_months
    rules = []  # (days, diet_slug, reason)

    if "puppy_booster" in tags or (age is not None and age < 4):
        rules.append((21, "growth", "Young pet on a booster schedule: the next vaccine is due in 3 weeks."))
    elif age is not None and age < 12:
        rules.append((60, "growth", "Still growing: re-check growth and parasite control in 2 months."))
    if "dental" in tags:
        rules.append((30, "dental", "Dental follow-up: re-examine gums and teeth in 4 weeks."))
    if "overweight" in tags:
        rules.append((28, "weight", "Weight management: weigh-in and body-condition check in 4 weeks."))
    if "food_allergy" in tags or (pet.allergies and "food" in pet.allergies.lower()):
        rules.append((42, "hypoallergenic", "Food allergy: review the elimination diet trial in 6 weeks."))
    if "kidney" in tags:
        rules.append((90, "renal", "Kidney concern: repeat bloodwork and review diet in 3 months."))
    if "skin" in tags:
        rules.append((30, "hypoallergenic" if "food_allergy" in tags else "adult", "Skin or coat condition: re-check lesions in 4 weeks."))
    if "senior" in tags or (age is not None and age >= 84):
        rules.append((180, "senior", "Senior pet: wellness exam every 6 months."))
    grown = age is None or age >= 12  # young pets are expected to gain weight
    if grown and weight is not None and previous_weight:
        change = (Decimal(weight) - Decimal(previous_weight)) / Decimal(previous_weight) * 100
        if abs(change) >= 10:
            direction = "gain" if change > 0 else "loss"
            rules.append((28, "weight" if change > 0 else "adult", f"Weight {direction} of {abs(change):.0f}% since the last visit: re-check in 4 weeks."))
    if not rules:
        rules.append((365, "adult", "Healthy: routine annual wellness exam and vaccine review."))

    days = min(r[0] for r in rules)
    slugs = {r[1] for r in rules}
    slug = next(s for s in DIET_PRIORITY if s in slugs)
    return {
        "next_date": today + timedelta(days=days),
        "diet_slug": slug,
        "diet_text": DIET_TEXT[slug],
        "reasons": [r[2] for r in sorted(rules, key=lambda r: r[0])],
    }


def next_open_day(branch, day):
    if not branch:
        return day
    for _ in range(14):
        if branch.is_open_on(day):
            return day
        day += timedelta(days=1)
    return day


@transaction.atomic
def publish_checkup(checkup):
    """One-click confirmation: update pet, post to the owner's schedule, notify."""
    pet = checkup.pet
    pet.weight_kg = checkup.weight_kg
    pet.save(update_fields=["weight_kg"])
    checkup.confirmed = True
    checkup.confirmed_at = timezone.now()
    checkup.save()

    if checkup.appointment and checkup.appointment.status != Appointment.Status.COMPLETED:
        checkup.appointment.status = Appointment.Status.COMPLETED
        checkup.appointment.save(update_fields=["status"])

    event = None
    if checkup.next_checkup_date:
        day = next_open_day(checkup.branch, checkup.next_checkup_date)
        opens = checkup.branch.opens if checkup.branch else time(10, 0)
        start = timezone.make_aware(datetime.combine(day, max(opens, time(9, 0))))
        event, created = ScheduleEvent.objects.get_or_create(
            source_checkup=checkup,
            defaults=dict(owner=pet.owner, pet=pet, branch=checkup.branch, title="", starts_at=start),
        )
        if not created and event.starts_at != start:
            event.reminder_sent_at = None
        event.starts_at = start
        event.title = f"Next checkup - {pet.name}"
        notes = [f"Recommended by your vet after the {checkup.created_at:%b %d, %Y} visit."]
        notes += checkup.reasons
        if checkup.diet_recommendation:
            notes.append("Diet: " + checkup.diet_recommendation)
        event.notes = "\n".join(notes)
        event.save()

    msg = f"{pet.name}'s checkup is complete."
    if event:
        msg += f" Next checkup: {event.starts_at:%A, %b %d, %Y at %I:%M %p}. It is on your schedule with a calendar file ready to download."
    notify(pet.owner, f"Checkup summary for {pet.name}", msg, link=f"/pets/{pet.pk}/")
    return event


# ----------------------------------------------------------------------- diet
def diet_guide_for(pet):
    """Items for the pet's latest confirmed checkup, with stock and where-to-buy."""
    checkup = pet.latest_checkup
    if not checkup or not checkup.diet_category:
        return checkup, [], []
    allergy_words = [w for w in pet.allergies.lower().replace(";", ",").replace("/", ",").split(",") for w in [w.strip()] if len(w) >= 3]
    items = (
        DietItem.objects.filter(category=checkup.diet_category, species__in=[pet.species, "all"])
        .prefetch_related("stock__branch", "purchase_options")
    )
    cards = []
    for item in items:
        hay = f"{item.name} {item.allergens} {item.description}".lower()
        conflicts = [w for w in allergy_words if w in hay or any(w in tok for tok in hay.split())]
        stock = sorted(item.stock.all(), key=lambda s: (s.quantity == 0, s.price))
        cards.append({"item": item, "conflicts": conflicts, "stock": stock, "options": list(item.purchase_options.all())})
    cards.sort(key=lambda c: bool(c["conflicts"]))
    return checkup, cards, allergy_words