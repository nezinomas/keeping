from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.contrib.staticfiles.management.commands import runserver
from django.http import HttpResponseNotModified


class AskEachTimeHandler(StaticFilesHandler):
    """Django sends a static file with no Cache-Control, so a browser may run its own
    old copy for days; with `no-cache` it asks, and an unchanged file answers 304."""

    def serve(self, request):
        # Django answers 304 to any later date too, an older file put back among them
        held = request.META.pop("HTTP_IF_MODIFIED_SINCE", "")
        response = super().serve(request)
        if response.headers["Last-Modified"] == held:
            response.close()
            response = HttpResponseNotModified()
        response.headers["Cache-Control"] = "no-cache"
        return response


class Command(runserver.Command):
    def get_handler(self, *args, **options):
        handler = super().get_handler(*args, **options)
        if isinstance(handler, StaticFilesHandler):
            return AskEachTimeHandler(handler.application)
        return handler
