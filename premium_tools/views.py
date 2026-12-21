from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST
from django.http import FileResponse, Http404
from library.services import store_uploads, StorageLimitExceeded
from django.core.exceptions import ValidationError

from billing.entitlements import user_has_premium

from .forms import (
    PremiumNoteForm,
    PremiumUploadForm,
)
from .models import (
    PremiumNote,
    PremiumUpload,
)


def premium_required(request):
    return user_has_premium(request.user)


@login_required
def premium_library(request):
    if not premium_required(request):
        return redirect("library:index")

    note_form = PremiumNoteForm()
    upload_form = PremiumUploadForm()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "note":
            note_form = PremiumNoteForm(request.POST)
            if note_form.is_valid():
                note = note_form.save(commit=False)
                note.user = request.user
                note.save()
                messages.success(request, _("Note saved."))
                return redirect("premium_library")
        elif action == "upload":
            upload_form = PremiumUploadForm(request.POST, request.FILES)
            if upload_form.is_valid():
                uploaded_file = upload_form.cleaned_data["file"]
                try:
                    store_uploads(request.user, [uploaded_file])
                except (StorageLimitExceeded, ValidationError) as exc:
                    upload_form.add_error("file", exc)
                else:
                    messages.success(request, _("File uploaded."))
                    return redirect("library:index")

    notes = PremiumNote.objects.filter(user=request.user)[:40]
    uploads = PremiumUpload.objects.filter(user=request.user)[:40]
    return render(
        request,
        "premium_tools/premium_library.html",
        {
            "note_form": note_form,
            "upload_form": upload_form,
            "notes": notes,
            "uploads": uploads,
        },
    )


@require_POST
@login_required
def delete_premium_note(request, pk):
    if not premium_required(request):
        return redirect("library:index")
    get_object_or_404(PremiumNote, pk=pk, user=request.user).delete()
    messages.success(request, _("Note deleted."))
    return redirect("premium_library")


@require_POST
@login_required
def delete_premium_upload(request, pk):
    upload = get_object_or_404(PremiumUpload, pk=pk, user=request.user)
    upload.file.delete(save=False)
    upload.delete()
    messages.success(request, _("File deleted."))
    return redirect("premium_library")


@login_required
def download_premium_upload(request, pk):
    # Existing owners retain an export path if their subscription has ended.
    upload = get_object_or_404(PremiumUpload, pk=pk, user=request.user)
    if not upload.file or not upload.file.storage.exists(upload.file.name):
        raise Http404
    response = FileResponse(upload.file.open("rb"), as_attachment=True,
                            filename=upload.original_name, content_type="application/octet-stream")
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response
