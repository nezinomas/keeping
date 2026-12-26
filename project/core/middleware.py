class PrivateResponsesMiddleware:
    """An answer may be one user's own, so one whose view set no Cache-Control is
    marked private: Cloudflare keeps an address by its file extension, and would hand
    an attachment's login redirect or 404 to its owner in place of the image."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Cache-Control", "private")
        return response
