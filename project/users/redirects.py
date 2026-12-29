from django.shortcuts import redirect
from django.utils.cache import patch_vary_headers
from django_htmx.http import HttpResponseClientRedirect


def redirect_the_browser(request, url):
    """Send the whole browser to `url`, after an htmx request too: a plain redirect
    would draw that page in the request's target."""
    response = redirect(url)
    if request.htmx:
        response = HttpResponseClientRedirect(url)

    # unnamed, the browser's cache hands Back the empty htmx answer
    patch_vary_headers(response, ["HX-Request"])
    return response
