import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from billing.entitlements import user_has_premium
from anbloq.seo import absolute_url
from .access import owner_can_share

from .forms import FolderForm, MoveForm, NoteForm, RenameForm, ShareForm, UploadForm
from .models import (
    LibraryFile,
    LibraryFolder,
    LibraryShare,
)
from .notes import NoteConflict, read_note, save_note
from .permissions import (
    folder_ancestor_ids,
    link_share_contains_file,
    link_share_contains_folder,
    user_can_edit_file,
    user_can_edit_folder,
    user_can_view_file,
    user_can_view_folder,
)
from .services import (
    StorageLimitExceeded,
    build_breadcrumbs,
    move_item,
    permanently_delete_item,
    restore_item,
    storage_snapshot,
    store_uploads,
    trash_item,
)


LIBRARY_SCOPES = {"mine", "recent", "favorites", "shared", "trash", "storage"}
LIBRARY_LAYOUTS = {"list", "grid"}
LIBRARY_SORTS = {"name", "type", "modified"}
LIBRARY_TYPE_FILTERS = {"images", "videos", "documents", "notes", "pdfs", "audio", "other"}
logger = logging.getLogger(__name__)


def _item(kind, pk):
    if kind == "folder":
        return get_object_or_404(
            LibraryFolder.objects.select_related("owner", "parent"), pk=pk
        )
    if kind == "file":
        return get_object_or_404(
            LibraryFile.objects.select_related("owner", "folder"), pk=pk
        )
    raise Http404


def _owned_item(request, kind, pk):
    item = _item(kind, pk)
    if item.owner_id != request.user.id:
        raise Http404
    return item


def _editable_item(request, kind, pk):
    item = _item(kind, pk)
    allowed = (
        user_can_edit_folder(request.user, item)
        if isinstance(item, LibraryFolder)
        else user_can_edit_file(request.user, item)
    )
    if not allowed:
        raise Http404
    return item


def _file_type_query(selected_type):
    if selected_type == "notes":
        return Q(is_note=True)
    if selected_type == "images":
        return Q(mime_type__startswith="image/")
    if selected_type == "videos":
        return Q(mime_type__startswith="video/")
    if selected_type == "audio":
        return Q(mime_type__startswith="audio/")
    if selected_type == "pdfs":
        return Q(mime_type="application/pdf")
    if selected_type == "documents":
        return Q(mime_type__startswith="text/") | Q(
            mime_type__in={
                "application/msword",
                "application/rtf",
                "application/vnd.oasis.opendocument.text",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            }
        )
    if selected_type == "other":
        return ~(
            Q(mime_type__startswith="image/")
            | Q(mime_type__startswith="video/")
            | Q(mime_type__startswith="audio/")
            | Q(mime_type__startswith="text/")
            | Q(mime_type="application/pdf")
        )
    return Q()


def _order_entries(folders, files, selected_sort):
    if selected_sort == "modified":
        return folders.order_by("-updated_at", "name"), files.order_by(
            "-updated_at", "name"
        )
    if selected_sort == "type":
        return folders.order_by(Lower("name")), files.order_by(
            "mime_type", Lower("name")
        )
    return folders.order_by(Lower("name")), files.order_by(Lower("name"))


def _paginate(queryset, page_number):
    page_size = max(12, min(getattr(settings, "ANBLOQ_LIBRARY_PAGE_SIZE", 48), 100))
    return Paginator(queryset, page_size).get_page(page_number)


def _attach_item_context(request, items):
    items = list(items)
    for item in items:
        is_folder = isinstance(item, LibraryFolder)
        item.library_kind = "folder" if is_folder else "file"
        item.is_owner = item.owner_id == request.user.id
        if is_folder:
            item.open_url = reverse("library:folder", args=[item.id])
        else:
            route = (
                "library:edit_note" if item.is_note and item.is_owner and not item.is_trashed
                else "library:preview"
            )
            item.open_url = reverse(route, args=[item.id])
        item.can_edit = (
            user_can_edit_folder(request.user, item)
            if is_folder
            else user_can_edit_file(request.user, item)
        )
        if item.is_owner:
            link_share = item.shares.filter(link_token__isnull=False).order_by("-created_at").first()
            item.link_share = link_share
            item.share_url = (
                absolute_url(request,
                    reverse("library:shared", kwargs={"token": link_share.link_token})
                )
                if link_share
                else ""
            )
            item.user_share_count = item.shares.filter(
                shared_with__isnull=False
            ).count()
    return items


