"""Production settings must fail fast without required variables, and import with them.

Run in a subprocess so importing production settings cannot leak into the test process.
"""

import os
import subprocess
import sys

import pytest

SCRIPT = (
    "import django, json;"
    "django.setup();"
    "from django.conf import settings as s;"
    "print(json.dumps({'debug': s.DEBUG, 'ssl': s.SECURE_SSL_REDIRECT,"
    " 'secure_cookies': s.SESSION_COOKIE_SECURE and s.CSRF_COOKIE_SECURE,"
    " 'hsts': s.SECURE_HSTS_SECONDS, 'hosts': s.ALLOWED_HOSTS,"
    " 'formatter': s.LOGGING['handlers']['console']['formatter'],"
    " 'redirect_exempt': s.SECURE_REDIRECT_EXEMPT}))"
)

REQUIRED = {
    "DJANGO_SECRET_KEY": "x" * 50,
    "DJANGO_ALLOWED_HOSTS": "mis.example.org",
    "DATABASE_URL": "postgres://u:p@localhost:5432/db",
}


def _run(extra_env):
    env = {k: v for k, v in os.environ.items() if k not in REQUIRED and k != "DJANGO_DEBUG"}
    env.update(extra_env, DJANGO_SETTINGS_MODULE="config.settings.production")
    return subprocess.run(
        [sys.executable, "-c", SCRIPT], env=env, capture_output=True, text=True, check=False
    )


def test_production_settings_are_secure_by_default():
    result = _run(REQUIRED)

    assert result.returncode == 0, result.stderr
    assert '"debug": false' in result.stdout
    assert '"ssl": true' in result.stdout
    assert '"secure_cookies": true' in result.stdout
    assert '"hosts": ["mis.example.org"]' in result.stdout
    assert '"formatter": "json"' in result.stdout
    # Platform probes call over plain HTTP; both health paths must answer without a redirect.
    assert '"redirect_exempt": ["^healthz$", "^health$"]' in result.stdout


@pytest.mark.parametrize("missing", sorted(REQUIRED))
def test_production_settings_fail_without_required_variable(missing):
    result = _run({k: v for k, v in REQUIRED.items() if k != missing})

    assert result.returncode != 0
    assert missing in result.stderr
