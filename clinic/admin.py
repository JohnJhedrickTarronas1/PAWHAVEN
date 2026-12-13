from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from . import models as m


@admin.register(m.User)
class ClinicUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Clinic", {"fields": ("role", "phone", "branch", "staff_title")}),)
    list_display = ("username", "email", "role", "branch", "is_active")
    list_filter = ("role", "branch")


@admin.register(m.Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "vet_rooms", "grooming_stations", "kennel_capacity", "is_active")


@admin.register(m.Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "price_unit", "is_active")
    list_filter = ("category", "is_active")


@admin.register(m.Promo)
class PromoAdmin(admin.ModelAdmin):
    list_display = ("code", "headline", "applies_to", "valid_from", "valid_to", "times_used", "is_active")


class VaccinationInline(admin.TabularInline):
    model = m.Vaccination
    extra = 0


@admin.register(m.Pet)
class PetAdmin(admin.ModelAdmin):
    list_display = ("name", "species", "breed", "owner", "weight_kg")
    search_fields = ("name", "owner__username")
    inlines = [VaccinationInline]


@admin.register(m.Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("pet", "service", "branch", "date", "time", "status", "total")
    list_filter = ("status", "branch", "service__category")


class PurchaseInline(admin.TabularInline):
    model = m.PurchaseOption
    extra = 0


@admin.register(m.DietItem)
class DietItemAdmin(admin.ModelAdmin):
    list_display = ("name", "brand", "category", "species")
    inlines = [PurchaseInline]


admin.site.register(m.DietCategory)
admin.site.register(m.BranchStock)
admin.site.register(m.Checkup)
admin.site.register(m.ScheduleEvent)
admin.site.register(m.Notification)
