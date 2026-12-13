from datetime import date, datetime, timedelta
from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone

from .calendar_utils import CalendarMixin

CHECKUP_TAGS = [
    ("puppy_booster", "Puppy / kitten booster schedule"),
    ("dental", "Dental follow-up"),
    ("overweight", "Weight management"),
    ("food_allergy", "Food allergy"),
    ("kidney", "Kidney / renal concern"),
    ("skin", "Skin or coat condition"),
    ("senior", "Senior wellness"),
    ("healthy", "Healthy - routine wellness"),
]
TAG_LABELS = dict(CHECKUP_TAGS)

ACTIVE_STATUSES = ("pending", "confirmed")


class User(AbstractUser):
    class Role(models.TextChoices):
        OWNER = "owner", "Pet Owner"
        STAFF = "staff", "Veterinarian / Groomer"
        ADMIN = "admin", "Clinic Admin"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.OWNER)
    phone = models.CharField(max_length=30, blank=True)
    branch = models.ForeignKey("Branch", null=True, blank=True, on_delete=models.SET_NULL, related_name="staff")
    staff_title = models.CharField(max_length=60, blank=True, help_text="e.g. Veterinarian, Groomer")

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
        if self.role == self.Role.ADMIN:
            self.is_staff = True
        super().save(*args, **kwargs)

    @property
    def is_owner(self):
        return self.role == self.Role.OWNER

    @property
    def is_clinic_staff(self):
        return self.role == self.Role.STAFF

    @property
    def is_clinic_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def display_name(self):
        return self.get_full_name() or self.username


class Branch(models.Model):
    name = models.CharField(max_length=100)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=80)
    phone = models.CharField(max_length=40)
    email = models.EmailField(blank=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    opens = models.TimeField(default="08:00")
    closes = models.TimeField(default="18:00")
    open_weekdays = models.CharField(
        max_length=20, default="0,1,2,3,4,5",
        help_text="Comma-separated weekday numbers, Monday=0 ... Sunday=6",
    )
    vet_rooms = models.PositiveSmallIntegerField(default=2, help_text="Consultations/vaccinations per time slot")
    grooming_stations = models.PositiveSmallIntegerField(default=3, help_text="Grooming bookings per hourly slot")
    kennel_capacity = models.PositiveSmallIntegerField(default=12, help_text="Boarding kennels per night")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "branches"

    def __str__(self):
        return self.name

    @property
    def open_days(self):
        return [int(x) for x in self.open_weekdays.split(",") if x.strip().isdigit()]

    def is_open_on(self, day):
        return day.weekday() in self.open_days

    @property
    def hours_label(self):
        names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        days = self.open_days
        if not days:
            return "Closed"
        if days == list(range(days[0], days[-1] + 1)) and len(days) > 1:
            span = f"{names[days[0]]}-{names[days[-1]]}"
        else:
            span = ", ".join(names[d] for d in days if 0 <= d < 7)
        opens_str = self.opens.strftime("%I:%M %p").lstrip("0")
        closes_str = self.closes.strftime("%I:%M %p").lstrip("0")
        return f"{span} {opens_str} - {closes_str}"


class Service(models.Model):
    class Category(models.TextChoices):
        CONSULT = "consultation", "Veterinary consultation"
        VACCINE = "vaccination", "Vaccination"
        GROOMING = "grooming", "Grooming package"
        BOARDING = "boarding", "Boarding / kennel"

    category = models.CharField(max_length=20, choices=Category.choices)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=9, decimal_places=2)
    price_unit = models.CharField(max_length=20, default="per visit", help_text="per visit / per night / per session")
    duration_minutes = models.PositiveSmallIntegerField(default=30)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["category", "price"]

    def __str__(self):
        return f"{self.name} ({self.get_category_display()})"

    @property
    def resource(self):
        return {"boarding": "kennel", "grooming": "grooming"}.get(self.category, "vet")

    @property
    def is_boarding(self):
        return self.category == self.Category.BOARDING


