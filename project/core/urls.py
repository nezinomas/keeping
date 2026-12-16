from django.urls import path

from . import views
from .apps import APP_NAME

app_name = APP_NAME


urlpatterns = [
    path("year/<int:year>/", views.set_year, name="set_year"),
    path("modal/image/", views.ModalImage.as_view(), name="modal_image"),
]
