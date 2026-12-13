# PawHaven - Preventive-Care & Kennel Capacity System

Django 5 · SQLite · Bootstrap 5 · Leaflet.js. Roles: Pet Owner, Veterinarian/Groomer, Clinic Admin.

## Run it
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo          # branches, services, promos, diet items, stock, demo users
python manage.py runserver
```
Open http://127.0.0.1:8000/ . Demo logins (pick the matching role on the login page):

| Role | Username | Password |
|---|---|---|
| Pet Owner | owner | owner12345 |
| Veterinarian | drvet | vet12345 |
| Groomer | groomer | groom12345 |
| Clinic Admin | clinicadmin | admin12345 |

Staff/admin self sign-up needs an access code (`STAFF_SIGNUP_CODE` = `PAWSTAFF2026`, `ADMIN_SIGNUP_CODE` = `PAWADMIN2026`; override with environment variables). Admins manage branches, services, promos, stock at `/django-admin/` ("Manage clinic data").

## 24-hour reminders
```bash
python manage.py send_reminders --dry-run   # preview
python manage.py send_reminders             # send in-app + email
# cron (hourly):  0 * * * * cd /path/to/vetcare && .venv/bin/python manage.py send_reminders
```
Covers vet-confirmed next checkups and booked appointments. Each item is reminded once. Email prints to the console in dev; set `EMAIL_BACKEND`, `EMAIL_HOST`, etc. for SMTP.
The seed leaves a checkup ~20 h away so the command has something to send immediately.

## Architecture
```
vetcare/                     project settings, root urls
clinic/
  models.py                  User(role), Branch, Service, Promo, Pet, Vaccination, Appointment,
                             Checkup, ScheduleEvent, Notification, DietCategory/DietItem/BranchStock/PurchaseOption
  forms.py                   role login/sign-up, pet, vaccination, booking, checkup, review forms
  views.py                   public, owner, staff, admin views + JSON APIs
  urls.py
  services.py                capacity maths, atomic booking, pricing/promos, recommendation rules,
                             one-click publish (schedule + notification + email), diet guide
  calendar_utils.py          .ics builder + Google Calendar quick-add link
  management/commands/       send_reminders.py, seed_demo.py
  templates/clinic/          base, landing, branches, auth/, owner/, staff/, admin/, partials/
  tests.py                   15 tests (overbooking, kennel nights, promos, checkup flow, reminders)
static/css/style.css  static/js/{app,map,booking,checkup}.js
```

## How the key rules work
* **No overbooking:** `services.create_booking()` runs in `transaction.atomic()`, locks the branch row (`select_for_update`), and SQLite runs in `IMMEDIATE` transaction mode (see `settings.DATABASES`). Vet rooms, grooming stations and kennels are per-branch capacities; kennels are checked for every night of a stay.
* **Smart recommendation:** `services.recommend()` turns tags, age, allergies and weight change into a next-checkup date and diet category (e.g. puppy booster 3 wks, dental 4 wks, weight 4 wks, food allergy 6 wks, kidney 3 mo, senior 6 mo, healthy 12 mo). The vet reviews, edits, and confirms in one click.
* **Confirm = publish:** updates the pet's weight, posts the event to the owner's schedule (+ `.ics` with a built-in 1-day alarm, + Google Calendar link), marks the visit completed, notifies and emails the owner.
* **Diet guide:** latest confirmed checkup → category → items for the pet's species, flagged against the pet's allergies, with per-branch stock/price and verified local/online sellers.
* **Map:** `/api/branches/` feeds Leaflet with hours, contact and live slot counts; "Find my nearest branch" uses the browser's geolocation + haversine distance.

Run tests: `python manage.py test clinic`
Before production: set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS`, and change the access codes.
