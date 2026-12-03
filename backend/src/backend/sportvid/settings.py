""" Django settings for the sportvid project.
    Run manage.py check --deploy to make sure this settings file is suited for a production environment.
"""
import os
import json
import logging

from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured
from kombu import Queue

# now using two separate celery workers for IO/gpu-bound processing
CELERY_TASK_DEFAULT_QUEUE = "io"
CELERY_TASK_QUEUES = (
    Queue("io"),
    Queue("gpu")
)

CELERY_WORKER_PREFETCH_MULTIPLIER = 1

# build paths inside the project like this: os.path.join(BASE_DIR, ...)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# One settings file for every environment. ENVIRONMENT is "local" for
# the docker-compose*.yml stacks on a developer machine, "dev" or "prod" on the servers.
# Anything else, including unset, is treated like a server, so a missing variable fails
# closed (see the checks at the end of this file).
ENVIRONMENT = os.getenv("ENVIRONMENT", "prod")
IS_LOCAL = ENVIRONMENT == "local"

DEBUG = False  # only the settings secret may turn it on, and only for local development

# defaults; the settings secret (allowed_hosts, csrf_trusted_origins) may override them
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "backend", "backend-dev"]
if IS_LOCAL:
    CORS_ALLOWED_ORIGINS = ["http://localhost:8080", "http://127.0.0.1:8080"]
elif ENVIRONMENT == "dev":
    CORS_ALLOWED_ORIGINS = ["https://www.dev.sportvid.dshs-koeln.de", "https://dev.sportvid.dshs-koeln.de"]
else:
    CORS_ALLOWED_ORIGINS = ["https://www.sportvid.dshs-koeln.de", "https://sportvid.dshs-koeln.de"]
CSRF_TRUSTED_ORIGINS = list(CORS_ALLOWED_ORIGINS)
CORS_ALLOW_CREDENTIALS = True

SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
if IS_LOCAL:
    # the local stack runs over plain HTTP
    SESSION_COOKIE_SECURE = False
    CSRF_COOKIE_SECURE = False
else:
    # the servers sit behind the nginx proxy, which terminates TLS
    SECURE_SSL_REDIRECT = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000  # 1 year
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

# Valkey (Celery broker, live events, plugin progress). The password is required on
# the servers and empty for the local stack, which only listens on 127.0.0.1.
VALKEY_HOST = os.getenv("VALKEY_CLIENT_HOST", "valkey")
VALKEY_PORT = int(os.getenv("VALKEY_INTERNAL_PORT", "6380"))
VALKEY_PASSWORD = os.getenv("VALKEY_PASSWD") or None

# Seconds one analyser job of a plugin run may take. The analyser reads the
# same variable for its HTTP call to Ray Serve. Celery's time_limit cannot do this:
# it is not enforced by the threads pool the workers use.
PLUGIN_RUN_TIMEOUT = int(os.getenv("PLUGIN_RUN_TIMEOUT", str(12 * 3600)))

# A plugin run interrupted by a worker restart or crash is started again once, if it was last
# heard of within this many seconds (backend/plugin_runs.py). 0 turns the re-queue off;
# interrupted runs are then only marked UNKNOWN.
PLUGIN_RUN_REQUEUE_WINDOW = int(os.getenv("PLUGIN_RUN_REQUEUE_WINDOW", str(24 * 3600)))

# Limits of one HLS conversion, enforced inside the task (tasks/convert_video.py) for the same
# reason: after HLS_CONVERSION_TIMEOUT seconds in total, or HLS_STALL_TIMEOUT seconds without
# a progress line from FFmpeg, FFmpeg is stopped and the video ends in ERROR.
HLS_CONVERSION_TIMEOUT = int(os.getenv("HLS_CONVERSION_TIMEOUT", "7200"))
HLS_STALL_TIMEOUT = int(os.getenv("HLS_STALL_TIMEOUT", "600"))

