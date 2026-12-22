import hashlib
import hmac


def verify_hmac_sha256(secret: str, body: bytes, signature_hex: str) -> bool:
    """Signature check used by webhook receivers (constant-time compare)."""
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_hex or "")
