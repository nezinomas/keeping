from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.views import logout_then_login
from django.urls import path, register_converter

from ..core import converters
from . import views
from .apps import APP_NAME

app_name = APP_NAME

register_converter(converters.SignerConverter, "token")

urlpatterns = [
    path("logout/", logout_then_login, name="logout"),
    path("login/", login_not_required(views.Login.as_view()), name="login"),
    path("signup/", login_not_required(views.Signup.as_view()), name="signup"),
    path("password_reset/", views.PasswordReset.as_view(), name="password_reset"),
    path(
        "password_reset/done/",
        views.PasswordResetDone.as_view(),
        name="password_reset_done",
    ),
    path(
        "reset/<uidb64>/<token>/",
        views.PasswordResetConfirm.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "reset/done/",
        views.PasswordResetComplete.as_view(),
        name="password_reset_complete",
    ),
    path("password_change/", views.PasswordChange.as_view(), name="password_change"),
    path(
        "password_change/done/",
        views.PasswordChangeDone.as_view(),
        name="password_change_done",
    ),
    path("invite/", views.Invite.as_view(), name="invite"),
    path("invite/done/", views.InviteDone.as_view(), name="invite_done"),
    path(
        "invite/<token:token>/",
        login_not_required(views.InviteSignup.as_view()),
        name="invite_signup",
    ),
    path("settings/", views.SettingsJournal.as_view(), name="settings_index"),
    path("settings/users/", views.SettingsUsers.as_view(), name="tab_users"),
    path(
        "settings/users/delete/<int:pk>/",
        views.SettingsUsersDelete.as_view(),
        name="settings_users_delete",
    ),
    path("settings/unnecessary/", views.OldUnnecessaryTab.as_view()),
    path("settings/journal/", views.SettingsJournal.as_view(), name="tab_journal"),
    path(
        "settings/journal/months/",
        views.SettingsCutMonths.as_view(),
        name="settings_cut_months",
    ),
]
