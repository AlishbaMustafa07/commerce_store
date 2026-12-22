import base64
import hashlib
import json

from cryptography.fernet import Fernet
from django.conf import settings


def _fernet():
    key = settings.CREDENTIALS_KEY
    if not key:
        if not settings.DEBUG:
            raise RuntimeError("CREDENTIALS_KEY is not set")
        # Development only: derive a key so the app works without extra setup.
        key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest()).decode()
    return Fernet(key.encode())


def encrypt(data: dict) -> bytes:
    return _fernet().encrypt(json.dumps(data).encode())


def decrypt(token: bytes) -> dict:
    return json.loads(_fernet().decrypt(token))
