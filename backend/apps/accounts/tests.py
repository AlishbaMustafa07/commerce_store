import pyotp
import pytest
from django.core import mail

from apps.accounts.models import get_profile

PW = "Str0ng-pass-123"


@pytest.mark.django_db
def test_register_verify_login(api):
    r = api.post("/api/v1/auth/register/", {"email": "New@Example.com", "password": PW}, format="json")
    assert r.status_code == 201 and len(mail.outbox) == 1
    # not verified yet
    assert api.post("/api/v1/auth/login/", {"email": "new@example.com", "password": PW}, format="json").status_code == 403
    token = mail.outbox[0].body.split("token=")[1].strip()
    assert api.post("/api/v1/auth/verify-email/", {"token": token}, format="json").status_code == 200
    r = api.post("/api/v1/auth/login/", {"email": "new@example.com", "password": PW}, format="json")
    assert r.status_code == 200 and "access" in r.data


@pytest.mark.django_db
def test_register_rejects_weak_password_and_hides_existing_email(api):
    assert api.post("/api/v1/auth/register/", {"email": "x@example.com", "password": "123"}, format="json").status_code == 400
    api.post("/api/v1/auth/register/", {"email": "x@example.com", "password": PW}, format="json")
    again = api.post("/api/v1/auth/register/", {"email": "x@example.com", "password": PW}, format="json")
    assert again.status_code == 201 and len(mail.outbox) == 1


@pytest.mark.django_db
def test_wrong_password(api, make_user):
    make_user("a@example.com")
    assert api.post("/api/v1/auth/login/", {"email": "a@example.com", "password": "nope"}, format="json").status_code == 401


@pytest.mark.django_db
def test_two_factor_flow(api, make_user):
    user = make_user("t@example.com")
    from rest_framework.test import APIClient
    c = APIClient()
    c.force_authenticate(user)
    secret = c.post("/api/v1/auth/2fa/setup/").data["secret"]
    assert c.post("/api/v1/auth/2fa/enable/", {"code": "000000"}, format="json").status_code == 400
    assert c.post("/api/v1/auth/2fa/enable/", {"code": pyotp.TOTP(secret).now()}, format="json").status_code == 200
    assert get_profile(user).totp_enabled
    creds = {"email": "t@example.com", "password": PW}
    assert api.post("/api/v1/auth/login/", creds, format="json").data == {"two_factor_required": True}
    assert api.post("/api/v1/auth/login/", {**creds, "otp": "000000"}, format="json").status_code == 401
    r = api.post("/api/v1/auth/login/", {**creds, "otp": pyotp.TOTP(secret).now()}, format="json")
    assert r.status_code == 200 and "access" in r.data


@pytest.mark.django_db
def test_password_reset_link_works_once(api, make_user):
    make_user("r@example.com")
    api.post("/api/v1/auth/reset-password/", {"email": "r@example.com"}, format="json")
    token = mail.outbox[0].body.split("token=")[1].split()[0]
    new = "An0ther-strong-pass"
    assert api.post("/api/v1/auth/reset-password/confirm/", {"token": token, "password": new}, format="json").status_code == 200
    assert api.post("/api/v1/auth/reset-password/confirm/", {"token": token, "password": "Third-strong-pass9"}, format="json").status_code == 400
    assert api.post("/api/v1/auth/login/", {"email": "r@example.com", "password": new}, format="json").status_code == 200


@pytest.mark.django_db
def test_login_is_rate_limited(api):
    codes = [api.post("/api/v1/auth/login/", {"email": "z@example.com", "password": "x"}, format="json").status_code for _ in range(35)]
    assert 429 in codes
