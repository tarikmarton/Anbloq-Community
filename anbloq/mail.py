"""Django email backend for the Resend HTTP API.

Resend also offers SMTP, but several hosts (Railway below Pro, many VPS
providers) block outbound SMTP ports. The HTTPS API works everywhere and needs
no extra dependency.
"""

import json
import logging
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"


class ResendEmailBackend(BaseEmailBackend):
    def __init__(self, api_key=None, timeout=None, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.api_key = api_key or settings.RESEND_API_KEY
        self.timeout = timeout or getattr(settings, "EMAIL_TIMEOUT", None) or 10

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            try:
                if self._send(message):
                    sent += 1
            except Exception:
                if not self.fail_silently:
                    raise
                logger.exception("Resend rejected an email.")
        return sent

    def _payload(self, message):
        if message.attachments:
            raise ValueError("ResendEmailBackend does not send attachments.")
        payload = {
            "from": message.from_email or settings.DEFAULT_FROM_EMAIL,
            "to": list(message.to),
            "subject": message.subject,
            "text": message.body,
        }
        for alternative in getattr(message, "alternatives", []):
            content, mimetype = alternative[0], alternative[1]
            if mimetype == "text/html":
                payload["html"] = content
        if message.cc:
            payload["cc"] = list(message.cc)
        if message.bcc:
            payload["bcc"] = list(message.bcc)
        if message.reply_to:
            payload["reply_to"] = list(message.reply_to)
        if message.extra_headers:
            payload["headers"] = {
                str(key): str(value) for key, value in message.extra_headers.items()
            }
        return payload

    def _send(self, message):
        if not message.recipients():
            return False
        if not self.api_key:
            raise ValueError("RESEND_API_KEY is not configured.")
        request = Request(
            RESEND_API_URL,
            data=json.dumps(self._payload(message)).encode(),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                # Resend's edge rejects the default Python-urllib user agent.
                "User-Agent": "Anbloq/1.0 (Resend email backend)",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                response.read()
        except HTTPError as exc:
            detail = exc.read(500).decode(errors="replace")
            raise OSError(f"Resend returned HTTP {exc.code}: {detail}") from exc
        except URLError as exc:
            raise OSError(f"Resend could not be reached: {exc.reason}") from exc
        return True
