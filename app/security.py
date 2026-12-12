import hashlib
import hmac
import os
import time

MAX_TIMESTAMP_SKEW = 300

def verify_signature(timestamp, raw_body, signature):
    secret = os.getenv("PROVIDER_WEBHOOK_SECRET", "")

    if len(secret) < 32:
        return False

    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False

    if abs(int(time.time()) - ts) > MAX_TIMESTAMP_SKEW:
        return False

    signed_payload = str(ts).encode() + b"." + raw_body

    expected = "sha256=" + hmac.new(
        secret.encode(),
        signed_payload,
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(expected, signature or "")

def sign_payload(secret, timestamp, raw_body):
    digest = hmac.new(
        secret.encode(),
        str(timestamp).encode() + b"." + raw_body,
        hashlib.sha256
    ).hexdigest()

    return "sha256=" + digest
