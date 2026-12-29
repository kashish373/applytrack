"""Passwords are stored as salted scrypt hashes, session tokens as SHA-256 hashes."""

import hashlib
import hmac
import os
import secrets
import time

SESSION_SECONDS = 7 * 24 * 3600


def _scrypt(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def hash_password(password):
    salt = os.urandom(16)
    return f"{salt.hex()}:{_scrypt(password, salt).hex()}"


def verify_password(password, stored):
    salt, expected = stored.split(":")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)).hex(), expected)


# Checked when the email is unknown, so both kinds of failed login take similar time.
DUMMY_HASH = hash_password(secrets.token_hex())


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db, user_id):
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))
    db.execute(
        "INSERT INTO sessions VALUES (?, ?, ?)",
        (hash_token(token), user_id, int(time.time()) + SESSION_SECONDS),
    )
    return token


def user_for_token(db, token):
    row = db.execute(
        "SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
        (hash_token(token), int(time.time())),
    ).fetchone()
    return row["user_id"] if row else None
