import os
import tomllib
from pathlib import Path

from django.core.wsgi import get_wsgi_application

PROJECT_ROOT = Path(__file__).absolute().parents[2]

with open(PROJECT_ROOT / ".conf", "rb") as f:
    ENV = tomllib.load(f)["django"]

os.environ["DJANGO_SETTINGS_MODULE"] = ENV["DJANGO_SETTINGS_MODULE"]

application = get_wsgi_application()
