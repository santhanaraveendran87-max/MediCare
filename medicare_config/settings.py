from datetime import timedelta
from pathlib import Path
from decouple import config


# Base directory
BASE_DIR = Path(__file__).resolve().parent.parent


# Security settings
SECRET_KEY = config("SECRET_KEY")

DEBUG = config("DEBUG", default=False, cast=bool)

ALLOWED_HOSTS = [
    host.strip()
    for host in config(
        "ALLOWED_HOSTS",
        default="localhost,127.0.0.1",
    ).split(",")
    if host.strip()
]

DB_NAME = config("DB_NAME")
DB_HOST = config("DB_HOST", default="localhost")
LOCAL_API_TEST_DATABASE_NAME = config(
    "LOCAL_API_TEST_DATABASE_NAME",
    default="",
)
_local_test_database_name = LOCAL_API_TEST_DATABASE_NAME.casefold()
LOCAL_API_TEST_MODE_ENABLED = (
    DEBUG
    and DB_HOST.casefold() in {"localhost", "127.0.0.1", "::1"}
    and bool(LOCAL_API_TEST_DATABASE_NAME)
    and LOCAL_API_TEST_DATABASE_NAME == DB_NAME
    and any(
        marker in _local_test_database_name
        for marker in ("test", "dev", "local")
    )
)
CLINICAL_DEV_ADMIN_EMAIL = config(
    "CLINICAL_DEV_ADMIN_EMAIL",
    default="medicare-dev-admin@localhost.invalid",
)
RECEPTIONIST_DEV_EMAIL = config(
    "RECEPTIONIST_DEV_EMAIL",
    default="medicare-receptionist@localhost.invalid",
)

# Clinical development settings
CLINICAL_DEV_MODE = LOCAL_API_TEST_MODE_ENABLED and config(
    "CLINICAL_DEV_MODE",
    default=False,
    cast=bool
)

DOCTOR_API_TEST_MODE = LOCAL_API_TEST_MODE_ENABLED and config(
    "DOCTOR_API_TEST_MODE",
    default=False,
    cast=bool,
)

PATIENT_API_TEST_MODE = LOCAL_API_TEST_MODE_ENABLED and config(
    "PATIENT_API_TEST_MODE",
    default=False,
    cast=bool,
)

APPOINTMENT_API_TEST_MODE = LOCAL_API_TEST_MODE_ENABLED and config(
    "APPOINTMENT_API_TEST_MODE",
    default=False,
    cast=bool,
)

RECEPTIONIST_API_TEST_MODE = LOCAL_API_TEST_MODE_ENABLED and config(
    "RECEPTIONIST_API_TEST_MODE",
    default=False,
    cast=bool,
)

PINCODE_API_BASE_URL = config(
    "PINCODE_API_BASE_URL",
    default="https://api.postalpincode.in/pincode",
)
PINCODE_API_TIMEOUT = config(
    "PINCODE_API_TIMEOUT",
    default=5,
    cast=int,
)
PINCODE_CACHE_TIMEOUT = config(
    "PINCODE_CACHE_TIMEOUT",
    default=86400,
    cast=int,
)
EMAIL_BACKEND = config(
    "EMAIL_BACKEND",
    default="django.core.mail.backends.console.EmailBackend",
)
EMAIL_HOST = config("EMAIL_HOST", default="localhost")
EMAIL_PORT = config("EMAIL_PORT", default=25, cast=int)
EMAIL_HOST_USER = config("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = config("EMAIL_USE_TLS", default=False, cast=bool)
EMAIL_USE_SSL = config("EMAIL_USE_SSL", default=False, cast=bool)
DEFAULT_FROM_EMAIL = config(
    "DEFAULT_FROM_EMAIL",
    default="no-reply@medicare.local",
)
APPOINTMENT_NO_SHOW_GRACE_MINUTES = config(
    "APPOINTMENT_NO_SHOW_GRACE_MINUTES",
    default=30,
    cast=int,
)


# Installed applications
INSTALLED_APPS = [

    # Django applications
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Third-party applications
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "drf_spectacular",

    # MediCare applications
    "accounts",
    "departments",
    "common",
    "patients",
    "appointments",
    "reviews",
    "doctors",
    "consultations",
    "prescriptions",
    "laboratory",
    "pharmacy",
    "billing",
    "notifications",
]


# Middleware
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


ROOT_URLCONF = "medicare_config.urls"


# Templates
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


WSGI_APPLICATION = "medicare_config.wsgi.application"


# PostgreSQL database
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": DB_NAME,
        "USER": config("DB_USER"),
        "PASSWORD": config("DB_PASSWORD"),
        "HOST": DB_HOST,
        "PORT": config("DB_PORT", default="5432"),
    }
}


# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# Internationalization
LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# Static files
STATIC_URL = "static/"


# Default primary key
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Django REST Framework configuration
REST_FRAMEWORK = {

    # JWT authentication
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],

    # Default authentication requirement
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "100/hour",
        "user": "1000/hour",
        "login": "5/minute",
    },

    # Filtering, searching and ordering
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],

    # Pagination
    "DEFAULT_PAGINATION_CLASS":
        "common.pagination.PatientPagination",

    "PAGE_SIZE": 10,

    # Swagger API documentation
    "DEFAULT_SCHEMA_CLASS":
        "drf_spectacular.openapi.AutoSchema",
}


# Custom user model
AUTH_USER_MODEL = "accounts.User"

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}