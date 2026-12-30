from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import resolve_url
from django.utils import translation

from .redirects import redirect_the_browser


class HtmxLoginRequiredMiddleware(LoginRequiredMiddleware):
    """An htmx request with no session takes the whole browser to the login page, and
    after the login back to the page it was sent from."""

    def handle_no_permission(self, request, view_func):
        url = super().handle_no_permission(request, view_func).url
        if request.htmx:
            url = self._login_url(request, view_func)

        return redirect_the_browser(request, url)

    def _login_url(self, request, view_func):
        login_url = resolve_url(self.get_login_url(view_func))
        page = request.htmx.current_url_abs_path
        if not page:
            return login_url

        field = self.get_redirect_field_name(view_func)
        return redirect_to_login(page, login_url, field).url


class JournalLanguageMiddleware:
    """A logged-in user reads their journal's language, not the cookie's."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.user.is_authenticated:
            return self.get_response(request)

        lang = request.user.journal.lang
        translation.activate(lang)
        request.LANGUAGE_CODE = lang

        return self.get_response(request)
