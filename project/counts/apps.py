from django.apps import AppConfig

APP_NAME = "counts"


class Config(AppConfig):
    name = f"project.{APP_NAME}"