def _query_url(request, **updates):
    query = request.GET.copy()
    for key, value in updates.items():
        if value in (None, ""):
            query.pop(key, None)
        else:
            query[key] = value
    encoded = query.urlencode()
    return f"{request.path}?{encoded}" if encoded else request.path


def _redirect_back(request, fallback="library:index"):
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(
        target,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(target)
    return redirect(fallback)


@login_required
@require_safe
def index(request, folder_id=None):
    if not user_has_premium(request.user):
        files = LibraryFile.objects.filter(owner=request.user).order_by("name")
        from premium_tools.models import PremiumUpload
        return render(request, "library/upgrade.html", {
            "existing_files": _paginate(files, request.GET.get("page")),
            "legacy_uploads": PremiumUpload.objects.filter(user=request.user)[:100],
        })
    selected_scope = request.GET.get("scope", "mine")
    if selected_scope not in LIBRARY_SCOPES:
        selected_scope = "mine"
    selected_layout = request.GET.get("layout", "list")
    if selected_layout not in LIBRARY_LAYOUTS:
        selected_layout = "list"
    requested_sort = request.GET.get("sort")
    selected_sort = requested_sort or "name"
    if selected_sort not in LIBRARY_SORTS:
        selected_sort = "name"
    selected_type = request.GET.get("type", "")
    if selected_type not in LIBRARY_TYPE_FILTERS:
        selected_type = ""
    query = request.GET.get("q", "").strip()[:160]

    current_folder = None
    folder_owner = request.user
    if folder_id:
        current_folder = get_object_or_404(
            LibraryFolder.objects.select_related("owner", "parent"),
            pk=folder_id,
            trashed_at__isnull=True,
        )
        if not user_can_view_folder(request.user, current_folder):
            raise Http404
        folder_owner = current_folder.owner
        LibraryFolder.objects.filter(pk=current_folder.pk).update(
            last_opened_at=timezone.now()
        )
        selected_scope = "mine"
    elif selected_scope == "storage" and query:
        selected_scope = "mine"

    folders = LibraryFolder.objects.none()
    files = LibraryFile.objects.none()
    if current_folder:
        folders = LibraryFolder.objects.filter(
            owner=folder_owner,
            parent=current_folder,
            trashed_at__isnull=True,
        ).select_related("owner", "parent")
        files = LibraryFile.objects.filter(
            owner=folder_owner,
            folder=current_folder,
            trashed_at__isnull=True,
        ).select_related("owner", "folder")
    elif selected_scope == "mine":
        folders = LibraryFolder.objects.filter(
            owner=request.user,
            parent__isnull=True,
            trashed_at__isnull=True,
        ).select_related("owner", "parent")
        files = LibraryFile.objects.filter(
            owner=request.user,
            folder__isnull=True,
            trashed_at__isnull=True,
        ).select_related("owner", "folder")
    elif selected_scope == "recent":
        files = LibraryFile.objects.filter(
            owner=request.user,
            trashed_at__isnull=True,
            last_opened_at__isnull=False,
        ).select_related("owner", "folder")
        if not requested_sort:
            selected_sort = "modified"
    elif selected_scope == "favorites":
        folders = LibraryFolder.objects.filter(
            owner=request.user,
            is_favorite=True,
            trashed_at__isnull=True,
        ).select_related("owner", "parent")
        files = LibraryFile.objects.filter(
            owner=request.user,
            is_favorite=True,
            trashed_at__isnull=True,
        ).select_related("owner", "folder")
    elif selected_scope == "shared":
        shares = LibraryShare.objects.filter(shared_with=request.user)
        folders = LibraryFolder.objects.filter(
            shares__in=shares,
            trashed_at__isnull=True,
        ).select_related("owner", "parent").distinct()
        files = LibraryFile.objects.filter(
            shares__in=shares,
            trashed_at__isnull=True,
        ).select_related("owner", "folder").distinct()
    elif selected_scope == "trash":
        folders = (
            LibraryFolder.objects.filter(
                owner=request.user,
                trashed_at__isnull=False,
            )
            .exclude(parent__trash_batch=F("trash_batch"))
            .select_related("owner", "parent")
        )
        files = (
            LibraryFile.objects.filter(
                owner=request.user,
                trashed_at__isnull=False,
            )
            .exclude(folder__trash_batch=F("trash_batch"))
            .select_related("owner", "folder")
        )

    if query and selected_scope != "storage":
        if selected_scope == "mine" and not current_folder:
            folders = LibraryFolder.objects.filter(
                owner=request.user,
                trashed_at__isnull=True,
            ).select_related("owner", "parent")
            files = LibraryFile.objects.filter(
                owner=request.user,
                trashed_at__isnull=True,
            ).select_related("owner", "folder")
        folders = folders.filter(name__icontains=query)
        files = files.filter(
            Q(name__icontains=query) | Q(mime_type__icontains=query)
        )

    if selected_type:
        folders = LibraryFolder.objects.none()
        files = files.filter(_file_type_query(selected_type))

    if selected_scope == "recent" and selected_sort == "modified":
        folders = folders.order_by(Lower("name"))
        files = files.order_by("-last_opened_at", Lower("name"))
    else:
        folders, files = _order_entries(folders, files, selected_sort)
    folder_page = _paginate(folders, request.GET.get("page"))
    file_page = _paginate(files, request.GET.get("page"))
    folder_items = _attach_item_context(request, folder_page.object_list)
    file_items = _attach_item_context(request, file_page.object_list)

    snapshot = storage_snapshot(request.user)
    favorite_files = _attach_item_context(
        request,
        LibraryFile.objects.filter(
            owner=request.user,
            trashed_at__isnull=True,
            is_favorite=True,
        )
        .select_related("owner", "folder")
        .order_by("-updated_at")[:6],
    )
    destination_folders = LibraryFolder.objects.filter(
        owner=request.user,
        trashed_at__isnull=True,
    ).order_by(Lower("name"))

    breadcrumbs = build_breadcrumbs(current_folder) if current_folder else []
    if current_folder and folder_owner != request.user:
        shared_ids = set(LibraryShare.objects.filter(
            shared_with=request.user,
            folder_id__in=folder_ancestor_ids(current_folder),
        ).values_list("folder_id", flat=True))
        first_shared = next(
            (index for index, folder in enumerate(breadcrumbs) if folder.id in shared_ids),
            len(breadcrumbs),
        )
        breadcrumbs = breadcrumbs[first_shared:]
    creation_folder = (
        current_folder
        if (
            current_folder
            and current_folder.owner_id == request.user.id
            and user_can_edit_folder(request.user, current_folder)
        )
        else None
    )
    context = {
        "current_folder": current_folder,
        "creation_folder": creation_folder,
        "new_note_url": (
            reverse("library:create_note_in_folder", args=[creation_folder.pk])
            if creation_folder else reverse("library:create_note")
        ),
        "breadcrumbs": breadcrumbs,
        "folder_items": folder_items,
        "file_items": file_items,
        "folder_page": folder_page,
        "file_page": file_page,
        "pagination_page": max(folder_page.number, file_page.number),
        "pagination_previous": max(
            1, max(folder_page.number, file_page.number) - 1
        ),
        "pagination_next": max(folder_page.number, file_page.number) + 1,
        "destination_folders": destination_folders,
        "selected_scope": selected_scope,
        "selected_layout": selected_layout,
        "selected_sort": selected_sort,
        "selected_type": selected_type,
        "selected_query": query,
        "storage": snapshot,
        "favorite_files": favorite_files,
        "list_url": _query_url(request, layout="list", page=None),
        "grid_url": _query_url(request, layout="grid", page=None),
        "clear_search_url": _query_url(request, q=None, type=None, page=None),
        "show_favorite_files": (
            selected_scope == "mine"
            and not current_folder
            and not query
            and not selected_type
            and bool(favorite_files)
        ),
        "is_trash": selected_scope == "trash",
        "is_storage": selected_scope == "storage",
    }
    return render(request, "library/index.html", context)


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def note_editor(request, folder_id=None, file_id=None):
    note = None
    folder = None
    if file_id:
        note = get_object_or_404(
            LibraryFile.objects.select_related("folder"),
            pk=file_id, owner=request.user, is_note=True, trashed_at__isnull=True,
        )
        folder = note.folder
    elif folder_id:
        folder = get_object_or_404(
            LibraryFolder, pk=folder_id, owner=request.user, trashed_at__isnull=True,
        )

    conflict = False
    if request.method == "POST":
        form = NoteForm(request.POST)
        if form.is_valid():
            try:
                saved = save_note(
                    request.user, folder=folder, note_id=file_id, **form.cleaned_data,
                )
            except (LibraryFile.DoesNotExist, LibraryFolder.DoesNotExist) as exc:
                raise Http404 from exc
            except NoteConflict as exc:
                conflict = True
                form.add_error(None, exc)
            except ValidationError as exc:
                form.add_error(None, exc)
            except OSError:
                logger.exception("Could not write Library note")
                form.add_error(None, _("Could not save the note. Try again."))
            else:
                messages.success(request, _("Note saved."))
                return redirect("library:edit_note", file_id=saved.pk)
    elif note:
        try:
            content = read_note(note)
        except (FileNotFoundError, UnicodeDecodeError) as exc:
            raise Http404 from exc
        form = NoteForm(initial={
            "name": note.name, "content": content, "revision": note.updated_at.isoformat(),
        })
        if request.method == "GET":
            LibraryFile.objects.filter(pk=note.pk).update(last_opened_at=timezone.now())
    else:
        form = NoteForm()

    return render(request, "library/note_editor.html", {
        "form": form, "note": note, "folder": folder, "conflict": conflict,
        "back_url": reverse("library:folder", args=[folder.pk]) if folder else reverse("library:index"),
    }, status=409 if conflict else 200)


@require_POST
@login_required
def create_folder(request):
    parent = None
    if request.POST.get("parent"):
        parent = get_object_or_404(
            LibraryFolder,
            pk=request.POST["parent"],
            owner=request.user,
            trashed_at__isnull=True,
        )
    form = FolderForm(request.POST, owner=request.user, parent=parent)
    if form.is_valid():
        if LibraryFolder.objects.filter(owner=request.user).count() + LibraryFile.objects.filter(owner=request.user).count() >= settings.ANBLOQ_LIBRARY_MAX_ITEMS:
            messages.error(request, _("Your Library has reached its item limit."))
            return redirect("library:index")
        LibraryFolder.objects.create(
            owner=request.user,
            parent=parent,
            name=form.cleaned_data["name"],
        )
        messages.success(request, _("Folder created."))
    else:
        messages.error(request, form.errors.as_text())
    return redirect(
        "library:folder" if parent else "library:index",
        **({"folder_id": parent.id} if parent else {}),
    )


@require_POST
@login_required
def upload(request):
    folder = None
    if request.POST.get("folder"):
        folder = get_object_or_404(
            LibraryFolder,
            pk=request.POST["folder"],
            owner=request.user,
            trashed_at__isnull=True,
        )
    form = UploadForm(request.POST, request.FILES)
    if form.is_valid():
        try:
            created = store_uploads(
                request.user,
                form.cleaned_data["files"],
                folder=folder,
            )
        except (StorageLimitExceeded, ValidationError) as exc:
            errors = exc.messages
        else:
            messages.success(
                request,
                _("%(count)s file(s) uploaded.") % {"count": len(created)},
            )
            target = (
                reverse("library:folder", kwargs={"folder_id": folder.id})
                if folder
                else reverse("library:index")
            )
            if request.headers.get("x-requested-with") == "XMLHttpRequest":
                return JsonResponse({"ok": True, "redirect": target})
            return redirect(target)
    else:
        errors = [
            message
            for field_errors in form.errors.values()
            for message in field_errors
        ]
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": False, "errors": errors}, status=400)
    for error in errors:
        messages.error(request, error)
    return redirect(
        "library:folder" if folder else "library:index",
        **({"folder_id": folder.id} if folder else {}),
    )


@require_POST
@login_required
def rename_item(request, kind, pk):
    item = _editable_item(request, kind, pk)
    form = RenameForm(request.POST, item=item)
    if form.is_valid():
        item.name = form.cleaned_data["name"]
        item.save(update_fields=("name", "updated_at"))
        messages.success(request, _("Item renamed."))
    else:
        messages.error(request, form.errors.as_text())
    return _redirect_back(request)


@require_POST
@login_required
def move_library_item(request, kind, pk):
    item = _owned_item(request, kind, pk)
    form = MoveForm(request.POST, owner=request.user, item=item)
    if form.is_valid():
        try:
            move_item(item, form.cleaned_data["destination"])
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, _("Item moved."))
    else:
        messages.error(request, form.errors.as_text())
    return _redirect_back(request)


