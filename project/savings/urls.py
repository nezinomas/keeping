from django.urls import path

from . import views
from .apps import APP_NAME

app_name = APP_NAME

urlpatterns = [
    path("", views.TabSavings.as_view(), name="index"),
    path("", views.TabSavings.as_view(), name="tab_savings"),
    path("new/", views.New.as_view(), name="new"),
    path("update/<int:pk>/", views.Update.as_view(), name="update"),
    path("delete/<int:pk>/", views.Delete.as_view(), name="delete"),
    path("funds/", views.TabFunds.as_view(), name="tab_funds"),
    path("type/new/", views.TypeNew.as_view(), name="type_new"),
    path("type/update/<int:pk>/", views.TypeUpdate.as_view(), name="type_update"),
    path("pensions/", views.TabPensions.as_view(), name="tab_pensions"),
    path("pension-funds/", views.TabPensionFunds.as_view(), name="tab_pension_funds"),
]
