from django.urls import path

from . import views
from .apps import APP_NAME

app_name = APP_NAME

urlpatterns = [
    path("transactions/", views.TabTransactions.as_view(), name="index"),
    path(
        "transactions/",
        views.TabTransactions.as_view(),
        name="tab_transactions",
    ),
    path("transactions/sales/", views.TabSales.as_view(), name="tab_sales"),
    path("transactions/switches/", views.TabSwitches.as_view(), name="tab_switches"),
    path(
        "transactions/accounts/",
        views.TabAccounts.as_view(),
        name="tab_accounts",
    ),
    path("transactions/new/", views.New.as_view(), name="new"),
    path("transactions/update/<int:pk>/", views.Update.as_view(), name="update"),
    path("transactions/delete/<int:pk>/", views.Delete.as_view(), name="delete"),
    path(
        "savings_close/new/", views.SavingsCloseNew.as_view(), name="savings_close_new"
    ),
    path(
        "savings_close/update/<int:pk>/",
        views.SavingsCloseUpdate.as_view(),
        name="savings_close_update",
    ),
    path(
        "savings_close/delete/<int:pk>/",
        views.SavingsCloseDelete.as_view(),
        name="savings_close_delete",
    ),
    path(
        "savings_change/new/",
        views.SavingsChangeNew.as_view(),
        name="savings_change_new",
    ),
    path(
        "savings_change/update/<int:pk>/",
        views.SavingsChangeUpdate.as_view(),
        name="savings_change_update",
    ),
    path(
        "savings_change/delete/<int:pk>/",
        views.SavingsChangeDelete.as_view(),
        name="savings_change_delete",
    ),
    path(
        "transactions/load_saving_type/",
        views.LoadSavingType.as_view(),
        name="load_saving_type",
    ),
]