@require_POST
@login_required
def trash_library_item(request, kind, pk):
    item = _owned_item(request, kind, pk)
    if not item.is_trashed:
        trash_item(item)
        messages.success(request, _("Item moved to the trash."))
    return _redirect_back(request)


@require_POST
@login_required
def restore_library_item(request, kind, pk):
    item = _owned_item(request, kind, pk)
    if item.is_trashed:
        restore_item(item)
        messages.success(request, _("Item restored."))
    return _redirect_back(request, f"{reverse('library:index')}?scope=trash")


@require_POST
@login_required
def delete_library_item(request, kind, pk):
    item = _owned_item(request, kind, pk)
    if not item.is_trashed:
        raise PermissionDenied
    permanently_delete_item(item)
    messages.success(request, _("Item permanently deleted."))
    return redirect(f"{reverse('library:index')}?scope=trash")


@require_POST
@login_required
def toggle_favorite(request, kind, pk):
    item = _owned_item(request, kind, pk)
    item.is_favorite = not item.is_favorite
    item.save(update_fields=("is_favorite", "updated_at"))
    messages.success(
        request,
        _("Favorite updated."),
    )
    return _redirect_back(request)


@require_POST
@login_required
def share_item(request, kind, pk):
    item = _owned_item(request, kind, pk)
    form = ShareForm(request.POST, owner=request.user)
    if form.is_valid():
        target = {"folder": item} if isinstance(item, LibraryFolder) else {"file": item}
        permission = form.cleaned_data["permission"]
        if form.recipient_user:
            LibraryShare.objects.update_or_create(
                owner=request.user,
                shared_with=form.recipient_user,
                **target,
                defaults={"permission": permission},
            )
            messages.success(
                request,
                _("Item shared with @%(username)s.")
                % {"username": form.recipient_user.get_username()},
            )
        if form.cleaned_data["create_link"]:
            link_share = item.shares.filter(link_token__isnull=False).first()
            if link_share:
                link_share.permission = LibraryShare.Permission.VIEW
                link_share.save(update_fields=("permission", "updated_at"))
            else:
                link_share = LibraryShare.objects.create(
                    owner=request.user,
                    link_token=LibraryShare.new_link_token(),
                    permission=LibraryShare.Permission.VIEW,
                    **target,
                )
            messages.success(
                request,
                _("Share link created. Copy it from the item menu."),
            )
    else:
        messages.error(request, form.errors.as_text())
    return _redirect_back(request)