class Promo(models.Model):
    code = models.CharField(max_length=30, unique=True)
    description = models.CharField(max_length=200)
    percent_off = models.PositiveSmallIntegerField(default=0, help_text="0-100")
    amount_off = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    applies_to = models.CharField(
        max_length=20, blank=True, choices=Service.Category.choices,
        help_text="Leave blank to apply to every service",
    )
    valid_from = models.DateField(default=date.today)
    valid_to = models.DateField()
    max_uses = models.PositiveIntegerField(default=0, help_text="0 = unlimited")
    times_used = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.code

    @property
    def headline(self):
        if self.percent_off:
            return f"{self.percent_off}% off"
        return f"{self.amount_off:.0f} off"

    def validate_for(self, service, today=None):
        """Return (ok, message)."""
        today = today or timezone.localdate()
        if not self.is_active:
            return False, "This promo code is no longer active."
        if not (self.valid_from <= today <= self.valid_to):
            return False, "This promo code is outside its valid dates."
        if self.max_uses and self.times_used >= self.max_uses:
            return False, "This promo code has reached its usage limit."
        if self.applies_to and service.category != self.applies_to:
            return False, f"This code only applies to {self.get_applies_to_display().lower()} services."
        return True, "Promo applied."

    def discount_for(self, amount):
        if self.percent_off:
            return (amount * Decimal(self.percent_off) / Decimal(100)).quantize(Decimal("0.01"))
        return min(Decimal(self.amount_off), amount)


class Pet(models.Model):
    class Species(models.TextChoices):
        DOG = "dog", "Dog"
        CAT = "cat", "Cat"
        RABBIT = "rabbit", "Rabbit"
        BIRD = "bird", "Bird"
        OTHER = "other", "Other"

    class Sex(models.TextChoices):
        MALE = "male", "Male"
        FEMALE = "female", "Female"

    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="pets")
    name = models.CharField(max_length=60)
    species = models.CharField(max_length=10, choices=Species.choices, default=Species.DOG)
    breed = models.CharField(max_length=80, blank=True)
    sex = models.CharField(max_length=10, choices=Sex.choices)
    neutered = models.BooleanField(default=False, verbose_name="Neutered / spayed")
    birthdate = models.DateField(null=True, blank=True)
    approx_age_months = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Use only if the birthdate is unknown")
    weight_kg = models.DecimalField(max_digits=5, decimal_places=2)
    allergies = models.TextField(blank=True, help_text="Food, drug or environmental allergies")
    conditions = models.TextField(blank=True, help_text="Existing medical conditions")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.get_species_display()})"

    @property
    def age_months(self):
        if self.birthdate:
            today = date.today()
            months = (today.year - self.birthdate.year) * 12 + today.month - self.birthdate.month
            if today.day < self.birthdate.day:
                months -= 1
            return max(months, 0)
        return self.approx_age_months

    @property
    def age_label(self):
        m = self.age_months
        if m is None:
            return "Age unknown"
        if m < 12:
            return f"{m} month{'s' if m != 1 else ''}"
        y, rem = divmod(m, 12)
        return f"{y} yr" + (f" {rem} mo" if rem else "")

    @property
    def latest_checkup(self):
        return self.checkups.filter(confirmed=True).order_by("-created_at").first()


class Vaccination(models.Model):
    pet = models.ForeignKey(Pet, on_delete=models.CASCADE, related_name="vaccinations")
    vaccine_name = models.CharField(max_length=100)
    date_given = models.DateField()
    next_due = models.DateField(null=True, blank=True)
    administered_by = models.CharField(max_length=100, blank=True)
    notes = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-date_given"]

    def __str__(self):
        return f"{self.vaccine_name} - {self.pet.name}"

    @property
    def is_overdue(self):
        return bool(self.next_due and self.next_due < date.today())


class Appointment(CalendarMixin, models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        NO_SHOW = "no_show", "No-show"

    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="appointments")
    pet = models.ForeignKey(Pet, on_delete=models.CASCADE, related_name="appointments")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="appointments")
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="appointments")
    date = models.DateField()
    time = models.TimeField()
    end_date = models.DateField(null=True, blank=True, help_text="Boarding check-out date")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    promo = models.ForeignKey(Promo, null=True, blank=True, on_delete=models.SET_NULL)
    subtotal = models.DecimalField(max_digits=9, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=9, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=9, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "time"]
        indexes = [models.Index(fields=["branch", "date", "time"])]

    def __str__(self):
        return f"{self.pet.name} - {self.service.name} on {self.date}"

    @property
    def nights(self):
        if self.end_date:
            return (self.end_date - self.date).days
        return 0

    @property
    def starts_at(self):
        return timezone.make_aware(datetime.combine(self.date, self.time))

    @property
    def is_active(self):
        return self.status in ACTIVE_STATUSES

    def calendar_fields(self):
        start = self.starts_at
        if self.end_date:
            end = timezone.make_aware(datetime.combine(self.end_date, self.time))
        else:
            end = start + timedelta(minutes=self.service.duration_minutes or 30)
        return {
            "uid": f"appt-{self.pk}@pawhaven.local",
            "title": f"{self.service.name} - {self.pet.name}",
            "start": start,
            "end": end,
            "details": f"{self.service.name} for {self.pet.name} at {self.branch.name}.",
            "location": f"{self.branch.name}, {self.branch.address}, {self.branch.city}",
        }