# Video encoder of the HLS conversion: "nvenc" (GPU), "x264" (CPU) or "auto", which uses
# NVENC when the gpu worker can encode with it (utils.video_converter.nvenc_available).
HLS_ENCODER = os.getenv("HLS_ENCODER", "auto").strip().lower()
if HLS_ENCODER not in ("auto", "nvenc", "x264"):
    raise ImproperlyConfigured(f"HLS_ENCODER must be auto, nvenc or x264, not {HLS_ENCODER!r}")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            # appends the correlation IDs bound with backend.log_context (video_id=..., plugin_run_id=...)
            "()": "backend.log_context.ContextFormatter",
            "fmt": "[%(asctime)s][%(levelname)s][%(name)s.%(funcName)s:%(lineno)d] %(message)s",
            "datefmt": "%Y-%m-%d %H:%M:%S",
        }
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    # NOTE: comment in "root" logger to see full stack trace.
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
    "loggers": {
        "backend": {
            "handlers": ["console"], 
            "level": "INFO", 
            "propagate": False  # NOTE: True?
        },
        "django": {
            "handlers": ["console"], 
            "level": "WARNING", 
            "propagate": False  # NOTE: True?
        },
        "django.request": {
            "handlers": ["console"],
            "level": "ERROR",
            "propagate": False,
        },
    },
}

INSTALLED_APPS = [
    "django_prometheus",
    "corsheaders",
    "rest_framework",
    "rest_framework.authtoken",
    "backend",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_celery_beat",
]

AUTH_USER_MODEL = "backend.SportVidUser"

MIDDLEWARE = [
    # first, so every line logged for the request (other middleware included) carries request_id
    "backend.middleware.RequestIdMiddleware",
    "django_prometheus.middleware.PrometheusBeforeMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # "mozilla_django_oidc.middleware.SessionRefresh",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_prometheus.middleware.PrometheusAfterMiddleware",
]

ROOT_URLCONF = "sportvid.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "sportvid.wsgi.application"

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.memcached.PyMemcacheCache",
        "LOCATION": "memcached:11211",
        "TIMEOUT": 60 * 60 * 24,
    }
}

# https://docs.djangoproject.com/en/5.2/ref/settings/#databases
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        # DB_* on the servers; the local stack's .env only defines POSTGRES_*
        "NAME": os.getenv("DB_NAME") or os.getenv("POSTGRES_DB"),
        "USER": os.getenv("DB_USER") or os.getenv("POSTGRES_USER"),
        "PASSWORD": os.getenv("DB_PASSWORD") or os.getenv("POSTGRES_PASSWORD"),
        "HOST": os.getenv("DB_HOST", "postgres"),
        "PORT": os.getenv("DB_PORT", "5432"),
    }
}

# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"}
]

# Celery beat (the celery-beat service in the compose files) runs the scheduled tasks.
CELERY_BEAT_SCHEDULE = {
    "cleanup-orphans": {
        "task": "backend.tasks.convert_video.cleanup_orphans",
        "schedule": crontab(hour=3, minute=30),  # daily, 03:30 UTC
    },
}
# The cleanup looks for files under MEDIA_ROOT and DATA_OUTPUT_PATH (plugin results) that
# belong to no row and are at least this old (seconds; plugin results at least
# PLUGIN_RUN_TIMEOUT, because a task stores its results before it creates their rows). It only
# reports them (log events media.orphan, predictions.orphan) unless ORPHAN_CLEANUP_DELETE is on;
# `manage.py cleanup_orphans` lists them by hand.
ORPHAN_CLEANUP_MIN_AGE = int(os.getenv("ORPHAN_CLEANUP_MIN_AGE", str(24 * 3600)))
ORPHAN_CLEANUP_DELETE = os.getenv("ORPHAN_CLEANUP_DELETE", "false").strip().lower() in ("1", "true", "yes", "on")

# https://docs.djangoproject.com/en/5.2/topics/i18n/
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_L10N = True
USE_TZ = True

# https://docs.djangoproject.com/en/5.2/howto/static-files/
STATICFILES_DIRS = []

try:
    from .user_settings import *  # noqa: F401,F403
