from django.urls import path

from . import views
from .apps import APP_NAME

app_name = APP_NAME


urlpatterns = [
    path("new/", views.New.as_view(), name="new"),
    path("update/<int:pk>/", views.Update.as_view(), name="update"),
    path("load/", views.LoadAccount.as_view(), name="load"),
]
