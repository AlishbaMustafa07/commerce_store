import json

from cryptography.fernet import Fernet
from django.conf import settings


def _fernet():
    if not settings.CREDENTIALS_KEY:
        raise RuntimeError("CREDENTIALS_KEY is not set")
    return Fernet(settings.CREDENTIALS_KEY.encode())


def encrypt(data: dict) -> bytes:
    return _fernet().encrypt(json.dumps(data).encode())


def decrypt(token: bytes) -> dict:
    return json.loads(_fernet().decrypt(token))
