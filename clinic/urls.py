from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

urlpatterns = [
    # public
    path("", views.landing, name="landing"),
    path("branches/", views.branches_page, name="branches"),
    path("api/branches/", views.api_branches, name="api_branches"),
    path("login/", views.login_view, name="login"),
    path("signup/", views.signup_view, name="signup"),
    path("logout/", LogoutView.as_view(), name="logout"),
    # shared dashboard (dispatches by role)
    path("dashboard/", views.dashboard, name="dashboard"),
    # owner: pets
    path("pets/", views.pet_list, name="pet_list"),
    path("pets/new/", views.pet_create, name="pet_create"),
    path("pets/<int:pk>/", views.pet_detail, name="pet_detail"),
    path("pets/<int:pk>/edit/", views.pet_edit, name="pet_edit"),
    path("pets/<int:pk>/delete/", views.pet_delete, name="pet_delete"),
    path("pets/<int:pk>/vaccinations/new/", views.vaccination_add, name="vaccination_add"),
    path("vaccinations/<int:pk>/delete/", views.vaccination_delete, name="vaccination_delete"),
    path("pets/<int:pk>/diet/", views.diet_guide, name="diet_guide"),
    # owner: booking & schedule
    path("book/", views.book, name="book"),
    path("appointments/", views.appointments, name="appointments"),
    path("appointments/<int:pk>/cancel/", views.appointment_cancel, name="appointment_cancel"),
    path("appointments/<int:pk>/calendar.ics", views.appointment_ics, name="appointment_ics"),
    path("schedule/", views.schedule, name="schedule"),
    path("schedule/<int:pk>/calendar.ics", views.event_ics, name="event_ics"),
    path("notifications/", views.notifications, name="notifications"),
    path("api/slots/", views.api_slots, name="api_slots"),
    path("api/quote/", views.api_quote, name="api_quote"),
    # staff
    path("staff/appointments/<int:pk>/<str:action>/", views.appointment_status, name="appointment_status"),
    path("staff/checkup/new/<int:appt_pk>/", views.checkup_create, name="checkup_create"),
    path("staff/checkup/<int:pk>/review/", views.checkup_review, name="checkup_review"),
    path("api/recommend/", views.api_recommend, name="api_recommend"),
]
