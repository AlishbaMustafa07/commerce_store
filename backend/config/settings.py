import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-insecure-key-change-me-0123456789abcdef")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

# DJANGO_ENV=production turns on every safety setting and refuses to start with development defaults.
PRODUCTION = os.environ.get("DJANGO_ENV") == "production"
if PRODUCTION:
    import sys
    from django.core.exceptions import ImproperlyConfigured
    DEBUG = False
    _missing = []
    if SECRET_KEY.startswith("dev-insecure") or SECRET_KEY == "change-me" or len(SECRET_KEY) < 50:
        _missing.append("DJANGO_SECRET_KEY (at least 50 random characters)")
    for _name in ("CREDENTIALS_KEY", "DATABASE_URL", "BACKEND_URL", "FRONTEND_URL", "CORS_ALLOWED_ORIGINS"):
        if not os.environ.get(_name):
            _missing.append(_name)
    if ALLOWED_HOSTS == ["localhost", "127.0.0.1"]:
        _missing.append("DJANGO_ALLOWED_HOSTS")
    if _missing and "pytest" not in sys.modules:
        raise ImproperlyConfigured("Production needs these settings: " + ", ".join(_missing))

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    "rest_framework",
    "drf_spectacular",
    "corsheaders",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "allauth.mfa",
    "apps.accounts",
    "apps.workspaces",
    "apps.channels",
    "apps.catalog",
    "apps.listings",
    "apps.ai",
    "apps.stock",
    "apps.pricing",
    "apps.orders",
    "apps.reports",
    "apps.billing",
    "apps.notifications",
    "apps.audit",
    "sync",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "config.wsgi.application"
SITE_ID = 1

DATABASE_URL = os.environ.get("DATABASE_URL", "")
if DATABASE_URL:
    from urllib.parse import urlparse
    u = urlparse(DATABASE_URL)
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": u.path.lstrip("/"), "USER": u.username, "PASSWORD": u.password,
        "HOST": u.hostname, "PORT": u.port or 5432,
    }}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
MFA_SUPPORTED_TYPES = ["totp"]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.UserRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"auth": "30/min", "user": "600/min", "ai": "20/min", "bulk": "30/min"},
}
SIMPLE_JWT = {"ACCESS_TOKEN_LIFETIME": timedelta(minutes=30), "REFRESH_TOKEN_LIFETIME": timedelta(days=7)}
SPECTACULAR_SETTINGS = {"TITLE": "Multichannel Listing Platform API", "VERSION": "1.0.0"}

CORS_ALLOWED_ORIGINS = [o for o in os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:5173").split(",") if o]

# Celery: stock jobs run on a higher-priority queue than content jobs.
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_DEFAULT_QUEUE = "content"
CELERY_BEAT_SCHEDULE = {
    "check-orders": {"task": "sync.tasks.check_orders", "schedule": 120.0},
    "renew-tokens": {"task": "sync.tasks.renew_tokens", "schedule": 3600.0},
    "daily-stock-compare": {"task": "sync.tasks.compare_stock", "schedule": 86400.0},
    "scheduled-publishing": {"task": "sync.tasks.publish_scheduled", "schedule": 60.0},
}

CREDENTIALS_KEY = os.environ.get("CREDENTIALS_KEY", "")

# Local demos only: a channel with no app keys opens that channel's own sign-in page. Nothing gets connected.
DEMO_CHANNEL_LOGIN = DEBUG and os.environ.get("DEMO_CHANNEL_LOGIN") == "1"

# Run Celery tasks inline when no worker/Redis is available (local dev, tests).
CELERY_TASK_ALWAYS_EAGER = os.environ.get("CELERY_EAGER", "1" if DEBUG else "0") == "1"

EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "no-reply@example.com")
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173")
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
MAX_IMPORT_BYTES = 10 * 1024 * 1024
INVITE_DAYS = 7

# Public address of this backend (channels call it back) and channel app credentials.
BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")
SHOPIFY_API_KEY = os.environ.get("SHOPIFY_API_KEY", "")
SHOPIFY_API_SECRET = os.environ.get("SHOPIFY_API_SECRET", "")
SHOPIFY_API_VERSION = os.environ.get("SHOPIFY_API_VERSION", "2026-10")
SHOPIFY_SCOPES = os.environ.get(
    "SHOPIFY_SCOPES",
    "read_products,write_products,read_inventory,write_inventory,read_locations,read_orders,"
    "read_merchant_managed_fulfillment_orders,write_merchant_managed_fulfillment_orders",
)

