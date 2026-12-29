from pathlib import Path
from urllib.parse import urlparse

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from . import env

BASE_DIR = Path(__file__).resolve().parent.parent
env.load_dotenv(BASE_DIR / ".env")

APP_NAME = env.text("APP_NAME", "Folio")
DEBUG = env.flag("DEBUG")
SECRET_KEY = env.text("SECRET_KEY")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Set SECRET_KEY.")
    SECRET_KEY = "local-development-only-key-not-for-any-real-deployment"

# The one address the reader types. Vercel in production, Vite in development.
PUBLIC_ORIGIN = env.text("PUBLIC_ORIGIN", "http://localhost:5173").rstrip("/")
PUBLIC_HOST = urlparse(PUBLIC_ORIGIN).netloc
PUBLIC_IS_HTTPS = PUBLIC_ORIGIN.startswith("https://")

# CanonicalHostMiddleware replaces the host with PUBLIC_HOST before it is checked.
ALLOWED_HOSTS = [PUBLIC_HOST.split(":")[0]]
CSRF_TRUSTED_ORIGINS = [PUBLIC_ORIGIN]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.postgres",
    "rest_framework",
    "drf_spectacular",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "allauth.headless",
    "apps.accounts",
    "apps.library",
    "apps.ingest",
    "apps.reader",
    "apps.annotations",
    "apps.ask",
]

MIDDLEWARE = [
    "config.middleware.HealthCheckMiddleware",
    "config.middleware.CanonicalHostMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {
    "default": dj_database_url.parse(
        env.text("DATABASE_URL", "postgres://folio:folio@localhost:5432/folio"),
        conn_max_age=60,
        conn_health_checks=True,
    )
}
# Neon's pooled address runs in transaction mode, where server side cursors break.
DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True

AUTH_USER_MODEL = "accounts.User"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LANGUAGE_CODE = "en"
TIME_ZONE = "UTC"
USE_TZ = True

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Sessions and cookies: one origin, HttpOnly session, script readable CSRF token.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = PUBLIC_IS_HTTPS
SESSION_COOKIE_AGE = 60 * 60 * 24 * 90
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = PUBLIC_IS_HTTPS
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
if PUBLIC_IS_HTTPS:
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30

# Sign up and sign in
SIGNUP_OPEN = env.flag("SIGNUP_OPEN")
ALLOWED_EMAILS = {email.lower() for email in env.items("ALLOWED_EMAILS")}
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
ACCOUNT_ADAPTER = "apps.accounts.adapters.AccountAdapter"
SOCIALACCOUNT_ADAPTER = "apps.accounts.adapters.SocialAccountAdapter"
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*"]
# "none" for stage one. Set REQUIRE_EMAIL_VERIFICATION=true with SMTP at launch.
REQUIRE_EMAIL_VERIFICATION = env.flag("REQUIRE_EMAIL_VERIFICATION")
ACCOUNT_EMAIL_VERIFICATION = "mandatory" if REQUIRE_EMAIL_VERIFICATION else "none"
# Addresses are confirmed, and passwords reset, with a 6 digit code typed into the app. A link in
# an email would open the browser and not the app added to the Home Screen.
ACCOUNT_EMAIL_VERIFICATION_BY_CODE_ENABLED = REQUIRE_EMAIL_VERIFICATION
ACCOUNT_EMAIL_VERIFICATION_BY_CODE_TIMEOUT = 15 * 60
ACCOUNT_EMAIL_VERIFICATION_SUPPORTS_RESEND = True
ACCOUNT_PASSWORD_RESET_BY_CODE_ENABLED = True
ACCOUNT_PASSWORD_RESET_BY_CODE_TIMEOUT = 15 * 60
ACCOUNT_EMAIL_SUBJECT_PREFIX = f"{APP_NAME}: "
SOCIALACCOUNT_EMAIL_VERIFICATION = "none"
SOCIALACCOUNT_EMAIL_AUTHENTICATION = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = True
HEADLESS_ONLY = True
HEADLESS_CLIENTS = ("browser",)
HEADLESS_FRONTEND_URLS = {
    "account_reset_password": f"{PUBLIC_ORIGIN}/reset-password",
    "account_signup": f"{PUBLIC_ORIGIN}/login",
    "socialaccount_login_error": f"{PUBLIC_ORIGIN}/login?error=google",
}
LOGIN_REDIRECT_URL = "/"
GOOGLE_CLIENT_ID = env.text("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = env.text("GOOGLE_CLIENT_SECRET")
SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "SCOPE": ["profile", "email"],
        "AUTH_PARAMS": {"access_type": "online", "prompt": "select_account"},
        "OAUTH_PKCE_ENABLED": True,
        "APPS": (
            [{"client_id": GOOGLE_CLIENT_ID, "secret": GOOGLE_CLIENT_SECRET, "key": ""}]
            if GOOGLE_CLIENT_ID
            else []
        ),
    }
}

