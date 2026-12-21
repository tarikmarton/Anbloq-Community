from .models import LibraryShare
from .access import owner_can_share
from billing.entitlements import user_has_premium


def folder_ancestor_ids(folder):
    ancestor_ids = []
    current = folder
    seen = set()
    while current and not current.is_trashed and current.id not in seen:
        seen.add(current.id)
        ancestor_ids.append(current.id)
        current = current.parent
    return ancestor_ids


def share_permission_for_folder(user, folder):
    if not getattr(user, "is_authenticated", False):
        return None
    if folder.owner_id == user.id:
        return LibraryShare.Permission.EDIT
    # Trashed items are gone for everyone except the owner.
    if folder.is_trashed:
        return None
    if not user_has_premium(user) or not owner_can_share(folder.owner):
        return None
    shares = LibraryShare.objects.filter(
        shared_with=user,
        folder_id__in=folder_ancestor_ids(folder),
    ).values_list("permission", flat=True)
    if LibraryShare.Permission.EDIT in shares:
        return LibraryShare.Permission.EDIT
    if LibraryShare.Permission.VIEW in shares:
        return LibraryShare.Permission.VIEW
    return None


def share_permission_for_file(user, library_file):
    if not getattr(user, "is_authenticated", False):
        return None
    if library_file.owner_id == user.id:
        return LibraryShare.Permission.EDIT
    if library_file.is_trashed:
        return None
    if not user_has_premium(user) or not owner_can_share(library_file.owner):
        return None
    direct = list(
        LibraryShare.objects.filter(
            shared_with=user,
            file=library_file,
        ).values_list("permission", flat=True)
    )
    inherited = []
    if library_file.folder_id:
        inherited = list(
            LibraryShare.objects.filter(
                shared_with=user,
                folder_id__in=folder_ancestor_ids(library_file.folder),
            ).values_list("permission", flat=True)
        )
    permissions = direct + inherited
    if LibraryShare.Permission.EDIT in permissions:
        return LibraryShare.Permission.EDIT
    if LibraryShare.Permission.VIEW in permissions:
        return LibraryShare.Permission.VIEW
    return None


def user_can_view_folder(user, folder):
    return share_permission_for_folder(user, folder) is not None


def user_can_edit_folder(user, folder):
    return share_permission_for_folder(user, folder) == LibraryShare.Permission.EDIT


def user_can_view_file(user, library_file):
    return share_permission_for_file(user, library_file) is not None


def user_can_edit_file(user, library_file):
    return share_permission_for_file(user, library_file) == LibraryShare.Permission.EDIT


def link_share_contains_folder(share, folder):
    if share.folder_id is None:
        return False
    return share.folder_id in folder_ancestor_ids(folder)


def link_share_contains_file(share, library_file):
    if share.file_id:
        return share.file_id == library_file.id
    return bool(
        share.folder_id
        and library_file.folder_id
        and share.folder_id in folder_ancestor_ids(library_file.folder)
    )
