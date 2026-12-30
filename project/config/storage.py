from pathlib import Path

from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage


class VersionedStaticFilesStorage(StaticFilesStorage):
    """A changed file a page names gets a new address, so the browser's old copy is
    never run; what a stylesheet names keeps its own, and `runserver`'s `no-cache`."""

    def url(self, name):
        url = super().url(name)
        found = Path(finders.find(name) or "")
        if found.is_file():
            url = f"{url}?v={found.stat().st_mtime_ns}"
        return url
