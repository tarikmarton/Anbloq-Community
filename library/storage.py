import os

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateLibraryStorage(FileSystemStorage):
    """Filesystem storage with no public URL.

    Library files are only opened through permission-checked Django views.
    Reading the location dynamically also keeps override_settings useful in tests.
    """

    def __init__(self):
        super().__init__(location=None, base_url=None)

    @property
    def base_location(self):
        return settings.ANBLOQ_LIBRARY_STORAGE_ROOT

    @property
    def location(self):
        return os.path.abspath(os.fspath(self.base_location))

    @property
    def base_url(self):
        return None

    def url(self, name):
        raise ValueError("Private library files do not have public URLs.")


library_storage = PrivateLibraryStorage()
