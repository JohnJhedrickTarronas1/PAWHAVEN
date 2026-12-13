from django.conf import settings


def globals(request):
    unread = 0
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        unread = user.notifications.filter(read=False).count()
    return {
        "CLINIC_NAME": settings.CLINIC_NAME,
        "currency": settings.CLINIC_CURRENCY,
        "unread_count": unread,
    }
