from datetime import timedelta
from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import services
from .models import Appointment, Branch, Checkup, Notification, Pet, ScheduleEvent, Service, User


class ClinicFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.owner = User.objects.get(username="owner")
        cls.vet = User.objects.get(username="drvet")
        cls.naga = Branch.objects.get(city="Naga City")

    def _future_open_day(self, branch, days=3):
        d = timezone.localdate() + timedelta(days=days)
        while not branch.is_open_on(d):
            d += timedelta(days=1)
        return d

    def test_public_pages_render(self):
        for name in ("landing", "branches", "login", "signup", "api_branches"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_role_mismatch_login_blocked(self):
        r = self.client.post(reverse("login"), {"username": "owner", "password": "owner12345", "role": "staff"})
        self.assertContains(r, "registered as Pet Owner")
        r = self.client.post(reverse("login"), {"username": "owner", "password": "owner12345", "role": "owner"})
        self.assertRedirects(r, reverse("dashboard"))

    def test_staff_signup_requires_code(self):
        data = dict(username="newvet", first_name="N", last_name="V", email="n@v.com", phone="1", role="staff",
                    branch=self.naga.pk, password1="Str0ng-pass-99", password2="Str0ng-pass-99", access_code="wrong")
        self.assertContains(self.client.post(reverse("signup"), data), "not valid")
        data["access_code"] = "PAWSTAFF2026"
        self.assertEqual(self.client.post(reverse("signup"), data).status_code, 302)
        self.assertEqual(User.objects.get(username="newvet").role, "staff")

    def test_owner_cannot_open_staff_pages(self):
        self.client.login(username="owner", password="owner12345")
        appt = Appointment.objects.first()
        self.assertEqual(self.client.get(reverse("checkup_create", args=[appt.pk])).status_code, 403)

    def test_all_dashboards(self):
        for user, pw in (("owner", "owner12345"), ("drvet", "vet12345"), ("clinicadmin", "admin12345")):
            self.client.login(username=user, password=pw)
            r = self.client.get(reverse("dashboard"))
            self.assertEqual(r.status_code, 200, user)
            self.client.logout()

    def test_owner_pages(self):
        self.client.login(username="owner", password="owner12345")
        pet = self.owner.pets.get(name="Biscuit")
        for url in (reverse("pet_list"), reverse("pet_create"), reverse("pet_detail", args=[pet.pk]),
                    reverse("diet_guide", args=[pet.pk]), reverse("book"), reverse("appointments"),
                    reverse("schedule"), reverse("notifications")):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_pet_registration_validation(self):
        self.client.login(username="owner", password="owner12345")
        r = self.client.post(reverse("pet_create"), {"name": "Pip", "species": "cat", "sex": "male", "weight_kg": "4.2"})
        self.assertContains(r, "birthdate")
        r = self.client.post(reverse("pet_create"), {"name": "Pip", "species": "cat", "sex": "male", "weight_kg": "4.2", "approx_age_months": 8})
        self.assertEqual(r.status_code, 302)

    def test_grooming_slot_cannot_be_overbooked(self):
        svc = Service.objects.get(name="Bath & Blow Dry")
        branch = Branch.objects.get(city="Iriga City")  # 2 grooming stations
        day = self._future_open_day(branch)
        t = branch.opens
        pets = [self.owner.pets.first()]
        for i in range(2):
            p = Pet.objects.create(owner=self.owner, name=f"Dog{i}", species="dog", sex="male", weight_kg=5, approx_age_months=30)
            services.create_booking(self.owner, p, branch, svc, day, t)
        extra = Pet.objects.create(owner=self.owner, name="Late", species="dog", sex="male", weight_kg=5, approx_age_months=30)
        with self.assertRaises(services.BookingError):
            services.create_booking(self.owner, extra, branch, svc, day, t)
        slots = {s["value"]: s["remaining"] for s in services.slots_for(branch, svc, day)}
        self.assertEqual(slots[t.strftime("%H:%M")], 0)

    def test_kennel_capacity_enforced_across_nights(self):
        svc = Service.objects.get(name="Boarding - Standard Kennel")
        branch = Branch.objects.get(city="Iriga City")
        branch.kennel_capacity = 1
        branch.save()
        day = self._future_open_day(branch, 5)
        p1 = Pet.objects.create(owner=self.owner, name="A", species="dog", sex="male", weight_kg=5, approx_age_months=30)
        p2 = Pet.objects.create(owner=self.owner, name="B", species="dog", sex="male", weight_kg=5, approx_age_months=30)
        services.create_booking(self.owner, p1, branch, svc, day, branch.opens, day + timedelta(days=3))
        with self.assertRaises(services.BookingError):  # overlaps nights 2-3
            services.create_booking(self.owner, p2, branch, svc, day + timedelta(days=2), branch.opens, day + timedelta(days=4))
        # check-in on the check-out day is fine (kennel is free that night)
        services.create_booking(self.owner, p2, branch, svc, day + timedelta(days=3), branch.opens, day + timedelta(days=4))

    def test_promo_applies_and_counts(self):
        svc = Service.objects.get(name="Rabies Vaccine")
        branch = self.naga
        day = self._future_open_day(branch, 6)
        pet = self.owner.pets.get(name="Mochi")
        a = services.create_booking(self.owner, pet, branch, svc, day, branch.opens, promo_code="pawsitive10")
        self.assertEqual(str(a.discount), "35.00")
        self.assertEqual(str(a.total), "315.00")
        with self.assertRaises(services.BookingError):  # grooming-only code on a vaccine
            services.create_booking(self.owner, pet, branch, svc, day, branch.closes.replace(hour=16, minute=0), promo_code="FIRSTGROOM")

    def test_booking_view_end_to_end(self):
        self.client.login(username="owner", password="owner12345")
        branch = self.naga
        day = self._future_open_day(branch, 4)
        pet = self.owner.pets.get(name="Biscuit")
        svc = Service.objects.get(name="General Consultation")
        r = self.client.post(reverse("book"), {"branch": branch.pk, "service": svc.pk, "pet": pet.pk,
                                               "date": day.isoformat(), "time": "10:30", "promo_code": "", "notes": ""})
        self.assertRedirects(r, reverse("appointments"))
        self.assertTrue(Appointment.objects.filter(pet=pet, date=day, service=svc).exists())
        j = self.client.get(reverse("api_slots"), {"branch": branch.pk, "service": svc.pk, "date": day.isoformat()}).json()
        self.assertTrue(any(s["value"] == "10:30" and s["remaining"] == branch.vet_rooms - 1 for s in j["slots"]))

    def test_checkup_flow_recommendation_schedule_ics(self):
        pet = self.owner.pets.get(name="Mochi")  # ~2.5 month old kitten
        day = self._future_open_day(self.naga, 2)
        svc = Service.objects.get(name="Feline 4-in-1 (FVRCP)")
        appt = services.create_booking(self.owner, pet, self.naga, svc, day, self.naga.opens)
        self.client.login(username="drvet", password="vet12345")
        r = self.client.post(reverse("checkup_create", args=[appt.pk]), {
            "weight_kg": "1.3", "temperature_c": "38.6", "heart_rate": 180, "respiratory_rate": 30, "body_condition": 5,
            "clinical_findings": "Bright, alert, clear eyes.", "diagnosis": "Healthy kitten", "tags": ["puppy_booster"]})
        checkup = Checkup.objects.get(appointment=appt)
        self.assertRedirects(r, reverse("checkup_review", args=[checkup.pk]))
        self.assertEqual(checkup.next_checkup_date, timezone.localdate() + timedelta(days=21))
        self.assertEqual(checkup.diet_category.slug, "growth")
        # vet adjusts the date then confirms in one click
        new_date = timezone.localdate() + timedelta(days=24)
        mail.outbox.clear()
        r = self.client.post(reverse("checkup_review", args=[checkup.pk]), {
            "next_checkup_date": new_date.isoformat(), "diet_category": checkup.diet_category_id,
            "diet_recommendation": checkup.diet_recommendation, "action": "confirm"})
        self.assertEqual(r.status_code, 302)
        checkup.refresh_from_db(); pet.refresh_from_db(); appt.refresh_from_db()
        self.assertTrue(checkup.confirmed)
        self.assertEqual(str(pet.weight_kg), "1.30")
        self.assertEqual(appt.status, "completed")
        ev = ScheduleEvent.objects.get(source_checkup=checkup)
        self.assertEqual(timezone.localtime(ev.starts_at).date() >= new_date, True)
        self.assertTrue(any("Checkup summary" in m.subject for m in mail.outbox))
        # owner downloads .ics and sees google link
        self.client.logout(); self.client.login(username="owner", password="owner12345")
        ics = self.client.get(reverse("event_ics", args=[ev.pk]))
        self.assertEqual(ics["Content-Type"].split(";")[0], "text/calendar")
        body = ics.content.decode()
        self.assertIn("BEGIN:VEVENT", body); self.assertIn("TRIGGER:-P1D", body)
        self.assertIn("calendar.google.com/calendar/render", ev.google_url)
        self.assertEqual(self.client.get(reverse("diet_guide", args=[pet.pk])).status_code, 200)

    def test_reminder_command(self):
        ev = ScheduleEvent.objects.filter(pet__name="Biscuit").first()  # seeded ~20h out
        self.assertIsNone(ev.reminder_sent_at)
        mail.outbox.clear()
        out = StringIO()
        call_command("send_reminders", stdout=out)
        ev.refresh_from_db()
        self.assertIsNotNone(ev.reminder_sent_at)
        self.assertTrue(Notification.objects.filter(user=self.owner, title__startswith="Reminder").exists())
        self.assertTrue(any("tomorrow" in m.subject for m in mail.outbox))
        n = Notification.objects.filter(title__startswith="Reminder").count()
        call_command("send_reminders", stdout=StringIO())  # idempotent
        self.assertEqual(Notification.objects.filter(title__startswith="Reminder").count(), n)

    def test_allergy_flagging_in_diet_guide(self):
        biscuit = self.owner.pets.get(name="Biscuit")  # chicken allergy, hypoallergenic/dental diet
        checkup, cards, _ = services.diet_guide_for(biscuit)
        self.assertTrue(cards)
        flagged = [c for c in cards if c["conflicts"]]
        for c in flagged:
            self.assertIn("chicken", c["item"].allergens)
        self.assertFalse(cards[0]["conflicts"] and not all(c["conflicts"] for c in cards))

    def test_recommend_rules(self):
        biscuit = self.owner.pets.get(name="Biscuit")
        r = services.recommend(biscuit, ["overweight"])
        self.assertEqual(r["diet_slug"], "weight")
        r = services.recommend(biscuit, ["healthy"])
        self.assertEqual(r["next_date"], timezone.localdate() + timedelta(days=365))
