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
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _
from django.views.generic import CreateView
from django_htmx.http import HttpResponseClientRedirect

from project.users import models

from ..core.lib.utils import rendered_content
from ..core.mixins.views import (
    DeleteViewMixin,
    FormViewMixin,
    ListViewMixin,
    TemplateViewMixin,
)
from ..journals.forms import SettingsForm, UnnecessaryForm
from . import forms
from .services.model_services import UserModelService


def _user_settings(user):
    save = False
    if not user.year:
        user.year = datetime.now().year
        save = True

    if not user.month:
        user.month = datetime.now().month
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


SIGN_UP_CARD = {"submit_button_text": _("Sign up"), "login_link": True}


class Login(auth_views.LoginView):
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

        _user_settings(user)

        response = redirect(self.get_success_url())
        _set_language_cookie(response, user.journal.lang)

        return response


class Signup(CreateView):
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
        _user_settings(user)
        _set_language_cookie(response, lang)

        return response


class PasswordReset(auth_views.PasswordResetView):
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


class PasswordResetComplete(auth_views.PasswordResetCompleteView):
    template_name = "users/password_reset_complete.html"


class PasswordResetDone(auth_views.PasswordResetDoneView):
    template_name = "users/password_reset_done.html"
    extra_context = {
        "card_text": _(
            "Check your email for a link to reset your password. If it doesn't appear within a few minutes, check your spam folder."  # noqa: E501
        )
    }


class PasswordResetConfirm(auth_views.PasswordResetConfirmView):
    template_name = "users/password_reset_confirm.html"
    success_url = reverse_lazy("users:password_reset_complete")


class PasswordChange(auth_views.PasswordChangeView):
    template_name = "users/login.html"
    success_url = reverse_lazy("users:password_change_done")
    extra_context = {"submit_button_text": _("Change password"), "valid_link": True}


class PasswordChangeDone(auth_views.PasswordChangeDoneView):
    template_name = "users/password_change_done.html"


class SuperuserOnlyMixin:
    def dispatch(self, request, *args, **kwargs):
        if request.user.is_superuser:
            return super().dispatch(request, *args, **kwargs)

        url = reverse("bookkeeping:tab_overview")
        if request.htmx:
            return HttpResponseClientRedirect(url)

        return redirect(url)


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


class InviteSignup(CreateView):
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


class SettingsIndex(SuperuserOnlyMixin, TemplateViewMixin):
    template_name = "users/settings_index.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "users": rendered_content(self.request, SettingsUsers, **kwargs),
                "settings_unnecessary": rendered_content(
                    self.request, SettingsUnnecessary, **kwargs
                ),
                "settings_journal": rendered_content(
                    self.request, SettingsJournal, **kwargs
                ),
            }
        )

        return context


class SettingsQueryMixin:
    def get_queryset(self):
        user = self.request.user

        return UserModelService(user).objects.exclude(pk=user.pk)


class SettingsUsers(SuperuserOnlyMixin, SettingsQueryMixin, ListViewMixin):
    model = models.User
    template_name = "users/includes/users_lists.html"


class SettingsUsersDelete(SuperuserOnlyMixin, SettingsQueryMixin, DeleteViewMixin):
    model = models.User
    hx_trigger_django = "delete_user"
    success_url = reverse_lazy("users:settings_users")
    modal_form_title = _("Delete user")
    url_name = "users:settings_users_delete"


class SettingsUnnecessary(SuperuserOnlyMixin, FormViewMixin):
    form_class = UnnecessaryForm
    template_name = "users/includes/settings_form.html"
    url = reverse_lazy("users:settings_unnecessary")
    success_url = reverse_lazy("users:settings_unnecessary")

    def form_valid(self, form):
        form.save()
        return super().form_valid(form)


class SettingsJournal(SuperuserOnlyMixin, FormViewMixin):
    form_class = SettingsForm
    template_name = "users/includes/settings_form.html"
    url = reverse_lazy("users:settings_journal")
    success_url = reverse_lazy("users:settings_index")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["reload_site"] = True
        return context

    def form_valid(self, form):
        form.save()

        response = HttpResponseClientRedirect(self.success_url)

        _set_language_cookie(response, form.cleaned_data["lang"])

        return response
