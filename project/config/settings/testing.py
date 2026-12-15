import logging

from .base import *

DEBUG = False

LANGUAGE_CODE = "lt"

MIDDLEWARE = [
    "project.core.tests.serialize_requests.serialize_requests",
    *MIDDLEWARE,
]


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
        "TIMEOUT": 25,
    }
}

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"


CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.dummy.DummyCache",
    }
}


MIGRATION_MODULES = {
    "auth": None,
    "contenttypes": None,
    "default": None,
    "sessions": None,
    "users": None,
    "accounts": None,
    "bookkeeping": None,
    "books": None,
    "core": None,
    "counts": None,
    "debts": None,
    "drinks": None,
    "expenses": None,
    "incomes": None,
    "journals": None,
    "pensions": None,
    "savings": None,
    "plans": None,
    "transactions": None,
}


# Bonus: Use a faster password hasher. This REALLY helps.
PASSWORD_HASHERS = ("django.contrib.auth.hashers.MD5PasswordHasher",)

STORAGE = "inmemorystorage.InMemoryStorage"

logging.disable(logging.CRITICAL)
