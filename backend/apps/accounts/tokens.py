from django.contrib.auth import get_user_model
from django.core import signing

VERIFY_SALT = "accounts.verify-email"
RESET_SALT = "accounts.reset-password"


def make_verify_token(user):
    return signing.dumps({"uid": user.pk}, salt=VERIFY_SALT)


def make_reset_token(user):
    # Includes part of the password hash, so the link stops working once the password changes.
    return signing.dumps({"uid": user.pk, "h": user.password[-12:]}, salt=RESET_SALT)


def read_token(token, salt, max_age):
    try:
        data = signing.loads(token, salt=salt, max_age=max_age)
    except signing.BadSignature:
        return None, None
    user = get_user_model().objects.filter(pk=data.get("uid")).first()
    return user, data
