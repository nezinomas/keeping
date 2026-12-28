import contextlib
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.core.mail import EmailMessage
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.shortcuts import redirect
from django.template.loader import render_to_string
from django.urls import reverse, reverse_lazy
from django.utils.cache import patch_vary_headers
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _
from django.views.generic import CreateView
from django_htmx.http import HttpResponseClientRedirect

from project.users import models

from ..core.lib.date import year_cover
from ..core.lib.translation import month_name
from ..core.mixins.kwargs import TodayMixin
from ..core.mixins.tabs import TabViewMixin as CoreTabViewMixin
from ..core.mixins.views import (
    DeleteViewMixin,
    FormViewMixin,
    ListViewMixin,
    TemplateViewMixin,
)
from ..journals.forms import SettingsForm, UnnecessaryForm
from . import forms
from .services.model_services import UserModelService
from .tabs import TABS


def _fill_empty_year_month(user):
    now = datetime.now()
    save = False
    if not user.year:
        user.year = now.year
        save = True

    if not user.month:
        user.month = now.month
        save = True

    if save:
        user.save()


def _set_language_cookie(response, lang):
    response.set_cookie(
        settings.LANGUAGE_COOKIE_NAME,
        lang,
        max_age=settings.LANGUAGE_COOKIE_AGE,
        path=settings.LANGUAGE_COOKIE_PATH,
        domain=settings.LANGUAGE_COOKIE_DOMAIN,
        secure=settings.LANGUAGE_COOKIE_SECURE,
        httponly=settings.LANGUAGE_COOKIE_HTTPONLY,
        samesite=settings.LANGUAGE_COOKIE_SAMESITE,
    )


