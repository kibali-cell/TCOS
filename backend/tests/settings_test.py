"""Test settings: the real dev settings plus a throwaway app and routes."""

from config.settings.dev import *  # noqa: F403

INSTALLED_APPS = [*INSTALLED_APPS, "tests.rbac_testapp"]  # noqa: F405
ROOT_URLCONF = "tests.urls_test"
TCOS_EMAIL_ASYNC = False
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
# A throwaway key that protects nothing: tests only.
TCOS_ENCRYPTION_KEY = "dGVzdC1vbmx5LWtleS1ub3QtYS1zZWNyZXQtMDEyMzQ"
import os  # noqa: E402
import tempfile  # noqa: E402

# An explicit folder lets the restore test point a subprocess at its restored files.
TCOS_PRIVATE_STORAGE_ROOT = os.environ.get("TCOS_RESTORE_TEST_ROOT") or tempfile.mkdtemp(
    prefix="tcos-test-files-"
)

# D-096: permission-based two-factor is on everywhere except the older role tests, which sign
# in as sensitive roles without enrolling. Tests of the rule switch it on explicitly.
TCOS_PERMISSION_2FA = False
