"""Seed demo data: branches, services, promos, diet items, stock, users, pets."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from clinic.models import (Appointment, Branch, BranchStock, Checkup, DietCategory, DietItem, Pet,
                           Promo, PurchaseOption, ScheduleEvent, Service, User, Vaccination)
from clinic.services import DIET_TEXT, grant_admin_perms, publish_checkup, recommend


class Command(BaseCommand):
    help = "Create demo data (safe to re-run)."

    @transaction.atomic
    def handle(self, *args, **opts):
        today = timezone.localdate()

        branches = {}
        for name, addr, city, phone, lat, lng, vet, groom, kennel, days in [
            ("PawHaven Naga Main", "Magsaysay Ave, Triangulo", "Naga City", "(054) 473-1100", 13.6218, 123.1948, 3, 3, 14, "0,1,2,3,4,5"),
            ("PawHaven Legazpi", "Rizal St, Barangay 1", "Legazpi City", "(052) 481-2200", 13.1391, 123.7438, 2, 2, 10, "0,1,2,3,4,5,6"),
            ("PawHaven Iriga", "Cabanbanan Rd, San Roque", "Iriga City", "(054) 299-3300", 13.4222, 123.4111, 2, 2, 8, "0,1,2,3,4"),
        ]:
            b, _ = Branch.objects.update_or_create(name=name, defaults=dict(
                address=addr, city=city, phone=phone, email=f"{city.split()[0].lower()}@pawhaven.local",
                latitude=lat, longitude=lng, opens=time(8, 0), closes=time(18, 0), open_weekdays=days,
                vet_rooms=vet, grooming_stations=groom, kennel_capacity=kennel))
            branches[city] = b
        naga, legazpi, iriga = branches["Naga City"], branches["Legazpi City"], branches["Iriga City"]

        S = Service.Category
        svc = {}
        for key, cat, name, desc, price, unit, mins in [
            ("consult", S.CONSULT, "General Consultation", "Full nose-to-tail exam with a licensed veterinarian.", 450, "per visit", 30),
            ("dental", S.CONSULT, "Dental Check & Scaling Review", "Oral exam and a plan for cleaning or home care.", 700, "per visit", 30),
            ("rabies", S.VACCINE, "Rabies Vaccine", "Annual rabies vaccination with certificate.", 350, "per dose", 30),
            ("dhpp", S.VACCINE, "5-in-1 Booster (DHPPi)", "Core puppy/adult booster for dogs.", 650, "per dose", 30),
            ("fvrcp", S.VACCINE, "Feline 4-in-1 (FVRCP)", "Core vaccine for cats.", 700, "per dose", 30),
            ("bath", S.GROOMING, "Bath & Blow Dry", "Gentle shampoo, towel and blow dry, ear clean.", 400, "per session", 60),
            ("full", S.GROOMING, "Full Groom", "Bath, haircut, nail trim, ear and teeth cleaning.", 850, "per session", 60),
            ("spa", S.GROOMING, "Spa Package", "Full groom plus medicated or oatmeal soak and paw balm.", 1200, "per session", 60),
            ("kennel_s", S.BOARDING, "Boarding - Standard Kennel", "Daily walks, 2 meals, vet on call.", 500, "per night", 0),
            ("kennel_d", S.BOARDING, "Boarding - Deluxe Suite", "Larger air-conditioned suite with webcam updates.", 850, "per night", 0),
        ]:
            s, _ = Service.objects.update_or_create(name=name, defaults=dict(category=cat, description=desc, price=price, price_unit=unit, duration_minutes=mins))
            svc[key] = s

        Promo.objects.update_or_create(code="PAWSITIVE10", defaults=dict(
            description="10% off any vaccination this season", percent_off=10, applies_to="vaccination",
            valid_from=today - timedelta(days=5), valid_to=today + timedelta(days=90)))
        Promo.objects.update_or_create(code="FIRSTGROOM", defaults=dict(
            description="100 off your first grooming package", amount_off=100, applies_to="grooming",
            valid_from=today - timedelta(days=5), valid_to=today + timedelta(days=60)))
        Promo.objects.update_or_create(code="STAYMORE", defaults=dict(
            description="15% off boarding stays", percent_off=15, applies_to="boarding",
            valid_from=today - timedelta(days=5), valid_to=today + timedelta(days=120), max_uses=100))

        cats = {}
        guidance = {
            "growth": ("Growth (Puppy / Kitten)", "High-protein, DHA-enriched formulas for developing pets."),
            "dental": ("Dental Care", "Kibble designed to reduce plaque and tartar."),
            "weight": ("Weight Management", "Lower calorie, high fibre for safe weight loss."),
            "hypoallergenic": ("Hypoallergenic / Novel Protein", "For suspected or confirmed food allergies."),
            "renal": ("Kidney Support", "Restricted phosphorus and protein for kidney health."),
            "senior": ("Senior Wellness", "Joint-support and easy-to-digest formulas."),
            "adult": ("Adult Maintenance", "Complete and balanced everyday nutrition."),
        }
        for slug, (name, desc) in guidance.items():
            cats[slug], _ = DietCategory.objects.update_or_create(slug=slug, defaults=dict(name=name, description=desc, guidance=DIET_TEXT[slug]))

        items = [
            ("growth", "Puppy Chicken & Rice", "VetPlus", "dog", "chicken, rice"),
            ("growth", "Kitten Salmon Formula", "VetPlus", "cat", "fish"),
            ("dental", "Dental Defense Adult", "PetCare Rx", "dog", "chicken, wheat"),
            ("dental", "Dental Defense Feline", "PetCare Rx", "cat", "chicken"),
            ("weight", "Light Control Dog", "PetCare Rx", "dog", "chicken, rice"),
            ("weight", "Light Control Cat", "PetCare Rx", "cat", "chicken"),
            ("hypoallergenic", "Hydrolysed Protein Dog", "DermaVet", "dog", "soy hydrolysate"),
            ("hypoallergenic", "Duck & Potato Novel Protein", "DermaVet", "dog", "duck, potato"),
            ("hypoallergenic", "Hydrolysed Protein Cat", "DermaVet", "cat", "soy hydrolysate"),
            ("renal", "Renal Support Dog", "NephroCare", "dog", "chicken, rice"),
            ("renal", "Renal Support Cat", "NephroCare", "cat", "chicken, fish"),
            ("senior", "Senior 7+ Joint Care", "VetPlus", "dog", "chicken, rice"),
            ("senior", "Senior 7+ Feline", "VetPlus", "cat", "chicken, fish"),
            ("adult", "Adult Lamb & Rice", "VetPlus", "dog", "lamb, rice"),
            ("adult", "Adult Indoor Cat", "VetPlus", "cat", "chicken"),
        ]
        stock_levels = [(naga, 1.0), (legazpi, 1.07), (iriga, 1.12)]
        for i, (slug, name, brand, species, allergens) in enumerate(items):
            item, _ = DietItem.objects.update_or_create(category=cats[slug], name=name, defaults=dict(
                brand=brand, species=species, allergens=allergens, description=f"{cats[slug].name} diet for {species}s"))
            base = Decimal(850 + (i * 37) % 900)
            for j, (b, mult) in enumerate(stock_levels):
                qty = [14, 6, 0, 3, 22, 9][(i + j) % 6]
                BranchStock.objects.update_or_create(branch=b, item=item, defaults=dict(price=(base * Decimal(str(mult))).quantize(Decimal("1")), quantity=qty))
            PurchaseOption.objects.get_or_create(item=item, name="Naga Pet Supply Co.", defaults=dict(
                kind="local", address="Panganiban Drive, Naga City", verified=True))
            PurchaseOption.objects.get_or_create(item=item, name="Shopee - Official Brand Store", defaults=dict(
                kind="online", url="https://shopee.ph", verified=True))
            PurchaseOption.objects.get_or_create(item=item, name="Lazada Pet Mall", defaults=dict(
                kind="online", url="https://www.lazada.com.ph", verified=False))

        def user(username, pw, **kw):
            u, created = User.objects.get_or_create(username=username, defaults=kw)
            if created:
                u.set_password(pw)
                u.save()
            return u

        admin = user("clinicadmin", "admin12345", role="admin", first_name="Amelia", last_name="Reyes", email="admin@pawhaven.local")
        grant_admin_perms(admin)
        vet = user("drvet", "vet12345", role="staff", first_name="Marco", last_name="Dela Cruz", email="vet@pawhaven.local",
                   branch=naga, staff_title="Veterinarian")
        user("groomer", "groom12345", role="staff", first_name="Lia", last_name="Santos", email="groomer@pawhaven.local",
             branch=naga, staff_title="Groomer")
        owner = user("owner", "owner12345", role="owner", first_name="Jessa", last_name="Villanueva", email="owner@pawhaven.local", phone="0917 555 0142")

        biscuit, _ = Pet.objects.get_or_create(owner=owner, name="Biscuit", defaults=dict(
            species="dog", breed="Shih Tzu", sex="male", neutered=True, birthdate=today - timedelta(days=365 * 4 + 40),
            weight_kg=Decimal("9.4"), allergies="chicken", conditions="mild dental tartar"))
        mochi, _ = Pet.objects.get_or_create(owner=owner, name="Mochi", defaults=dict(
            species="cat", breed="Puspin (domestic shorthair)", sex="female", neutered=False, birthdate=today - timedelta(days=75),
            weight_kg=Decimal("1.1"), allergies="", conditions=""))
        for pet, name, given, due in [
            (biscuit, "Rabies", today - timedelta(days=340), today + timedelta(days=25)),
            (biscuit, "5-in-1 (DHPPi)", today - timedelta(days=380), today - timedelta(days=15)),
            (mochi, "FVRCP dose 1", today - timedelta(days=21), today + timedelta(days=7)),
        ]:
            Vaccination.objects.get_or_create(pet=pet, vaccine_name=name, defaults=dict(date_given=given, next_due=due, administered_by="PawHaven Naga Main"))

        # A past confirmed checkup so the diet guide and schedule have real content
        if not Checkup.objects.filter(pet=biscuit).exists():
            past = Appointment.objects.create(
                owner=owner, pet=biscuit, branch=naga, service=svc["dental"], date=today - timedelta(days=3), time=time(10, 0),
                status="completed", subtotal=700, total=700)
            rec = recommend(biscuit, ["dental", "food_allergy"], weight=Decimal("9.9"), previous_weight=biscuit.weight_kg)
            c = Checkup.objects.create(
                pet=biscuit, vet=vet, branch=naga, appointment=past, weight_kg=Decimal("9.9"), temperature_c=Decimal("38.5"),
                heart_rate=110, respiratory_rate=24, body_condition=6,
                clinical_findings="Grade 2 tartar on upper premolars. Mild skin redness near paws. Lungs and heart clear.",
                diagnosis="Dental tartar; suspected chicken allergy.", tags="dental,food_allergy",
                next_checkup_date=today + timedelta(days=1), diet_category=cats[rec["diet_slug"]],
                diet_recommendation=rec["diet_text"], recommendation_reasons="\n".join(rec["reasons"]))
            ev = publish_checkup(c)
            # Put the event ~20 hours out so `send_reminders` has something to send in the demo
            ScheduleEvent.objects.filter(pk=ev.pk).update(starts_at=timezone.now() + timedelta(hours=20), reminder_sent_at=None)

        # A boarding booking and a grooming booking to make capacity numbers move
        for svc_key, offset, t in [("full", 1, time(9, 0)), ("kennel_s", 1, time(9, 0))]:
            if not Appointment.objects.filter(owner=owner, service=svc[svc_key], date=today + timedelta(days=offset)).exists():
                s = svc[svc_key]
                Appointment.objects.create(
                    owner=owner, pet=biscuit, branch=naga, service=s, date=today + timedelta(days=offset), time=t,
                    end_date=today + timedelta(days=offset + 3) if s.is_boarding else None,
                    status="confirmed", subtotal=s.price, total=s.price)

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write("Logins: owner/owner12345 | drvet/vet12345 | groomer/groom12345 | clinicadmin/admin12345")
