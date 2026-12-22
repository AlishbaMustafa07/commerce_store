import hashlib
import hmac
import secrets

from django.core import signing

SALT = "channels.connect"


def make_state(account):
    """A signed, single-use value that identifies the connection attempt when the channel calls back."""
    nonce = secrets.token_urlsafe(16)
    account.settings["pending_nonce"] = nonce
    account.save(update_fields=["settings"])
    return signing.dumps({"a": account.pk, "n": nonce}, salt=SALT)


def read_state(token):
    """Returns the account for a valid, unused state value, else None. Uses the value up."""
    from .models import ChannelAccount

    try:
        data = signing.loads(token, salt=SALT, max_age=3600)
    except signing.BadSignature:
        return None
    account = ChannelAccount.objects.filter(pk=data["a"]).first()
    nonce = account.settings.get("pending_nonce") if account else None
    if not nonce or not hmac.compare_digest(nonce, data["n"]):
        return None
    account.settings.pop("pending_nonce", None)
    return account


def verify_hmac_b64(secret: str, body: bytes, signature_b64: str) -> bool:
    import base64
    digest = hmac.new(secret.encode(), body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(digest).decode(), signature_b64 or "")
