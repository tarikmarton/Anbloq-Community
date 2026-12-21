"""Bound upload bytes while streaming, before writing large temporary files."""

from django.conf import settings
from django.core.exceptions import RequestDataTooBig, TooManyFilesSent
from django.core.files.uploadhandler import FileUploadHandler


class BoundedUploadHandler(FileUploadHandler):
    def __init__(self, request=None):
        super().__init__(request)
        self.total_bytes = 0
        self.file_count = 0
        self.limit = (
            settings.ANBLOQ_LIBRARY_UPLOAD_TOTAL_BYTES
            if request and request.path == "/library/upload/"
            else settings.ANBLOQ_UPLOAD_TOTAL_BYTES
        )

    def new_file(self, *args, **kwargs):
        super().new_file(*args, **kwargs)
        self.file_count += 1
        if self.file_count > settings.DATA_UPLOAD_MAX_NUMBER_FILES:
            raise TooManyFilesSent("Too many uploaded files.")

    def receive_data_chunk(self, raw_data, start):
        self.total_bytes += len(raw_data)
        if self.total_bytes > self.limit:
            raise RequestDataTooBig("Upload exceeds the request limit.")
        return raw_data

    def file_complete(self, file_size):
        user = getattr(self.request, "user", None)
        if user and user.is_authenticated and not self.request.path.startswith(("/library/", "/premium/")):
            from .ratelimit import consume_rate_limit
            if consume_rate_limit(f"public-upload-bytes:{user.pk}", settings.ANBLOQ_PUBLIC_UPLOAD_DAILY_BYTES, 86400, amount=file_size):
                raise RequestDataTooBig("Daily media upload limit reached.")
        return None