class YearCoverMixin(TodayMixin):
    """The cover beside a Login page's form: today's year, never a Selected year."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return context | {
            "cover": year_cover(self.today),
            "first_month": month_name(1),
            "last_month": month_name(12),
        }


SIGN_UP_CARD = {"submit_button_text": _("Sign up"), "login_link": True}


class Login(YearCoverMixin, auth_views.LoginView):
    template_name = "users/login.html"
    extra_context = {
        "submit_button_text": _("Log in"),
        "reset_link": True,
        "valid_link": True,
    }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["signup_link"] = settings.ENV["CAN_SIGN_UP"]
        return context

    def form_valid(self, form):
        user = form.get_user()
        login(self.request, user)

        _fill_empty_year_month(user)

        response = redirect(self.get_success_url())
        _set_language_cookie(response, user.journal.lang)

        return response


class Signup(YearCoverMixin, CreateView):
    template_name = "users/login.html"
    success_url = reverse_lazy("bookkeeping:tab_overview")
    form_class = forms.SignUpForm
    extra_context = SIGN_UP_CARD | {"valid_link": True}

    def dispatch(self, request, *args, **kwargs):
        if not settings.ENV["CAN_SIGN_UP"]:
            return redirect("users:login")

        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)

        user = self.object
        lang = get_language()
        user.journal.lang = lang
        user.journal.save(update_fields=["lang"])

        login(self.request, user)
        _fill_empty_year_month(user)
        _set_language_cookie(response, lang)

        return response


class PasswordReset(YearCoverMixin, auth_views.PasswordResetView):
    template_name = "users/login.html"
    email_template_name = "users/password_reset_email.html"
    subject_template_name = "users/password_reset_subject.txt"
    success_url = reverse_lazy("users:password_reset_done")
    extra_context = {
        "submit_button_text": _("Send password reset email"),
        "card_text": _(
            "Enter your email address and system will send you a link to reset your pasword."  # noqa: E501
        ),
        "valid_link": True,
    }


class PasswordResetComplete(YearCoverMixin, auth_views.PasswordResetCompleteView):
    template_name = "users/password_reset_complete.html"


class PasswordResetDone(YearCoverMixin, auth_views.PasswordResetDoneView):
    template_name = "users/password_reset_done.html"
    extra_context = {
        "card_text": _(
            "Check your email for a link to reset your password. If it doesn't appear within a few minutes, check your spam folder."  # noqa: E501
        )
    }


class PasswordResetConfirm(YearCoverMixin, auth_views.PasswordResetConfirmView):
    template_name = "users/password_reset_confirm.html"
    success_url = reverse_lazy("users:password_reset_complete")


class PasswordChange(YearCoverMixin, auth_views.PasswordChangeView):
    template_name = "users/login.html"
    success_url = reverse_lazy("users:password_change_done")
    extra_context = {"submit_button_text": _("Change password"), "valid_link": True}


class PasswordChangeDone(YearCoverMixin, auth_views.PasswordChangeDoneView):
    template_name = "users/password_change_done.html"


class SuperuserOnlyMixin:
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_superuser:
            return super().dispatch(request, *args, **kwargs)

        url = reverse("bookkeeping:tab_overview")
        response = redirect(url)
        if request.htmx:
            response = HttpResponseClientRedirect(url)

        # unnamed, the browser's cache hands Back the empty htmx answer
        patch_vary_headers(response, ["HX-Request"])
        return response


class Invite(SuperuserOnlyMixin, FormViewMixin):
    template_name = "users/invite.html"
    form_class = forms.InviteForm
    success_url = reverse_lazy("users:invite_done")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["send"] = False
        return context

    def form_valid(self, form):
        user = self.request.user
        token = TimestampSigner(salt=settings.SALT).sign_object(
            {"jrn": user.journal.pk, "usr": user.pk}
        )
        link = self.request.build_absolute_uri(
            reverse("users:invite_signup", kwargs={"token": token})
        )
        body = render_to_string(
            "users/invite_email.html", {"username": user.username, "link": link}
        )

        EmailMessage(
            subject=f"{user.username} invitation",
            body=body,
            from_email=user.email,
            to=[form.cleaned_data["email"]],
        ).send()

        return super().form_valid(form)


class InviteDone(TemplateViewMixin):
    template_name = "users/invite.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["send"] = True
        return context


class InviteSignup(YearCoverMixin, CreateView):
    template_name = "users/login.html"
    form_class = forms.SignUpForm
    extra_context = SIGN_UP_CARD
    valid_days = 3

    def dispatch(self, request, *args, **kwargs):
        signer = TimestampSigner(salt=settings.SALT)

        self.invite = {}
        with contextlib.suppress(SignatureExpired, BadSignature):
            self.invite = signer.unsign_object(
                kwargs["token"], max_age=timedelta(days=self.valid_days)
            )

        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["valid_link"] = bool(self.invite)
        return context

    def post(self, request, *args, **kwargs):
        if not self.invite:
            return self.get(request, *args, **kwargs)

        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        inviter = models.User.objects.filter(
            pk=self.invite["usr"], journal__pk=self.invite["jrn"]
        ).first()

        if inviter:
            user = form.save(commit=False)
            user.journal = inviter.journal
            user.save()

        return redirect("users:login")


class TabViewMixin(CoreTabViewMixin):
    tabs = TABS
    app_title = _("Settings")
    page_template = "users/settings_index.html"


class SettingsQueryMixin:
    def get_queryset(self):
        user = self.request.user

        return UserModelService(user).objects.exclude(pk=user.pk)


class SettingsUsers(
    SuperuserOnlyMixin, TabViewMixin, SettingsQueryMixin, ListViewMixin
):
    model = models.User
    tab = TABS["users"]


class SettingsUsersDelete(SuperuserOnlyMixin, SettingsQueryMixin, DeleteViewMixin):
    model = models.User
    success_url = reverse_lazy("users:tab_users")
    modal_form_title = _("Delete user")
    url_name = "users:settings_users_delete"


class SettingsUnnecessary(SuperuserOnlyMixin, TabViewMixin, FormViewMixin):
    form_class = UnnecessaryForm
    tab = TABS["unnecessary"]
    success_url = reverse_lazy("users:tab_unnecessary")

    def form_valid(self, form):
        form.save()
        return super().form_valid(form)


class SettingsJournal(SuperuserOnlyMixin, TabViewMixin, FormViewMixin):
    form_class = SettingsForm
    tab = TABS["journal"]
    success_url = reverse_lazy("users:settings_index")

    def form_valid(self, form):
        form.save()

        response = HttpResponseClientRedirect(self.success_url)

        _set_language_cookie(response, form.cleaned_data["lang"])

        return response
