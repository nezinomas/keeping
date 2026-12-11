from django.urls import path

from . import views
from .apps import App_name

app_name = App_name


urlpatterns = [
    path("", views.TabIndex.as_view(), name="index"),
    path("index/", views.TabIndex.as_view(), name="tab_index"),
    path("data/<str:scope>/", views.TabData.as_view(), name="tab_data"),
    path("list/<str:scope>/", views.Lists.as_view(), name="list"),
    path("new/", views.New.as_view(), name="new"),
    path("update/<int:pk>/", views.Update.as_view(), name="update"),
    path("delete/<int:pk>/", views.Delete.as_view(), name="delete"),
    path("target/new/", views.TargetNew.as_view(), name="target_new"),
    path("target/update/<int:pk>/", views.TargetUpdate.as_view(), name="target_update"),
    path("finish/<int:pk>/", views.Finish.as_view(), name="finish"),
    path("finish/<int:pk>/undo/", views.FinishUndo.as_view(), name="finish_undo"),
    path("search/", views.Search.as_view(), name="search"),
]
