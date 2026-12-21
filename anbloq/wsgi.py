"""
WSGI config for anbloq project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.0/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

from anbloq.persistent_storage import configure_runtime_storage

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'anbloq.settings')

application = get_wsgi_application()

from django.conf import settings

configure_runtime_storage(settings.MEDIA_ROOT, settings.ANBLOQ_LIBRARY_STORAGE_ROOT)
