from django.urls import path

from . import views
from .apps import APP_NAME

app_name = APP_NAME

urlpatterns = [
    path("", views.Redirect.as_view(), name="redirect"),
    path("none/", views.Empty.as_view(), name="empty"),
    path("menu/", views.Menu.as_view(), name="menu"),
    # a Counter's address is its pk, so a rename keeps it; an <int:pk> never matches
    # none/, menu/ or type/, so none is read as a Counter
    path("<int:pk>/", views.TabIndex.as_view(), name="index"),
    path("<int:pk>/index/", views.TabIndex.as_view(), name="tab_index"),
    path(
        "<int:pk>/periodicity/", views.TabPeriodicity.as_view(), name="tab_periodicity"
    ),
    path("<int:pk>/data/", views.TabData.as_view(), name="tab_data"),
    path("<int:pk>/history/", views.TabHistory.as_view(), name="tab_history"),
    path("<int:pk>/new/", views.New.as_view(), name="new"),
    path("update/<int:pk>/", views.Update.as_view(), name="update"),
    path("delete/<int:pk>/", views.Delete.as_view(), name="delete"),
    path("type/new/", views.CounterNew.as_view(), name="type_new"),
    path("type/update/<int:pk>/", views.CounterUpdate.as_view(), name="type_update"),
    path("type/delete/<int:pk>/", views.CounterDelete.as_view(), name="type_delete"),
]
