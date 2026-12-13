import json
from datetime import date, datetime, timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from . import services
from .forms import (BookingForm, CheckupForm, CheckupReviewForm, LoginForm, PetForm, SignUpForm,
                    VaccinationForm)
from .models import (Appointment, Branch, BranchStock, Checkup, Notification, Pet, Promo,
                     ScheduleEvent, Service, User, Vaccination)


def _fmt_12h(dt_or_time):
    return dt_or_time.strftime("%I:%M %p").lstrip("0")


# ---------------------------------------------------------------- permissions
def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def staff_branch_qs(user, qs, field="branch"):
    """Vets/groomers see their own branch; admins see everything."""
    if user.is_clinic_staff and user.branch_id:
        return qs.filter(**{field: user.branch})
    return qs


# --------------------------------------------------------------------- public
def landing(request):
    branches = Branch.objects.filter(is_active=True)
    cards = [{"branch": b, **services.branch_availability(b)} for b in branches]
    today = timezone.localdate()
    promos = Promo.objects.filter(is_active=True, valid_from__lte=today, valid_to__gte=today)
    by_cat = {}
    for s in Service.objects.filter(is_active=True):
        by_cat.setdefault(s.get_category_display(), []).append(s)
    return render(request, "clinic/landing.html", {
        "cards": cards, "promos": promos, "service_groups": by_cat,
    })


def branches_page(request):
    branches = Branch.objects.filter(is_active=True)
    cards = [{"branch": b, **services.branch_availability(b)} for b in branches]
    return render(request, "clinic/branches.html", {"cards": cards})


@require_GET
def api_branches(request):
    data = [services.branch_payload(b) for b in Branch.objects.filter(is_active=True)]
    return JsonResponse({"branches": data, "as_of": _fmt_12h(timezone.localtime())})


def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = LoginForm(request, data=request.POST or None, initial={"role": request.GET.get("role", "owner")})
    if request.method == "POST" and form.is_valid():
        login(request, form.get_user())
        return redirect(request.GET.get("next") or "dashboard")
    return render(request, "clinic/auth/login.html", {"form": form})


def signup_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = SignUpForm(request.POST or None, initial={"role": request.GET.get("role", "owner")})
    if request.method == "POST" and form.is_valid():
        user = form.save()
        if user.is_clinic_admin:
            services.grant_admin_perms(user)
        login(request, user)
        messages.success(request, f"Welcome, {user.display_name}! Your account is ready.")
        return redirect("dashboard")
    return render(request, "clinic/auth/signup.html", {"form": form})


# ------------------------------------------------------------------ dashboard
@login_required
def dashboard(request):
    user = request.user
    if user.is_clinic_admin:
        return admin_dashboard(request)
    if user.is_clinic_staff:
        return staff_dashboard(request)
    return owner_dashboard(request)


def owner_dashboard(request):
    user = request.user
    now = timezone.now()
    upcoming = [a for a in user.appointments.filter(date__gte=timezone.localdate(), status__in=["pending", "confirmed"]).select_related("pet", "service", "branch")][:5]
    events = user.events.filter(starts_at__gte=now).select_related("pet", "branch")[:5]
    pets = user.pets.all()
    due = Vaccination.objects.filter(pet__owner=user, next_due__isnull=False, next_due__lte=timezone.localdate() + timedelta(days=30)).select_related("pet")
    return render(request, "clinic/owner/dashboard.html", {
        "upcoming": upcoming, "events": events, "pets": pets, "due": due,
        "notifications": user.notifications.all()[:4],
    })


@role_required("staff")
def staff_dashboard(request):
    user = request.user
    today = timezone.localdate()
    base = staff_branch_qs(user, Appointment.objects.select_related("pet", "owner", "service", "branch"))
    todays = base.filter(date=today).exclude(status="cancelled")
    upcoming = base.filter(date__gt=today, status__in=["pending", "confirmed"])[:15]
    recent = staff_branch_qs(user, Checkup.objects.select_related("pet"))[:6]
    kennels = base.filter(service__category="boarding", status__in=["pending", "confirmed"], date__lte=today, end_date__gt=today)
    return render(request, "clinic/staff/dashboard.html", {
        "todays": todays, "upcoming": upcoming, "recent": recent, "kennels": kennels,
    })


