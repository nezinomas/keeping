import logging

from .base import *

LANGUAGE_CODE = "lt"

MIDDLEWARE = [
    "project.core.tests.serialize_requests.serialize_requests",
    *MIDDLEWARE,
]


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}


PASSWORD_HASHERS = ("django.contrib.auth.hashers.MD5PasswordHasher",)

logging.disable(logging.CRITICAL)