class DietCategory(models.Model):
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=80)
    description = models.TextField(blank=True)
    guidance = models.TextField(blank=True, help_text="Feeding guidance shown to the owner")

    class Meta:
        verbose_name_plural = "diet categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class DietItem(models.Model):
    category = models.ForeignKey(DietCategory, on_delete=models.CASCADE, related_name="items")
    name = models.CharField(max_length=120)
    brand = models.CharField(max_length=80)
    species = models.CharField(max_length=10, choices=[("all", "All")] + Pet.Species.choices, default="dog")
    description = models.CharField(max_length=250, blank=True)
    allergens = models.CharField(max_length=200, blank=True, help_text="Comma-separated main proteins/allergens, e.g. chicken, wheat")

    class Meta:
        ordering = ["category", "name"]

    def __str__(self):
        return f"{self.brand} {self.name}"


class BranchStock(models.Model):
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="stock")
    item = models.ForeignKey(DietItem, on_delete=models.CASCADE, related_name="stock")
    price = models.DecimalField(max_digits=9, decimal_places=2)
    quantity = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("branch", "item")

    def __str__(self):
        return f"{self.item} @ {self.branch} ({self.quantity})"

    @property
    def level(self):
        if self.quantity == 0:
            return "out"
        return "low" if self.quantity <= 5 else "in"


class PurchaseOption(models.Model):
    class Kind(models.TextChoices):
        LOCAL = "local", "Local store"
        ONLINE = "online", "Online"

    item = models.ForeignKey(DietItem, on_delete=models.CASCADE, related_name="purchase_options")
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    url = models.URLField(blank=True)
    address = models.CharField(max_length=200, blank=True)
    verified = models.BooleanField(default=False, help_text="Verified by clinic staff")

    def __str__(self):
        return f"{self.name} - {self.item}"


class Checkup(models.Model):
    appointment = models.OneToOneField(Appointment, null=True, blank=True, on_delete=models.SET_NULL, related_name="checkup")
    pet = models.ForeignKey(Pet, on_delete=models.CASCADE, related_name="checkups")
    vet = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="checkups_done")
    branch = models.ForeignKey(Branch, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    weight_kg = models.DecimalField(max_digits=5, decimal_places=2)
    temperature_c = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    heart_rate = models.PositiveSmallIntegerField(null=True, blank=True, help_text="beats per minute")
    respiratory_rate = models.PositiveSmallIntegerField(null=True, blank=True, help_text="breaths per minute")
    body_condition = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Body condition score 1-9")
    clinical_findings = models.TextField()
    diagnosis = models.TextField(blank=True)
    tags = models.CharField(max_length=200, blank=True, help_text="Comma-separated checkup tags")

    diet_category = models.ForeignKey(DietCategory, null=True, blank=True, on_delete=models.SET_NULL)
    diet_recommendation = models.TextField(blank=True)
    next_checkup_date = models.DateField(null=True, blank=True)
    recommendation_reasons = models.TextField(blank=True)

    confirmed = models.BooleanField(default=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Checkup {self.pet.name} {self.created_at:%Y-%m-%d}"

    @property
    def tag_list(self):
        return [t for t in self.tags.split(",") if t]

    @property
    def tag_labels(self):
        return [TAG_LABELS.get(t, t) for t in self.tag_list]

    @property
    def reasons(self):
        return [r for r in self.recommendation_reasons.split("\n") if r.strip()]


class ScheduleEvent(CalendarMixin, models.Model):
    """The owner's in-app schedule entry for a vet-confirmed next checkup."""
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="events")
    pet = models.ForeignKey(Pet, on_delete=models.CASCADE, related_name="events")
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL)
    source_checkup = models.OneToOneField(Checkup, null=True, blank=True, on_delete=models.CASCADE, related_name="schedule_event")
    title = models.CharField(max_length=150)
    starts_at = models.DateTimeField()
    notes = models.TextField(blank=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["starts_at"]

    def __str__(self):
        return f"{self.title} ({self.starts_at:%Y-%m-%d})"

    def calendar_fields(self):
        loc = f"{self.branch.name}, {self.branch.address}, {self.branch.city}" if self.branch else ""
        return {
            "uid": f"event-{self.pk}@pawhaven.local",
            "title": self.title,
            "start": self.starts_at,
            "end": self.starts_at + timedelta(minutes=30),
            "details": self.notes,
            "location": loc,
        }


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=150)
    message = models.TextField()
    link = models.CharField(max_length=200, blank=True)
    read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user.username}: {self.title}"