# Email. Printed to the log until SMTP is configured.
EMAIL_HOST = env.text("EMAIL_HOST")
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST
    else "django.core.mail.backends.console.EmailBackend"
)
EMAIL_PORT = int(env.number("EMAIL_PORT", 587))
EMAIL_HOST_USER = env.text("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env.text("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = True
EMAIL_TIMEOUT = 15  # A wrong port fails with an error instead of hanging.
DEFAULT_FROM_EMAIL = env.text("DEFAULT_FROM_EMAIL", f"{APP_NAME} <no-reply@localhost>")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "config.errors.exception_handler",
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.UserRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"user": "1200/min", "upload": "60/hour"},
}
SPECTACULAR_SETTINGS = {
    "TITLE": f"{APP_NAME} API",
    "VERSION": "1",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "BookStatus": "apps.library.models.Book.Status",
        "JobStatus": "apps.ingest.models.Job.Status",
        "TurnStatus": "apps.ask.models.Turn.Status",
    },
}

# Files. Neon Object Storage when the bucket is set, a local folder in development.
S3_BUCKET = env.text("S3_BUCKET")
S3_ENDPOINT = env.text("AWS_ENDPOINT_URL_S3")
# Neon may inject a host name as AWS_REGION, so the region has its own variable.
S3_REGION = env.text("S3_REGION", "us-east-2")
S3_ACCESS_KEY = env.text("AWS_ACCESS_KEY_ID")
S3_SECRET_KEY = env.text("AWS_SECRET_ACCESS_KEY")
LOCAL_STORAGE_DIR = Path(env.text("LOCAL_STORAGE_DIR", str(BASE_DIR / ".localstorage")))
if not S3_BUCKET and not DEBUG:
    raise ImproperlyConfigured("Set S3_BUCKET and the AWS_ values, or DEBUG=true for local files.")

# Book limits
MAX_UPLOAD_BYTES = int(env.number("MAX_UPLOAD_MB", 100) * 1024 * 1024)
MAX_PAGES = int(env.number("MAX_PAGES", 2000))
JOB_TIMEOUT_SECONDS = int(env.number("JOB_TIMEOUT_SECONDS", 4 * 60 * 60))
JOB_LEASE_SECONDS = int(env.number("JOB_LEASE_SECONDS", 90))
OCR_DPI = int(env.number("OCR_DPI", 200))
OCR_LANGUAGES = env.text("OCR_LANGUAGES", "eng")

# Stage one runs jobs beside the API. Set false when a separate worker runs `manage.py worker`.
EMBEDDED_WORKER = env.flag("EMBEDDED_WORKER", True)

# Ask
ANTHROPIC_API_KEY = env.text("ANTHROPIC_API_KEY")
VOYAGE_API_KEY = env.text("VOYAGE_API_KEY")
VOYAGE_API_URL = env.text("VOYAGE_API_URL", "https://api.voyageai.com/v1/embeddings")
ANSWER_MODEL = env.text("ANSWER_MODEL", "claude-sonnet-5-6")
CHECK_MODEL = env.text("CHECK_MODEL", "claude-haiku-5-5")
NOTES_MODEL = env.text("NOTES_MODEL", "claude-haiku-5-5")
EMBED_MODEL = env.text("EMBED_MODEL", "voyage-4")
EMBED_DIMENSIONS = 1024
# US dollars per million tokens, checked 28 December 2026: (input, output).
MODEL_PRICES = {
    ANSWER_MODEL: (env.number("ANSWER_PRICE_IN", 2), env.number("ANSWER_PRICE_OUT", 10)),
    CHECK_MODEL: (env.number("CHECK_PRICE_IN", 0.10), env.number("CHECK_PRICE_OUT", 0.50)),
    NOTES_MODEL: (env.number("CHECK_PRICE_IN", 0.10), env.number("CHECK_PRICE_OUT", 0.50)),
    EMBED_MODEL: (env.number("EMBED_PRICE_IN", 0.06), 0),
}
ASK_MONTHLY_CAP_USD = env.number("ASK_MONTHLY_CAP_USD", 5)
ASK_PER_HOUR = int(env.number("ASK_PER_HOUR", 40))
ASK_INLINE = env.flag("ASK_INLINE")
ASK_SESSION_HOURS = 6

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "config.logs.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
    "root": {"handlers": ["console"], "level": env.text("LOG_LEVEL", "INFO")},
    "loggers": {"httpx": {"level": "WARNING"}, "httpx2": {"level": "WARNING"}},
}

SENTRY_DSN = env.text("SENTRY_DSN")
if SENTRY_DSN:
    import sentry_sdk

    # Book text and questions must not reach the error service.
    sentry_sdk.init(dsn=SENTRY_DSN, send_default_pii=False, include_local_variables=False)
