"""One owner password. Without it the workspace answers only to this computer."""
import hashlib
import hmac
import os
import secrets
import time
from urllib.parse import urlsplit

from fastapi import Request

from .commerce import BusinessError

COOKIE = "bizvoice_owner"
LIFETIME = 7 * 24 * 3600
LOCAL = {"localhost", "127.0.0.1", "::1"}
MAX_FAILURES = 5
LOCKOUT = 60
# shortcut: sign-ins end when the server restarts, store the key once more than one server process runs
KEY = secrets.token_bytes(32)
failures = []


def password():
    return os.getenv("OWNER_PASSWORD", "")


def signature(expires):
    return hmac.new(KEY, f"{expires}:{password()}".encode(), hashlib.sha256).hexdigest()


def signed_in(request):
    expires, _, signed = request.cookies.get(COOKIE, "").partition(".")
    return hmac.compare_digest(signed.encode(), signature(expires).encode()) and int(expires) > time.time()


def allowed_origins():
    return os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")


def require_owner(request: Request):
    origin = request.headers.get("origin")
    if request.method not in {"GET", "HEAD"} and origin and origin not in allowed_origins() and urlsplit(origin).netloc != request.headers.get("host"):
        raise BusinessError("Requests from other websites are not accepted", 403)
    if not password():
        if request.url.hostname not in LOCAL or request.client is None or request.client.host not in LOCAL:
            raise BusinessError("Set OWNER_PASSWORD on the server before opening BizVoice from another device", 403)
        return
    if request.url.path.startswith("/api/public/") or request.url.path in {"/api/auth", "/api/login"}:
        return
    if not signed_in(request):
        raise BusinessError("Sign in to continue", 401)


def sign_in(attempt):
    # shortcut: the lockout counts every visitor together, count per address once strangers can lock the owner out
    moment = time.monotonic()
    failures[:] = [at for at in failures if moment - at < LOCKOUT]
    if len(failures) >= MAX_FAILURES:
        raise BusinessError("Too many attempts. Wait a minute and try again.", 429)
    if not password() or not hmac.compare_digest(attempt.encode(), password().encode()):
        failures.append(moment)
        raise BusinessError("That password is not correct", 401)
    failures.clear()
    expires = str(int(time.time()) + LIFETIME)
    return f"{expires}.{signature(expires)}"
