from django.conf import settings
from django.core.mail import send_mail


def send_verification_email(user, token):
    url = f"{settings.FRONTEND_URL}/verify-email?token={token}"
    send_mail("Verify your email", f"Confirm your email address:\n{url}", settings.DEFAULT_FROM_EMAIL, [user.email])


def send_reset_email(user, token):
    url = f"{settings.FRONTEND_URL}/reset-password?token={token}"
    send_mail("Reset your password", f"Reset your password:\n{url}\nIgnore this email if it was not you.", settings.DEFAULT_FROM_EMAIL, [user.email])