@role_required("admin")
def admin_dashboard(request):
    today = timezone.localdate()
    branches = Branch.objects.all()
    rows = []
    for b in branches:
        av = services.branch_availability(b)
        occupied = b.kennel_capacity - av["kennels_free"]
        rows.append({"branch": b, **av, "occupied": occupied,
                     "pct": round(occupied / b.kennel_capacity * 100) if b.kennel_capacity else 0})
    status_counts = dict(Appointment.objects.values_list("status").annotate(n=Count("id")))
    revenue = Appointment.objects.filter(status__in=["confirmed", "completed"]).aggregate(s=Sum("total"))["s"] or 0
    low_stock = BranchStock.objects.filter(quantity__lte=5).select_related("branch", "item").order_by("quantity")[:8]
    promos = Promo.objects.filter(is_active=True, valid_to__gte=today)
    return render(request, "clinic/admin/dashboard.html", {
        "rows": rows, "status_counts": status_counts, "revenue": revenue,
        "owners": User.objects.filter(role="owner").count(), "pets": Pet.objects.count(),
        "low_stock": low_stock, "promos": promos,
        "upcoming": Appointment.objects.filter(date__gte=today, status__in=["pending", "confirmed"]).select_related("pet", "branch", "service")[:10],
    })


# ----------------------------------------------------------------------- pets
@role_required("owner")
def pet_list(request):
    return render(request, "clinic/owner/pet_list.html", {"pets": request.user.pets.all()})


@role_required("owner")
def pet_create(request):
    form = PetForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        pet = form.save(commit=False)
        pet.owner = request.user
        pet.save()
        messages.success(request, f"{pet.name} is registered. Add their vaccination history next.")
        return redirect("pet_detail", pk=pet.pk)
    return render(request, "clinic/owner/pet_form.html", {"form": form, "title": "Register a pet"})


def _own_pet(request, pk):
    return get_object_or_404(Pet, pk=pk, owner=request.user)


@role_required("owner")
def pet_edit(request, pk):
    pet = _own_pet(request, pk)
    form = PetForm(request.POST or None, instance=pet)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{pet.name}'s profile is updated.")
        return redirect("pet_detail", pk=pet.pk)
    return render(request, "clinic/owner/pet_form.html", {"form": form, "title": f"Edit {pet.name}", "pet": pet})


@role_required("owner")
@require_POST
def pet_delete(request, pk):
    pet = _own_pet(request, pk)
    pet.delete()
    messages.success(request, "Pet profile removed.")
    return redirect("pet_list")


@role_required("owner", "staff", "admin")
def pet_detail(request, pk):
    if request.user.is_owner:
        pet = _own_pet(request, pk)
    else:
        pet = get_object_or_404(Pet, pk=pk)
    return render(request, "clinic/owner/pet_detail.html", {
        "pet": pet,
        "vaccinations": pet.vaccinations.all(),
        "checkups": pet.checkups.filter(confirmed=True),
        "next_event": pet.events.filter(starts_at__gte=timezone.now()).first(),
        "is_owner": request.user.is_owner,
    })


@role_required("owner")
def vaccination_add(request, pk):
    pet = _own_pet(request, pk)
    form = VaccinationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        v = form.save(commit=False)
        v.pet = pet
        v.save()
        messages.success(request, "Vaccination recorded.")
        return redirect("pet_detail", pk=pet.pk)
    return render(request, "clinic/owner/pet_form.html", {"form": form, "title": f"Add vaccination for {pet.name}", "pet": pet})


@role_required("owner")
@require_POST
def vaccination_delete(request, pk):
    v = get_object_or_404(Vaccination, pk=pk, pet__owner=request.user)
    pet_pk = v.pet_id
    v.delete()
    return redirect("pet_detail", pk=pet_pk)


# -------------------------------------------------------------------- booking
@role_required("owner")
def book(request):
    if not request.user.pets.exists():
        messages.info(request, "Register a pet first, then you can book.")
        return redirect("pet_create")
    initial = {k: request.GET.get(k) for k in ("branch", "service", "pet") if request.GET.get(k)}
    form = BookingForm(request.user, request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        try:
            appt = services.create_booking(
                request.user, cd["pet"], cd["branch"], cd["service"], cd["date"], cd["time"],
                cd.get("end_date"), cd.get("promo_code"), cd.get("notes", ""),
            )
        except services.BookingError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, f"Booked! {appt.service.name} for {appt.pet.name} on {appt.date:%b %d} at {_fmt_12h(appt.time)}.")
            return redirect("appointments")
    svc = [{"id": s.pk, "name": s.name, "category": s.category, "price": str(s.price), "unit": s.price_unit,
            "boarding": s.is_boarding} for s in Service.objects.filter(is_active=True)]
    return render(request, "clinic/owner/booking_form.html", {"form": form, "services_json": svc})