except ModuleNotFoundError:
    pass

MEDIA_URL = "/media/"
# Origin under which nginx serves /media and /thumbnails ("public_base_url" in the
# settings secret, e.g. https://dev.sportvid.dshs-koeln.de on the dev server).
PUBLIC_BASE_URL = "http://localhost"
THUMBNAIL_URL = None  # derived from PUBLIC_BASE_URL below unless the secret sets it

# the last resolution will use for indexing
IMAGE_RESOLUTIONS = [{"min_dim": 200, "suffix": "_m"}, {"min_dim": 1080, "suffix": ""}]

# FILE_UPLOAD_HANDLERS = [
#    'django.core.files.uploadhandler.TemporaryFileUploadHandler',
#    'django.core.files.uploadhandler.MemoryFileUploadHandler',
# ]
# DATA_UPLOAD_MAX_MEMORY_SIZE = 5242880  # 5MB threshold


config_lut = {
    "secret_key": "SECRET_KEY",
    "force_script_name": "FORCE_SCRIPT_NAME",
    "allowed_hosts": "ALLOWED_HOSTS",
    "csrf_trusted_origins": "CSRF_TRUSTED_ORIGINS",
    "debug": "DEBUG",
    "language_code": "LANGUAGE_CODE",
    "static_url": "STATIC_URL",
    "media_root": "MEDIA_ROOT",
    "data_cache_root": "DATA_CACHE_ROOT",
    "data_output_path": "DATA_OUTPUT_PATH",
    "upload_root": "UPLOAD_ROOT",
    "upload_url": "UPLOAD_URL",
    "media_url": "MEDIA_URL",
    "data_path": "DATA_PATH",
    "indexer_path": "INDEXER_PATH",
    "thumbnail_url": "THUMBNAIL_URL",
    "grpc_host": "GRPC_HOST",
    "grpc_port": "GRPC_PORT",
    "image_resolutions": "IMAGE_RESOLUTIONS",
    "pipelines": "PIPELINES",
    "annotation_max_length": "ANNOTATION_MAX_LENGTH",
    "public_base_url": "PUBLIC_BASE_URL",
}

config_path = os.getenv("DJANGO_SETTINGS_SECRET", "/run/secrets/django_settings")

if os.path.exists(config_path):
    try:
        with open(config_path, "r") as f:
            config = json.load(f)
    except (OSError, ValueError) as e:
        # A broken secret must stop the app instead of silently running on defaults.
        raise ImproperlyConfigured(f"Cannot read the settings secret {config_path}: {e}") from e
    for k, v in config_lut.items():
        if k in config:
            globals()[v] = config[k]

PUBLIC_BASE_URL = PUBLIC_BASE_URL.rstrip("/")
if not THUMBNAIL_URL:
    THUMBNAIL_URL = f"{PUBLIC_BASE_URL}/thumbnails/"

# ---------- fail closed on the servers
if IS_LOCAL:
    SECRET_KEY = globals().get("SECRET_KEY") or "local-development-only-not-a-secret"
else:
    _problems = []
    _key = str(globals().get("SECRET_KEY") or "")
    if len(_key) < 50 or len(set(_key)) < 5 or _key.lower().startswith(("secret", "default", "django-insecure")):
        _problems.append("secret_key is missing or a placeholder (need 50+ random characters)")
    if DEBUG:
        _problems.append("debug must be false")
    for _name in ("NAME", "USER", "PASSWORD"):
        if not DATABASES["default"][_name]:
            _problems.append(f"database {_name.lower()} is missing (DB_{_name})")
    if not VALKEY_PASSWORD:
        _problems.append("VALKEY_PASSWD is missing")
    if not PUBLIC_BASE_URL.startswith("https://"):
        _problems.append("public_base_url must be the https:// origin of the site")
    if _problems:
        raise ImproperlyConfigured(
            f"Refusing to start with ENVIRONMENT={ENVIRONMENT!r}: " + "; ".join(_problems)
            + ". Set ENVIRONMENT=local for local development."
        )