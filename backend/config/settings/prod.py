"""Production settings.

Fails fast when required configuration is missing instead of falling back to
an insecure default.
"""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import env

DEBUG = False

SECRET_KEY = env("DJANGO_SECRET_KEY", default="")
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set to a random value of at least 50 characters."
    )

if len(TCOS_ENCRYPTION_KEY) < 43:  # noqa: F405
    raise ImproperlyConfigured(
        "TCOS_ENCRYPTION_KEY must be set (32 random bytes, URL-safe base64). It encrypts "
        "two-factor secrets; see docs/ADMIN_SETUP.md."
    )

# Uploaded files are refused unless a virus scanner says they are clean (Slice 12, D-086).
# Production therefore needs a running ClamAV daemon. Setting TCOS_REQUIRE_VIRUS_SCAN=false is a
# conscious, recorded decision by the owner and not a default.
TCOS_REQUIRE_VIRUS_SCAN = env.bool("TCOS_REQUIRE_VIRUS_SCAN", default=True)
if TCOS_REQUIRE_VIRUS_SCAN and not TCOS_CLAMAV_HOST:  # noqa: F405
    raise ImproperlyConfigured(
        "TCOS_CLAMAV_HOST must point to a ClamAV daemon (see docs/ADMIN_SETUP.md), or the owner "
        "must decide to run without scanning by setting TCOS_REQUIRE_VIRUS_SCAN=false."
    )

ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must list the public host name(s).")

# HTTPS everywhere. The health endpoint is exempt so container health checks
# can call it over plain HTTP inside the private network.
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/$"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

SECURE_HSTS_SECONDS = env.int("DJANGO_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("DJANGO_HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = env.bool("DJANGO_HSTS_PRELOAD", default=False)

# Set to true only when a trusted reverse proxy terminates TLS and sets
# X-Forwarded-Proto. Never enable it when the app is directly exposed.
if env.bool("DJANGO_BEHIND_TLS_PROXY", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
