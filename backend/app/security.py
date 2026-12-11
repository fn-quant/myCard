"""Password hashing (PBKDF2-SHA256), IP hashing and random tokens. Standard library only."""

import hashlib
import hmac
import os
import secrets
import uuid

PBKDF2_ITERATIONS = 100000
HASH_SCHEME = "pbkdf2_sha256"


def hash_password(password):
    """Return 'pbkdf2_sha256$<iterations>$<salt_hex>$<hash_hex>'."""
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return "%s$%d$%s$%s" % (HASH_SCHEME, PBKDF2_ITERATIONS, salt.hex(), dk.hex())


def verify_password(password, stored):
    parts = (stored or "").split("$")
    if len(parts) != 4 or parts[0] != HASH_SCHEME:
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except ValueError:
        return False
    if not expected or iterations < 1:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen=len(expected))
    return hmac.compare_digest(dk, expected)


def hash_ip(ip, secret):
    """Keyed hash of the client IP. The raw IP is never stored."""
    return hmac.new(secret.encode("utf-8"), (ip or "unknown").encode("utf-8"), hashlib.sha256).hexdigest()


def new_session_token():
    return secrets.token_urlsafe(32)


def new_visitor_id():
    return str(uuid.uuid4())