@role_required("owner")
def appointments(request):
    qs = request.user.appointments.select_related("pet", "service", "branch")
    today = timezone.localdate()
    return render(request, "clinic/owner/appointments.html", {
        "upcoming": qs.filter(date__gte=today).exclude(status__in=["cancelled", "completed"]),
        "past": qs.filter(date__lt=today) | qs.filter(status__in=["cancelled", "completed"]),
    })


@role_required("owner")
@require_POST
def appointment_cancel(request, pk):
    appt = get_object_or_404(Appointment, pk=pk, owner=request.user)
    if appt.status in ("pending", "confirmed") and appt.starts_at > timezone.now():
        appt.status = Appointment.Status.CANCELLED
        appt.save(update_fields=["status"])
        messages.success(request, "Appointment cancelled. The slot is open again.")
    else:
        messages.error(request, "This appointment can no longer be cancelled online.")
    return redirect("appointments")


@role_required("owner", "staff", "admin")
def appointment_ics(request, pk):
    qs = Appointment.objects.all()
    if request.user.is_owner:
        qs = qs.filter(owner=request.user)
    appt = get_object_or_404(qs, pk=pk)
    resp = HttpResponse(appt.ics_text(), content_type="text/calendar; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="appointment-{appt.pk}.ics"'
    return resp


@role_required("owner")
def schedule(request):
    now = timezone.now()
    return render(request, "clinic/owner/schedule.html", {
        "upcoming": request.user.events.filter(starts_at__gte=now).select_related("pet", "branch"),
        "past": request.user.events.filter(starts_at__lt=now).select_related("pet")[:10],
        "appointments": request.user.appointments.filter(date__gte=timezone.localdate(), status__in=["pending", "confirmed"]).select_related("pet", "service", "branch"),
    })


@role_required("owner")
def event_ics(request, pk):
    ev = get_object_or_404(ScheduleEvent, pk=pk, owner=request.user)
    resp = HttpResponse(ev.ics_text(), content_type="text/calendar; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="next-checkup-{ev.pet.name}.ics"'
    return resp


@role_required("owner")
def notifications(request):
    items = list(request.user.notifications.all()[:50])
    request.user.notifications.filter(read=False).update(read=True)
    return render(request, "clinic/owner/notifications.html", {"items": items})


@role_required("owner")
def diet_guide(request, pk):
    pet = _own_pet(request, pk)
    checkup, cards, allergy_words = services.diet_guide_for(pet)
    return render(request, "clinic/owner/diet.html", {"pet": pet, "checkup": checkup, "cards": cards})


# ------------------------------------------------------------------ JSON APIs
@role_required("owner")
@require_GET
def api_slots(request):
    branch_raw = request.GET.get("branch", "").strip()
    service_raw = request.GET.get("service", "").strip()
    date_raw = request.GET.get("date", "").strip()
    if not branch_raw or not service_raw or not date_raw:
        return JsonResponse({"slots": [], "message": "Choose a branch, service and date."})
    try:
        branch = Branch.objects.get(pk=int(branch_raw), is_active=True)
        service = Service.objects.get(pk=int(service_raw), is_active=True)
        day = date.fromisoformat(date_raw)
    except (ValueError, Branch.DoesNotExist, Service.DoesNotExist):
        return JsonResponse({"slots": [], "message": "Choose a branch, service and date."})
    if not branch.is_open_on(day):
        return JsonResponse({"slots": [], "message": f"{branch.name} is closed that day. Hours: {branch.hours_label}."})
    try:
        slots = services.slots_for(branch, service, day)
    except Exception as exc:
        return JsonResponse({"slots": [], "message": f"Could not load slots: {exc}"}, status=500)
    msg = "" if slots else "No bookable times left on that date."
    return JsonResponse({"slots": slots, "message": msg})


@role_required("owner")
@require_GET
def api_quote(request):
    try:
        service = Service.objects.get(pk=request.GET["service"])
    except (KeyError, ValueError, Service.DoesNotExist):
        return JsonResponse({"ok": False})
    try:
        day = date.fromisoformat(request.GET.get("date", ""))
    except ValueError:
        day = None
    try:
        end = date.fromisoformat(request.GET.get("end_date", ""))
    except ValueError:
        end = None
    q = services.quote(service, day, end, request.GET.get("promo", ""))
    return JsonResponse({
        "ok": True, "subtotal": str(q["subtotal"]), "discount": str(q["discount"]), "total": str(q["total"]),
        "nights": q["nights"], "promo_ok": q["promo_ok"], "message": q["message"],
        "promo": q["promo"].code if q["promo"] else "",
    })


# ---------------------------------------------------------------------- staff
@role_required("staff", "admin")
@require_POST
def appointment_status(request, pk, action):
    qs = staff_branch_qs(request.user, Appointment.objects.all())
    appt = get_object_or_404(qs, pk=pk)
    mapping = {"confirm": "confirmed", "cancel": "cancelled", "no-show": "no_show", "complete": "completed"}
    if action not in mapping:
        raise Http404
    appt.status = mapping[action]
    appt.save(update_fields=["status"])
    if action == "cancel":
        services.notify(appt.owner, "Appointment cancelled by the clinic",
                        f"Your {appt.service.name} for {appt.pet.name} on {appt.date:%b %d} was cancelled. Please rebook.", "/book/")
    messages.success(request, f"Appointment marked {appt.get_status_display().lower()}.")
    return redirect(request.POST.get("next") or "dashboard")


@role_required("staff")
def checkup_create(request, appt_pk):
    appt = get_object_or_404(staff_branch_qs(request.user, Appointment.objects.select_related("pet", "service", "branch")), pk=appt_pk)
    existing = Checkup.objects.filter(appointment=appt).first()
    if existing:
        return redirect("checkup_review", pk=existing.pk)
    pet = appt.pet
    form = CheckupForm(request.POST or None, initial={"weight_kg": pet.weight_kg})
    if request.method == "POST" and form.is_valid():
        previous = pet.weight_kg
        checkup = form.save(commit=False)
        checkup.pet, checkup.vet, checkup.appointment, checkup.branch = pet, request.user, appt, appt.branch
        tags = form.cleaned_data["tags"]
        checkup.tags = ",".join(tags)
        rec = services.recommend(pet, tags, weight=checkup.weight_kg, previous_weight=previous)
        checkup.next_checkup_date = rec["next_date"]
        checkup.diet_recommendation = rec["diet_text"]
        checkup.recommendation_reasons = "\n".join(rec["reasons"])
        from .models import DietCategory
        checkup.diet_category = DietCategory.objects.filter(slug=rec["diet_slug"]).first()
        checkup.save()
        return redirect("checkup_review", pk=checkup.pk)
    return render(request, "clinic/staff/checkup_form.html", {"form": form, "appt": appt, "pet": pet})


@role_required("staff")
def checkup_review(request, pk):
    checkup = get_object_or_404(staff_branch_qs(request.user, Checkup.objects.select_related("pet", "branch"), "branch"), pk=pk)
    form = CheckupReviewForm(request.POST or None, instance=checkup)
    if request.method == "POST" and form.is_valid():
        form.save()
        if request.POST.get("action") == "confirm":
            event = services.publish_checkup(checkup)
            messages.success(request, f"Confirmed. {checkup.pet.name}'s next checkup is on the owner's schedule and a reminder will go out 24 hours before.")
            return redirect("dashboard")
        messages.info(request, "Draft saved. Confirm when you are ready.")
        return redirect("checkup_review", pk=checkup.pk)
    return render(request, "clinic/staff/checkup_review.html", {"form": form, "checkup": checkup, "pet": checkup.pet})


@role_required("staff")
@require_GET
def api_recommend(request):
    pet = get_object_or_404(Pet, pk=request.GET.get("pet"))
    tags = [t for t in request.GET.get("tags", "").split(",") if t]
    try:
        from decimal import Decimal
        weight = Decimal(request.GET.get("weight", "")) if request.GET.get("weight") else None
    except Exception:
        weight = None
    rec = services.recommend(pet, tags, weight=weight, previous_weight=pet.weight_kg)
    from .models import DietCategory
    cat = DietCategory.objects.filter(slug=rec["diet_slug"]).first()
    return JsonResponse({
        "next_date": rec["next_date"].isoformat(), "next_date_label": rec["next_date"].strftime("%a, %b %d, %Y"),
        "diet": cat.name if cat else rec["diet_slug"], "diet_text": rec["diet_text"], "reasons": rec["reasons"],
    })