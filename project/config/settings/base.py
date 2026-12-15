import tomllib
from pathlib import Path

from django.utils.translation import gettext_lazy as _

PROJECT_APPS = [
    "users",
    "accounts",
    "bookkeeping",
    "books",
    "core",
    "debts",
    "drinks",
    "expenses",
    "incomes",
    "journals",
    "counts",
    "savings",
    "pensions",
    "plans",
    "transactions",
]


AUTH_USER_MODEL = "users.User"


SITE_ROOT = Path(__file__).absolute().parents[2]
PROJECT_ROOT = SITE_ROOT.parent


with open(PROJECT_ROOT / ".conf", "rb") as f:
    conf = tomllib.load(f)

    ENV = conf["django"]
    DB = conf["database"]


LOGIN_REDIRECT_URL = "bookkeeping:tab_overview"
LOGIN_URL = "users:login"


MEDIA_ROOT = ENV["MEDIA_ROOT"]
MEDIA_URL = "/media/"


STATIC_URL = "/static/"
# collectstatic copies project/static to STATIC_ROOT, which nginx serves; Django
# refuses a STATIC_ROOT among the STATICFILES_DIRS (staticfiles.E002).
STATICFILES_DIRS = [SITE_ROOT / "static"]
STATIC_ROOT = PROJECT_ROOT / "staticfiles"


SECRET_KEY = ENV["SECRET_KEY"]
SALT = ENV["SALT"]


ALLOWED_HOSTS = ENV["ALLOWED_HOSTS"]


DATABASES = {"default": DB}
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"


LANGUAGE_CODE = "en"
LANGUAGES = [
    ("en", _("English")),
    ("lt", _("Lithuanian")),
]
LOCALE_PATHS = [SITE_ROOT / "locale"]
A_YEAR_IN_SECONDS = 365 * 24 * 60 * 60
LANGUAGE_COOKIE_AGE = A_YEAR_IN_SECONDS


TIME_ZONE = "UTC"


TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [SITE_ROOT / "templates"],
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.static",
                "project.core.context.years",
                "project.core.context.yday",
                "project.core.context.context_months",
                "project.core.context.context_month",
                "project.core.context.nav_active",
                "project.counts.context.counts_menu",
                "project.bookkeeping.context.nav_tab_menus",
                "django.template.context_processors.csp",
            ],
            # cotton's ready() replaces a list not opening on cached(its loader, ...)
            "loaders": [
                (
                    "django.template.loaders.cached.Loader",
                    [
                        "django_cotton.cotton_loader.Loader",
                        "django.template.loaders.filesystem.Loader",
                        "django.template.loaders.app_directories.Loader",
                    ],
                )
            ],
        },
    },
]


MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "project.users.middleware.JournalLanguageMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
]


INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django_htmx",
    "django_cotton",
    "widget_tweaks",
    *(f"project.{app}" for app in PROJECT_APPS),
]


ROOT_URLCONF = "project.config.urls"


WSGI_APPLICATION = "project.config.wsgi.application"


AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",  # noqa: E501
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


# testing's mail goes to locmem: Django's test setup swaps every mailer
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {"host": "localhost"},
    }
}
