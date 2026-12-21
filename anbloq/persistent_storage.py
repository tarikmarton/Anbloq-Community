"""Resolve durable upload paths for hosts that attach a volume."""

from pathlib import Path
import os
import sys


VOLUME_MARKER_NAME = ".anbloq-volume-ok"
VOLUME_CANDIDATES = ("/data", "/app/data")


class PersistentStorageError(RuntimeError):
    """Raised when Railway is missing a writable media volume."""


def _env(environ, name, default=""):
    if environ is None:
        value = os.getenv(name)
    else:
        value = environ.get(name)
    if value is None:
        return default
    return str(value).strip()


def is_railway(environ=None):
    return bool(
        _env(environ, "RAILWAY_ENVIRONMENT")
        or _env(environ, "RAILWAY_ENVIRONMENT_ID")
        or _env(environ, "RAILWAY_PROJECT_ID")
    )


def railway_volume_mount(environ=None):
    return _env(environ, "RAILWAY_VOLUME_MOUNT_PATH")


def railway_public_host(environ=None):
    return _env(environ, "RAILWAY_PUBLIC_DOMAIN")


def detected_volume_mount(environ=None):
    mount = railway_volume_mount(environ)
    if mount:
        return mount
    if environ is not None:
        return ""
    for candidate in VOLUME_CANDIDATES:
        if os.path.ismount(candidate):
            return candidate
    return ""


def volume_media_root(mount):
    mount_path = Path(mount)
    if mount_path.name == "media":
        return mount_path
    return mount_path / "media"


def resolve_media_root(base_dir, environ=None):
    explicit = _env(environ, "DJANGO_MEDIA_ROOT")
    mount = detected_volume_mount(environ)
    if mount:
        if explicit and path_is_on_volume(explicit, mount):
            return Path(explicit)
        return volume_media_root(mount)
    if explicit:
        return Path(explicit)
    return Path(base_dir) / "media"


def resolve_library_root(base_dir, media_root, environ=None):
    explicit = _env(environ, "ANBLOQ_LIBRARY_STORAGE_ROOT")
    mount = detected_volume_mount(environ)
    if mount:
        if explicit and path_is_on_volume(explicit, mount):
            return Path(explicit)
        library_root = Path(mount) / "library"
        if _is_inside(library_root, Path(media_root)):
            return Path(mount) / ".library"
        return library_root
    if explicit:
        return Path(explicit)
    return Path(base_dir) / "library_files"


def path_is_on_volume(path, mount):
    if not mount:
        return False
    return _is_inside(path, mount)


def railway_storage_error(media_root, environ=None):
    if not is_railway(environ):
        return ""
    mount = detected_volume_mount(environ)
    if not mount:
        return (
            "This web service has no Railway volume. Postgres keeps database "
            "rows, not images. On the Anbloq web service click Volume → Add "
            "volume and set the mount path to /data. Do not attach that volume "
            "to Postgres. If migrate is followed immediately by gunicorn, "
            "clear Settings → Deploy → Custom Start Command so nixpacks.toml "
            "can run ensure_storage."
        )
    if not path_is_on_volume(media_root, mount):
        return (
            f"MEDIA_ROOT={media_root} is not inside the volume mounted at "
            f"{mount}. Uploaded images would be deleted on the next deploy. "
            "Set the web-service volume mount path to /data and remove "
            "DJANGO_MEDIA_ROOT if it still points at /app/media."
        )
    return ""


def configure_runtime_storage(media_root, library_root, environ=None, stream=None):
    media_path = Path(media_root)
    library_path = Path(library_root)
    _create_directory(media_path, "MEDIA_ROOT")
    _create_directory(library_path, "ANBLOQ_LIBRARY_STORAGE_ROOT")
    report = storage_report(media_path, library_path, environ)
    if stream is None:
        stream = sys.stdout
    if is_railway(environ) or detected_volume_mount(environ):
        print(report, file=stream, flush=True)
    error = railway_storage_error(media_path, environ)
    if error:
        raise PersistentStorageError(error)
    if is_railway(environ):
        print(_volume_marker_message(media_path), file=stream, flush=True)
    return report


def storage_report(media_root, library_root, environ=None):
    mount = detected_volume_mount(environ)
    injected = railway_volume_mount(environ) or "(unset)"
    mount_path = Path(mount) if mount else None
    is_mountpoint = bool(mount_path and os.path.ismount(os.fspath(mount_path)))
    lines = [
        f"MEDIA_ROOT={media_root}",
        f"ANBLOQ_LIBRARY_STORAGE_ROOT={library_root}",
        f"RAILWAY_VOLUME_MOUNT_PATH={injected}",
        f"detected_volume_mount={mount or '(none)'}",
        f"volume_is_mountpoint={is_mountpoint}",
    ]
    if is_railway(environ) and mount and path_is_on_volume(media_root, mount):
        lines.append("Uploaded media is stored on the Railway volume.")
    return "\n".join(lines)


def _create_directory(path, label):
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PersistentStorageError(
            f"Cannot create {label} at {path}. If this is a Railway volume, set "
            f"RAILWAY_RUN_UID=0 on the web service. {exc}"
        ) from exc


def _volume_marker_message(media_root):
    marker = Path(media_root) / VOLUME_MARKER_NAME
    if marker.exists():
        return "Volume still has files from a previous deploy."
    try:
        marker.write_text("anbloq\n", encoding="utf-8")
    except OSError as exc:
        raise PersistentStorageError(
            f"The volume is mounted but not writable at {media_root}. Set "
            f"RAILWAY_RUN_UID=0 on the web service. {exc}"
        ) from exc
    return (
        "Wrote a volume marker. After the next deploy the logs must say that "
        "the volume still has files from a previous deploy."
    )


def _is_inside(path, parent):
    candidate = Path(path)
    root = Path(parent)
    if candidate == root:
        return True
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False
