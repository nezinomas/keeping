from django.apps import AppConfig

APP_NAME = "users"


class AuthConfig(AppConfig):
    name = f"project.{APP_NAME}"
