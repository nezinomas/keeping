from django.apps import AppConfig

APP_NAME = "books"


class BooksConfig(AppConfig):
    name = f"project.{APP_NAME}"
