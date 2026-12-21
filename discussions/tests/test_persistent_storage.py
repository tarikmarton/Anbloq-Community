from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, override_settings

from anbloq.persistent_storage import (
    PersistentStorageError,
    configure_runtime_storage,
    detected_volume_mount,
    is_railway,
    path_is_on_volume,
    resolve_library_root,
    resolve_media_root,
)
from anbloq.urls import serve_public_media


class PersistentStoragePathTests(SimpleTestCase):
    def test_local_defaults_stay_inside_the_project(self):
        env = {}
        self.assertFalse(is_railway(env))
        self.assertEqual(resolve_media_root("/app", env), Path("/app/media"))
        self.assertEqual(
            resolve_library_root("/app", Path("/app/media"), env),
            Path("/app/library_files"),
        )

    def test_railway_volume_at_data_nests_media_and_library(self):
        env = {
            "RAILWAY_ENVIRONMENT": "production",
            "RAILWAY_VOLUME_MOUNT_PATH": "/data",
        }
        media_root = resolve_media_root("/app", env)
        self.assertTrue(is_railway(env))
        self.assertEqual(media_root, Path("/data/media"))
        self.assertEqual(
            resolve_library_root("/app", media_root, env),
            Path("/data/library"),
        )
        self.assertTrue(path_is_on_volume(media_root, "/data"))

    def test_railway_volume_named_media_uses_the_mount_directly(self):
        env = {"RAILWAY_VOLUME_MOUNT_PATH": "/app/media"}
        media_root = resolve_media_root("/app", env)
        self.assertEqual(media_root, Path("/app/media"))
        self.assertEqual(
            resolve_library_root("/app", media_root, env),
            Path("/app/media/.library"),
        )
        self.assertTrue(path_is_on_volume(media_root, "/app/media"))

    def test_stale_app_media_root_is_ignored_when_a_volume_exists(self):
        env = {
            "DJANGO_MEDIA_ROOT": "/app/media",
            "RAILWAY_VOLUME_MOUNT_PATH": "/data",
        }
        self.assertEqual(resolve_media_root("/app", env), Path("/data/media"))

    def test_explicit_media_root_on_the_volume_is_kept(self):
        env = {
            "DJANGO_MEDIA_ROOT": "/data/uploads",
            "RAILWAY_VOLUME_MOUNT_PATH": "/data",
        }
        self.assertEqual(resolve_media_root("/app", env), Path("/data/uploads"))

    def test_explicit_library_root_off_the_volume_is_ignored(self):
        env = {
            "ANBLOQ_LIBRARY_STORAGE_ROOT": "/custom/library",
            "RAILWAY_VOLUME_MOUNT_PATH": "/data",
        }
        self.assertEqual(
            resolve_library_root("/app", Path("/data/media"), env),
            Path("/data/library"),
        )

    def test_env_dict_does_not_probe_the_host_filesystem(self):
        self.assertEqual(detected_volume_mount({}), "")

    def test_missing_env_var_still_uses_a_mounted_data_directory(self):
        with patch(
            "anbloq.persistent_storage.railway_volume_mount",
            return_value="",
        ), patch(
            "anbloq.persistent_storage.os.path.ismount",
            side_effect=lambda path: path == "/data",
        ):
            self.assertEqual(detected_volume_mount(), "/data")
            self.assertEqual(resolve_media_root("/app"), Path("/data/media"))


class ServePublicMediaTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().get("/media/posts/trace.webp")

    def test_hidden_and_library_paths_are_not_served(self):
        with self.assertRaises(Http404):
            serve_public_media(self.request, ".library/secret.bin", document_root="/tmp")
        with self.assertRaises(Http404):
            serve_public_media(self.request, "library/secret.bin", document_root="/tmp")

    def test_html_and_svg_paths_are_not_served(self):
        with TemporaryDirectory() as temp_dir:
            html_path = Path(temp_dir) / "note.html"
            html_path.write_text("<html><p>note</p></html>")
            svg_path = Path(temp_dir) / "icon.svg"
            svg_path.write_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>")
            with self.assertRaises(Http404):
                serve_public_media(self.request, "note.html", document_root=temp_dir)
            with self.assertRaises(Http404):
                serve_public_media(self.request, "icon.svg", document_root=temp_dir)

    def test_private_premium_files_are_not_public_media(self):
        with TemporaryDirectory() as temp_dir:
            premium_dir = Path(temp_dir) / "premium" / "1" / "uploads"
            premium_dir.mkdir(parents=True)
            stored = premium_dir / "notes.pdf"
            stored.write_bytes(b"%PDF-1.4\n%\n")
            with self.assertRaises(Http404):
                serve_public_media(self.request, "premium/1/uploads/notes.pdf", document_root=temp_dir)


class EnsureStorageCommandTests(SimpleTestCase):
    def test_railway_without_a_volume_stops_startup(self):
        with TemporaryDirectory() as temp_dir:
            media_root = Path(temp_dir) / "media"
            library_root = Path(temp_dir) / "library"
            with override_settings(
                MEDIA_ROOT=media_root,
                ANBLOQ_LIBRARY_STORAGE_ROOT=library_root,
            ), patch(
                "anbloq.persistent_storage.is_railway",
                return_value=True,
            ), patch(
                "anbloq.persistent_storage.detected_volume_mount",
                return_value="",
            ):
                with self.assertRaises(CommandError):
                    call_command("ensure_storage")

    def test_railway_volume_keeps_a_marker(self):
        with TemporaryDirectory() as temp_dir:
            mount = Path(temp_dir) / "data"
            media_root = mount / "media"
            library_root = mount / "library"
            with override_settings(
                MEDIA_ROOT=media_root,
                ANBLOQ_LIBRARY_STORAGE_ROOT=library_root,
            ), patch(
                "anbloq.persistent_storage.is_railway",
                return_value=True,
            ), patch(
                "anbloq.persistent_storage.detected_volume_mount",
                return_value=str(mount),
            ):
                call_command("ensure_storage")
                call_command("ensure_storage")
            self.assertTrue((media_root / ".anbloq-volume-ok").is_file())

    def test_runtime_storage_logs_the_volume_path(self):
        with TemporaryDirectory() as temp_dir:
            mount = Path(temp_dir) / "data"
            media_root = mount / "media"
            library_root = mount / "library"
            stream = StringIO()
            with patch(
                "anbloq.persistent_storage.is_railway",
                return_value=True,
            ), patch(
                "anbloq.persistent_storage.detected_volume_mount",
                return_value=str(mount),
            ), patch(
                "anbloq.persistent_storage.railway_volume_mount",
                return_value="/data",
            ):
                configure_runtime_storage(media_root, library_root, stream=stream)
            output = stream.getvalue()
            self.assertIn(f"MEDIA_ROOT={media_root}", output)
            self.assertIn("RAILWAY_VOLUME_MOUNT_PATH=/data", output)
            self.assertIn("Uploaded media is stored on the Railway volume.", output)
            self.assertTrue((media_root / ".anbloq-volume-ok").is_file())

    def test_runtime_storage_without_a_volume_raises(self):
        with TemporaryDirectory() as temp_dir:
            with patch(
                "anbloq.persistent_storage.is_railway",
                return_value=True,
            ), patch(
                "anbloq.persistent_storage.detected_volume_mount",
                return_value="",
            ):
                with self.assertRaises(PersistentStorageError):
                    configure_runtime_storage(
                        Path(temp_dir) / "media",
                        Path(temp_dir) / "library",
                        stream=StringIO(),
                    )