# eBay: RUNAME is the "redirect URL name" from the developer portal; its accepted URL must be
# {BACKEND_URL}/api/v1/channels/ebay/callback/. VERIFICATION_TOKEN is 32-80 characters (letters, digits, _ or -).
EBAY_CLIENT_ID = os.environ.get("EBAY_CLIENT_ID", "")
EBAY_CLIENT_SECRET = os.environ.get("EBAY_CLIENT_SECRET", "")
EBAY_RUNAME = os.environ.get("EBAY_RUNAME", "")
EBAY_ENV = os.environ.get("EBAY_ENV", "production")  # or "sandbox"
EBAY_VERIFICATION_TOKEN = os.environ.get("EBAY_VERIFICATION_TOKEN", "")

# Amazon SP-API. APP_ID looks like amzn1.sellerapps.app.xxxx; the app's redirect URI must be
# {BACKEND_URL}/api/v1/channels/amazon/callback/ and its login URI {FRONTEND_URL}/amazon/login.
AMAZON_APP_ID = os.environ.get("AMAZON_APP_ID", "")
AMAZON_CLIENT_ID = os.environ.get("AMAZON_CLIENT_ID", "")
AMAZON_CLIENT_SECRET = os.environ.get("AMAZON_CLIENT_SECRET", "")
AMAZON_ENV = os.environ.get("AMAZON_ENV", "production")  # or "sandbox"
AMAZON_APP_BETA = os.environ.get("AMAZON_APP_BETA", "0") == "1"  # 1 while the app is still in Draft
CELERY_BEAT_SCHEDULE["check-bestbuy-imports"] = {"task": "sync.tasks.check_bestbuy_imports", "schedule": 300.0}
CELERY_BEAT_SCHEDULE["check-amazon-listings"] = {"task": "sync.tasks.check_amazon_listings", "schedule": 300.0}
CELERY_BEAT_SCHEDULE["check-buybox"] = {"task": "apps.pricing.tasks.check_buybox", "schedule": 900.0}
CELERY_BEAT_SCHEDULE["reprice-amazon"] = {"task": "apps.pricing.tasks.reprice_amazon", "schedule": 600.0}

# AI writing tools. The key comes from the environment only. Monthly request limits come from the plan (billing app).
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
AI_MODEL = os.environ.get("AI_MODEL", "claude-opus-5-5")
AI_EFFORT = os.environ.get("AI_EFFORT", "medium")
AI_REFUSAL_FALLBACK = os.environ.get("AI_REFUSAL_FALLBACK", "1") == "1"
AI_FALLBACK_LIMIT = 30  # used only when no plan is set up

# Card payments (Stripe). Without a key the plan screen still works as before (invoices are marked paid by staff).
STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
if STRIPE_SECRET_KEY and not STRIPE_WEBHOOK_SECRET:
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured("STRIPE_WEBHOOK_SECRET must be set when STRIPE_SECRET_KEY is set, or payments cannot be confirmed.")

# Billing (AD-1 to AD-3)
TRIAL_DAYS = int(os.environ.get("TRIAL_DAYS", "14"))
DATA_RETENTION_DAYS = int(os.environ.get("DATA_RETENTION_DAYS", "30"))  # after a plan ends
INVOICE_GRACE_DAYS = int(os.environ.get("INVOICE_GRACE_DAYS", "7"))  # unpaid invoice -> past due; twice this -> plan ends
CELERY_BEAT_SCHEDULE["run-billing"] = {"task": "apps.billing.tasks.run_billing", "schedule": 3600.0}
CELERY_BEAT_SCHEDULE["purge-expired-workspaces"] = {"task": "apps.billing.tasks.purge_expired", "schedule": 86400.0}

APPROVAL_ALERT_HOURS = 48  # AG-5
CELERY_BEAT_SCHEDULE["stale-approvals"] = {"task": "sync.tasks.check_stale_approvals", "schedule": 3600.0}

if PRODUCTION:  # the app sits behind an HTTPS proxy or load balancer that sets X-Forwarded-Proto
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = os.environ.get("SECURE_SSL_REDIRECT", "1") == "1"
    SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    X_FRAME_OPTIONS = "DENY"
    SECURE_REFERRER_POLICY = "same-origin"
    CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o]