@require_POST
@login_required
def revoke_link(request, kind, pk):
    item = _owned_item(request, kind, pk)
    item.shares.filter(link_token__isnull=False).delete()
    messages.success(request, _("Share link removed."))
    return _redirect_back(request)


def _secure_file_response(library_file, *, as_attachment):
    if not library_file.file or not library_file.file.storage.exists(
        library_file.file.name
    ):
        raise Http404
    safe_inline = library_file.preview_kind in {"image", "pdf", "video", "audio"}
    response = FileResponse(
        library_file.file.open("rb"),
        as_attachment=as_attachment or not safe_inline,
        filename=library_file.name,
        content_type=library_file.mime_type or "application/octet-stream",
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


@login_required
@require_safe
def preview(request, file_id):
    library_file = get_object_or_404(
        LibraryFile.objects.select_related("owner", "folder"), pk=file_id
    )
    if not user_can_view_file(request.user, library_file):
        raise Http404
    LibraryFile.objects.filter(pk=library_file.pk).update(last_opened_at=timezone.now())
    text_content = ""
    if library_file.preview_kind == "text":
        with library_file.file.open("rb") as source:
            text_content = source.read(
                getattr(settings, "ANBLOQ_LIBRARY_TEXT_PREVIEW_BYTES", 1024 * 1024)
            ).decode("utf-8", errors="replace")
    return render(
        request,
        "library/preview.html",
        {
            "library_file": library_file,
            "text_content": text_content,
            "back_to_folder": library_file.folder_id and user_can_view_folder(request.user, library_file.folder),
            "stream_url": reverse(
                "library:stream", kwargs={"file_id": library_file.id}
            ),
            "download_url": reverse(
                "library:download", kwargs={"file_id": library_file.id}
            ),
        },
    )


@xframe_options_sameorigin
@login_required
@require_safe
def stream(request, file_id):
    library_file = get_object_or_404(
        LibraryFile.objects.select_related("owner", "folder"), pk=file_id
    )
    if not user_can_view_file(request.user, library_file):
        raise Http404
    return _secure_file_response(library_file, as_attachment=False)


@login_required
@require_safe
def download(request, file_id):
    library_file = get_object_or_404(
        LibraryFile.objects.select_related("owner", "folder"), pk=file_id
    )
    if not user_can_view_file(request.user, library_file):
        raise Http404
    return _secure_file_response(library_file, as_attachment=True)


def _link_share(token):
    share = get_object_or_404(
        LibraryShare.objects.select_related(
            "owner", "folder", "folder__parent", "file", "file__folder"
        ),
        link_token=token,
    )
    target = share.folder or share.file
    if not target or target.is_trashed or not owner_can_share(share.owner):
        raise Http404
    return share


@require_safe
def shared(request, token, folder_id=None):
    share = _link_share(token)
    current_folder = None
    shared_file = None
    if share.file_id:
        if folder_id:
            raise Http404
        shared_file = share.file
    else:
        current_folder = share.folder
        if folder_id:
            current_folder = get_object_or_404(
                LibraryFolder.objects.select_related("owner", "parent"),
                pk=folder_id,
                trashed_at__isnull=True,
            )
            if not link_share_contains_folder(share, current_folder):
                raise Http404

    folders = []
    files = []
    if current_folder:
        folders = LibraryFolder.objects.filter(
            owner=share.owner,
            parent=current_folder,
            trashed_at__isnull=True,
        ).order_by(Lower("name"))
        files = LibraryFile.objects.filter(
            owner=share.owner,
            folder=current_folder,
            trashed_at__isnull=True,
        ).order_by(Lower("name"))
    return render(
        request,
        "library/shared.html",
        {
            "share": share,
            "shared_file": shared_file,
            "current_folder": current_folder,
            "folders": folders,
            "files": files,
        },
    )


@require_safe
def shared_preview(request, token, file_id):
    share = _link_share(token)
    library_file = get_object_or_404(
        LibraryFile.objects.select_related("owner", "folder"),
        pk=file_id,
        trashed_at__isnull=True,
    )
    if not link_share_contains_file(share, library_file):
        raise Http404
    text_content = ""
    if library_file.preview_kind == "text":
        with library_file.file.open("rb") as source:
            text_content = source.read(
                getattr(settings, "ANBLOQ_LIBRARY_TEXT_PREVIEW_BYTES", 1024 * 1024)
            ).decode("utf-8", errors="replace")
    return render(
        request,
        "library/preview.html",
        {
            "library_file": library_file,
            "text_content": text_content,
            "stream_url": reverse(
                "library:shared_stream",
                kwargs={"token": share.link_token, "file_id": library_file.id},
            ),
            "download_url": reverse(
                "library:shared_download",
                kwargs={"token": share.link_token, "file_id": library_file.id},
            ),
            "shared_token": share.link_token,
        },
    )


@xframe_options_sameorigin
@require_safe
def shared_stream(request, token, file_id):
    share = _link_share(token)
    library_file = get_object_or_404(
        LibraryFile.objects.select_related("folder"),
        pk=file_id,
        trashed_at__isnull=True,
    )
    if not link_share_contains_file(share, library_file):
        raise Http404
    return _secure_file_response(library_file, as_attachment=False)


@require_safe
def shared_download(request, token, file_id):
    share = _link_share(token)
    library_file = get_object_or_404(
        LibraryFile.objects.select_related("folder"),
        pk=file_id,
        trashed_at__isnull=True,
    )
    if not link_share_contains_file(share, library_file):
        raise Http404
    return _secure_file_response(library_file, as_attachment=True)
