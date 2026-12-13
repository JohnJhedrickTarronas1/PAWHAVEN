from datetime import date

from django import forms
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import CHECKUP_TAGS, Branch, Checkup, DietCategory, Pet, Service, User, Vaccination

ROLE_CHOICES = [(User.Role.OWNER, "Pet Owner"), (User.Role.STAFF, "Vet / Groomer"), (User.Role.ADMIN, "Clinic Admin")]


class StyledMixin:
    """Add Bootstrap classes to every widget."""

    def _style(self):
        for f in self.fields.values():
            w = f.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs["class"] = "form-check-input"
            elif isinstance(w, forms.CheckboxSelectMultiple):
                pass
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                w.attrs["class"] = "form-select"
            elif isinstance(w, forms.RadioSelect):
                pass
            else:
                w.attrs["class"] = "form-control"


class LoginForm(StyledMixin, AuthenticationForm):
    role = forms.ChoiceField(choices=ROLE_CHOICES, initial=User.Role.OWNER, widget=forms.RadioSelect)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        chosen = self.cleaned_data.get("role")
        if chosen and user.role != chosen:
            raise forms.ValidationError(
                f"This account is registered as {user.get_role_display()}. Choose that role to sign in.",
                code="wrong_role",
            )

    def clean(self):
        # role must be cleaned before confirm_login_allowed runs
        return super().clean()


class SignUpForm(StyledMixin, UserCreationForm):
    role = forms.ChoiceField(choices=ROLE_CHOICES, initial=User.Role.OWNER, widget=forms.RadioSelect)
    branch = forms.ModelChoiceField(queryset=Branch.objects.filter(is_active=True), required=False, label="Home branch")
    staff_title = forms.CharField(required=False, label="Job title", help_text="e.g. Veterinarian, Groomer")
    access_code = forms.CharField(required=False, help_text="Provided by your clinic admin")

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        self._style()

    def clean(self):
        data = super().clean()
        role, code = data.get("role"), (data.get("access_code") or "").strip()
        if role == User.Role.STAFF and code != settings.STAFF_SIGNUP_CODE:
            self.add_error("access_code", "That staff access code is not valid.")
        if role == User.Role.ADMIN and code != settings.ADMIN_SIGNUP_CODE:
            self.add_error("access_code", "That admin access code is not valid.")
        if role == User.Role.STAFF and not data.get("branch"):
            self.add_error("branch", "Choose the branch you work at.")
        return data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = self.cleaned_data["role"]
        if user.role != User.Role.OWNER:
            user.branch = self.cleaned_data.get("branch")
            user.staff_title = self.cleaned_data.get("staff_title", "")
        if commit:
            user.save()
        return user


class PetForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Pet
        fields = ["name", "species", "breed", "sex", "neutered", "birthdate", "approx_age_months",
                  "weight_kg", "allergies", "conditions"]
        widgets = {
            "birthdate": forms.DateInput(attrs={"type": "date"}),
            "allergies": forms.Textarea(attrs={"rows": 2, "placeholder": "e.g. chicken, beef, penicillin - or 'none'"}),
            "conditions": forms.Textarea(attrs={"rows": 2, "placeholder": "e.g. heart murmur, hip dysplasia - or 'none'"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean(self):
        data = super().clean()
        if not data.get("birthdate") and data.get("approx_age_months") in (None, ""):
            raise forms.ValidationError("Enter the birthdate, or an approximate age in months if you are not sure.")
        if data.get("birthdate") and data["birthdate"] > date.today():
            self.add_error("birthdate", "Birthdate cannot be in the future.")
        w = data.get("weight_kg")
        if w is not None and not (0.05 <= w <= 120):
            self.add_error("weight_kg", "Enter a weight between 0.05 and 120 kg.")
        return data


class VaccinationForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Vaccination
        fields = ["vaccine_name", "date_given", "next_due", "administered_by", "notes"]
        widgets = {
            "date_given": forms.DateInput(attrs={"type": "date"}),
            "next_due": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean(self):
        data = super().clean()
        g, n = data.get("date_given"), data.get("next_due")
        if g and g > date.today():
            self.add_error("date_given", "The vaccination date cannot be in the future.")
        if g and n and n <= g:
            self.add_error("next_due", "The next due date must be after the date given.")
        return data


class BookingForm(StyledMixin, forms.Form):
    branch = forms.ModelChoiceField(queryset=Branch.objects.filter(is_active=True), empty_label="Choose a branch")
    service = forms.ModelChoiceField(queryset=Service.objects.filter(is_active=True), empty_label="Choose a service")
    pet = forms.ModelChoiceField(queryset=Pet.objects.none(), empty_label="Choose a pet")
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}), label="Date (check-in for boarding)")
    time = forms.TimeField(input_formats=["%H:%M"], widget=forms.Select(choices=[("", "Pick a date first")]), label="Time slot")
    end_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}), label="Check-out date")
    promo_code = forms.CharField(required=False, max_length=30)
    notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, owner, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pet"].queryset = Pet.objects.filter(owner=owner)
        self._style()


class CheckupForm(StyledMixin, forms.ModelForm):
    tags = forms.MultipleChoiceField(
        choices=CHECKUP_TAGS, required=False, widget=forms.CheckboxSelectMultiple,
        label="Diagnosis tags",
    )

    class Meta:
        model = Checkup
        fields = ["weight_kg", "temperature_c", "heart_rate", "respiratory_rate", "body_condition",
                  "clinical_findings", "diagnosis", "tags"]
        widgets = {
            "clinical_findings": forms.Textarea(attrs={"rows": 4}),
            "diagnosis": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()

    def clean_body_condition(self):
        v = self.cleaned_data.get("body_condition")
        if v is not None and not 1 <= v <= 9:
            raise forms.ValidationError("Body condition score is 1 to 9.")
        return v

    def clean_temperature_c(self):
        v = self.cleaned_data.get("temperature_c")
        if v is not None and not 30 <= v <= 45:
            raise forms.ValidationError("Enter a temperature between 30 and 45 C.")
        return v


class CheckupReviewForm(StyledMixin, forms.ModelForm):
    class Meta:
        model = Checkup
        fields = ["next_checkup_date", "diet_category", "diet_recommendation"]
        widgets = {
            "next_checkup_date": forms.DateInput(attrs={"type": "date"}),
            "diet_recommendation": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["diet_category"].queryset = DietCategory.objects.all()
        self._style()

    def clean_next_checkup_date(self):
        d = self.cleaned_data.get("next_checkup_date")
        if d and d <= date.today():
            raise forms.ValidationError("Pick a date after today.")
        return d
