import mimetypes
from urllib.parse import quote

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404, HttpResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import cache_control

from ..services.model_services import ExpenseModelService


class Attachment(View):
    """An Expense's file, for the users of its journal alone."""

    # no_cache: a copy the browser kept would open after a logout
    @method_decorator(cache_control(private=True, no_cache=True))
    def get(self, request, name):
        held = ExpenseModelService(request.user).objects.filter(attachment=name)
        if not held.exists() or not default_storage.exists(name):
            raise Http404

        if not settings.MEDIA_ACCEL_PREFIX:
            return FileResponse(default_storage.open(name))

        content_type, _ = mimetypes.guess_type(name)
        response = HttpResponse(content_type=content_type or "application/octet-stream")
        # nginx unescapes the address, and a header holds no letter past latin-1
        response["X-Accel-Redirect"] = settings.MEDIA_ACCEL_PREFIX + quote(name)
        return response
