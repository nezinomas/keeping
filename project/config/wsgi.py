import os

from django.core.wsgi import get_wsgi_application

from .settings.base import ENV

os.environ.setdefault("DJANGO_SETTINGS_MODULE", ENV["DJANGO_SETTINGS_MODULE"])

application = get_wsgi_application()
