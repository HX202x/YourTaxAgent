import os
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.getenv("DJANGO_DEBUG", "0") == "1"
PUBLIC_HOST = os.getenv("RENDER_EXTERNAL_HOSTNAME")
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if PUBLIC_HOST:
        raise RuntimeError("DJANGO_SECRET_KEY muss gesetzt sein.")
    SECRET_KEY = "local-development-only-yourt-helper"
ALLOWED_HOSTS = ["localhost", "127.0.0.1"] + ([PUBLIC_HOST] if PUBLIC_HOST else [])
ROOT_URLCONF = "taxapp.urls"
INSTALLED_APPS = ["django.contrib.auth", "django.contrib.contenttypes",
                  "django.contrib.sessions", "django.contrib.staticfiles", "taxapp"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware", "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
if PUBLIC_HOST and not os.getenv("DATABASE_URL"):
    raise RuntimeError("DATABASE_URL muss auf Render gesetzt sein.")
DATABASES = {"default": dj_database_url.config(default=f"sqlite:///{(BASE_DIR / 'local.sqlite3').as_posix()}")}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LANGUAGE_CODE = "de"
TIME_ZONE = "Europe/Berlin"
STATIC_URL = "/assets/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "web" / "assets"] if (BASE_DIR / "web" / "assets").exists() else []
DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 512 * 1024
SESSION_COOKIE_AGE = 3600
SESSION_COOKIE_SECURE = bool(PUBLIC_HOST)
CSRF_COOKIE_SECURE = bool(PUBLIC_HOST)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = bool(PUBLIC_HOST)
SECURE_REDIRECT_EXEMPT = [r"^healthz$"]
X_FRAME_OPTIONS = "SAMEORIGIN"
