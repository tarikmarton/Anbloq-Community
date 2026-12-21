import tempfile
from datetime import timedelta
from pathlib import Path

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import LibraryFile, LibraryFolder, LibraryShare
from .services import calculate_storage_usage
from billing.models import BillingCustomer, Subscription


class LibraryTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        cls._storage_directory = tempfile.TemporaryDirectory()
        cls._settings_override = override_settings(
            ANBLOQ_LIBRARY_STORAGE_ROOT=Path(cls._storage_directory.name)
        )
        cls._settings_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._settings_override.disable()
        cls._storage_directory.cleanup()

    def setUp(self):
        self.owner = User.objects.create_user(
            username="library-owner", password="test-pass-123"
        )
        self.member = User.objects.create_user(
            username="library-member", password="test-pass-123"
        )
        self.stranger = User.objects.create_user(
            username="library-stranger", password="test-pass-123"
        )
        for user in (self.owner, self.member, self.stranger):
            customer = BillingCustomer.objects.create(user=user, provider_customer_id=f"cus_library_{user.pk}")
            Subscription.objects.create(customer=customer, provider_subscription_id=f"sub_library_{user.pk}", status="active", plan="premium")
        self.client.force_login(self.owner)

    def upload(self, name="notes.txt", content=b"durable notes", folder=None):
        data = {"files": SimpleUploadedFile(name, content)}
        if folder:
            data["folder"] = str(folder.id)
        return self.client.post(reverse("library:upload"), data)

    def test_library_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("library:index"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('library:index')}",
        )

    def test_note_is_created_reopened_updated_and_downloaded_in_its_folder(self):
        folder = LibraryFolder.objects.create(owner=self.owner, name="Research")
        new_url = reverse("library:create_note_in_folder", args=[folder.pk])
        folder_url = reverse("library:folder", args=[folder.pk])
        self.assertContains(self.client.get(folder_url), f'href="{new_url}"')
        self.assertContains(self.client.get(new_url), "Research")
        self.assertFalse(LibraryFile.objects.exists())

        text = "  Über Politik\r\n\r\n</textarea><script>alert(1)</script>\r\n"
        created = self.client.post(new_url, {"name": "Research", "content": text})
        note = LibraryFile.objects.get(owner=self.owner)
        edit_url = reverse("library:edit_note", args=[note.pk])
        self.assertRedirects(created, edit_url)
        self.assertEqual(note.name, "Research.txt")
        self.assertEqual(note.folder, folder)
        self.assertTrue(note.is_note)
        self.assertEqual(note.mime_type, "text/plain")
        self.assertContains(self.client.get(folder_url, {"type": "notes"}), f'href="{edit_url}"')

        page = self.client.get(edit_url)
        self.assertEqual(page.headers["Cache-Control"], "private, no-store")
        self.assertEqual(page.context["form"]["content"].value(), text.replace("\r\n", "\n"))
        self.assertContains(page, "&lt;/textarea&gt;&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertIsNotNone(LibraryFile.objects.get(pk=note.pk).last_opened_at)

        old_path = note.file.name
        with self.captureOnCommitCallbacks(execute=True):
            updated = self.client.post(edit_url, {
                "name": "Findings.TXT", "content": "Neue Erkenntnisse\n",
                "revision": page.context["form"]["revision"].value(),
            })
        self.assertRedirects(updated, edit_url)
        note.refresh_from_db()
        self.assertEqual(note.name, "Findings.txt")
        self.assertFalse(note.file.storage.exists(old_path))
        self.assertEqual(LibraryFile.objects.count(), 1)
        response = self.client.get(reverse("library:download", args=[note.pk]))
        downloaded = b"".join(response.streaming_content)
        self.assertEqual(downloaded, "Neue Erkenntnisse\n".encode())
        self.assertEqual(calculate_storage_usage(self.owner, save=False), len(downloaded))

    def test_only_owner_can_edit_active_note_files(self):
        new_url = reverse("library:create_note")
        self.client.post(new_url, {"name": "A note"})
        note = LibraryFile.objects.get(is_note=True)
        edit_url = reverse("library:edit_note", args=[note.pk])
        self.upload("upload.txt")
        upload = LibraryFile.objects.get(is_note=False)
        self.assertEqual(self.client.get(reverse("library:edit_note", args=[upload.pk])).status_code, 404)

        folder = LibraryFolder.objects.create(owner=self.owner, name="Shared folder")
        LibraryShare.objects.create(owner=self.owner, folder=folder, shared_with=self.member)
        LibraryShare.objects.create(owner=self.owner, file=note, shared_with=self.member)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("library:preview", args=[note.pk])).status_code, 200)
        self.assertEqual(self.client.get(edit_url).status_code, 404)
        self.assertEqual(self.client.post(edit_url, {"name": "Modified"}).status_code, 404)
        foreign_folder_url = reverse("library:create_note_in_folder", args=[folder.pk])
        self.assertEqual(self.client.post(foreign_folder_url, {"name": "Modified"}).status_code, 404)

        self.client.force_login(self.owner)
        self.client.post(reverse("library:trash", args=["file", note.pk]))
        self.assertEqual(self.client.get(edit_url).status_code, 404)

    def test_stale_note_editor_keeps_unsaved_text_without_overwriting_saved_note(self):
        self.client.post(reverse("library:create_note"), {"name": "Draft", "content": "Original"})
        note = LibraryFile.objects.get(is_note=True)
        url = reverse("library:edit_note", args=[note.pk])
        stale_revision = note.updated_at.isoformat()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, {"name": note.name, "content": "First edit", "revision": stale_revision})
        self.assertRedirects(response, url)
        response = self.client.post(url, {"name": note.name, "content": "Second edit", "revision": stale_revision})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.context["form"]["content"].value(), "Second edit")
        self.assertEqual(self.client.get(url).context["form"]["content"].value(), "First edit")

    @override_settings(ANBLOQ_LIBRARY_PLANS={
        "premium": {"storage_bytes": 5, "max_file_bytes": 10, "trash_days": 30},
    })
    def test_note_updates_charge_only_the_change_in_utf8_storage(self):
        new_url = reverse("library:create_note")
        self.client.post(new_url, {"name": "Limited", "content": "1234"})
        note = LibraryFile.objects.get(is_note=True)
        url = reverse("library:edit_note", args=[note.pk])
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, {
                "name": note.name, "content": "éabc", "revision": note.updated_at.isoformat(),
            })
        self.assertRedirects(response, url)
        note.refresh_from_db()
        self.assertEqual(note.size, 5)
        response = self.client.post(url, {
            "name": note.name, "content": "éabcd", "revision": note.updated_at.isoformat(),
        })
        self.assertContains(response, "Saving this note would exceed your Library storage limit.")
        self.assertEqual(self.client.get(url).context["form"]["content"].value(), "éabc")

    def test_expired_premium_keeps_export_but_blocks_upload_and_sharing(self):
        self.upload()
        library_file = LibraryFile.objects.get()
        Subscription.objects.filter(customer__user=self.owner).update(status="canceled")
        self.client.force_login(User.objects.get(pk=self.owner.pk))
        page = self.client.get(reverse("library:index"))
        self.assertContains(page, "Your existing files")
        self.assertNotContains(page, 'id="library-upload-form"')
        download = self.client.get(reverse("library:download", args=[library_file.pk]))
        self.assertEqual(download.status_code, 200)
        b"".join(download.streaming_content)
        self.assertRedirects(self.upload("blocked.txt"), reverse("library:index"))
        self.assertEqual(LibraryFile.objects.count(), 1)
        response = self.client.post(reverse("library:share", args=["file", library_file.pk]), {"create_link": "on"})
        self.assertRedirects(response, reverse("library:index"))
        self.assertFalse(LibraryShare.objects.exists())

    def test_library_uses_separate_product_navigation(self):
        response = self.client.get(reverse("library:index"))

        self.assertContains(response, 'class="brand brand--product"')
        self.assertContains(response, 'class="brand__product">Library</span>')
        self.assertContains(response, 'class="desktop-nav desktop-nav--product"')
        self.assertNotContains(response, 'aria-label="Primary"')
        self.assertNotContains(response, '<span>Feed</span>', html=True)
        self.assertNotContains(response, "site-status")
        self.assertNotContains(response, ">BETA<")
        self.assertContains(response, 'class="library-return-link"')
        self.assertContains(
            response,
            f'<a class="library-return-link" href="{reverse("home")}">',
        )

    def test_new_actions_remain_available_across_library_sections(self):
        for scope in ("mine", "recent", "favorites", "shared", "trash", "storage"):
            with self.subTest(scope=scope):
                response = self.client.get(reverse("library:index"), {"scope": scope})

                self.assertContains(response, 'class="library-new-menu"')
                self.assertContains(response, 'data-dialog-open="new-folder-dialog"')
                self.assertContains(response, 'id="library-upload-form"')
                self.assertContains(response, 'id="new-folder-dialog"')

    def test_storage_is_included_with_premium_without_separate_library_plans(self):
        response = self.client.get(reverse("library:index"), {"scope": "storage"})

        self.assertContains(response, "Premium storage")
        self.assertContains(response, "Space for your Anbloq files")
        self.assertIn("5.0\xa0GB", response.content.decode())
        self.assertNotContains(response, "Library Plus")
        self.assertNotContains(response, "Library Pro")
        self.assertNotContains(response, "per month")
        self.assertEqual(
            self.client.post("/library/billing/checkout/").status_code,
            404,
        )

        german_response = self.client.get(
            reverse("library:index"),
            {"scope": "storage"},
            HTTP_ACCEPT_LANGUAGE="de",
        )
        self.assertContains(german_response, "Premium-Speicher")
        self.assertContains(
            german_response,
            "Speicherplatz für deine Anbloq-Dateien",
        )

    def test_new_actions_target_the_open_owned_folder_or_my_files(self):
        folder = LibraryFolder.objects.create(owner=self.owner, name="Research")

        folder_response = self.client.get(
            reverse("library:folder", kwargs={"folder_id": folder.id})
        )
        recent_response = self.client.get(
            reverse("library:index"), {"scope": "recent"}
        )

        self.assertContains(
            folder_response,
            f'<input type="hidden" name="folder" value="{folder.id}">',
            html=True,
        )
        self.assertContains(
            folder_response,
            f'<input type="hidden" name="parent" value="{folder.id}">',
            html=True,
        )
        self.assertNotContains(recent_response, 'name="folder" value=')
        self.assertNotContains(recent_response, 'name="parent" value=')
        self.assertContains(recent_response, "New items are added to My files.")

    def test_my_files_does_not_render_recently_opened_or_edited_sections(self):
        self.upload()
        library_file = LibraryFile.objects.get()
        self.client.get(
            reverse("library:preview", kwargs={"file_id": library_file.id})
        )

        response = self.client.get(reverse("library:index"))

        self.assertNotContains(response, "Recently opened")
        self.assertNotContains(response, "Recently edited")
        self.assertNotIn("recent_files", response.context)
        self.assertNotIn("edited_files", response.context)

    def test_upload_is_stored_privately_and_owner_can_preview(self):
        response = self.upload()

        self.assertRedirects(response, reverse("library:index"))
        library_file = LibraryFile.objects.get()
        self.assertEqual(library_file.mime_type, "text/plain")
        self.assertEqual(library_file.size, len(b"durable notes"))
        self.assertTrue(
            (Path(self._storage_directory.name) / library_file.file.name).exists()
        )
        with self.assertRaises(ValueError):
            library_file.file.url

        preview = self.client.get(
            reverse("library:preview", kwargs={"file_id": library_file.id})
        )
        self.assertContains(preview, "durable notes")

    def test_multiple_files_can_be_uploaded_in_one_request(self):
        response = self.client.post(
            reverse("library:upload"),
            {
                "files": [
                    SimpleUploadedFile("first.txt", b"first"),
                    SimpleUploadedFile("second.txt", b"second"),
                ]
            },
        )

        self.assertRedirects(response, reverse("library:index"))
        self.assertEqual(
            set(LibraryFile.objects.values_list("name", flat=True)),
            {"first.txt", "second.txt"},
        )

    def test_stream_and_download_use_private_security_headers(self):
        self.upload()
        library_file = LibraryFile.objects.get()

        stream = self.client.get(
            reverse("library:stream", kwargs={"file_id": library_file.id})
        )
        download = self.client.get(
            reverse("library:download", kwargs={"file_id": library_file.id})
        )

        self.assertEqual(stream.status_code, 200)
        self.assertEqual(stream["X-Content-Type-Options"], "nosniff")
        self.assertEqual(stream["Cache-Control"], "private, no-store")
        self.assertEqual(
            stream["Content-Security-Policy"], "default-src 'none'; sandbox"
        )
        self.assertTrue(stream["Content-Disposition"].startswith("attachment;"))
        self.assertTrue(download["Content-Disposition"].startswith("attachment;"))
        b"".join(stream.streaming_content)
        b"".join(download.streaming_content)

    def test_unshared_file_cannot_be_opened_by_another_user(self):
        self.upload()
        library_file = LibraryFile.objects.get()
        self.client.force_login(self.stranger)

        preview = self.client.get(
            reverse("library:preview", kwargs={"file_id": library_file.id})
        )
        download = self.client.get(
            reverse("library:download", kwargs={"file_id": library_file.id})
        )

        self.assertEqual(preview.status_code, 404)
        self.assertEqual(download.status_code, 404)

    def test_user_share_grants_view_and_edit_permission_allows_rename(self):
        self.upload()
        library_file = LibraryFile.objects.get()
        LibraryShare.objects.create(
            owner=self.owner,
            file=library_file,
            shared_with=self.member,
            permission=LibraryShare.Permission.EDIT,
        )
        self.client.force_login(self.member)

        preview = self.client.get(
            reverse("library:preview", kwargs={"file_id": library_file.id})
        )
        rename = self.client.post(
            reverse(
                "library:rename",
                kwargs={"kind": "file", "pk": library_file.id},
            ),
            {"name": "member-edit.txt"},
        )

        self.assertEqual(preview.status_code, 200)
        self.assertRedirects(rename, reverse("library:index"))
        library_file.refresh_from_db()
        self.assertEqual(library_file.name, "member-edit.txt")

    def test_trashed_items_are_hidden_from_user_shares(self):
        folder = LibraryFolder.objects.create(owner=self.owner, name="Shared")
        self.upload(folder=folder)
        library_file = LibraryFile.objects.get()
        LibraryShare.objects.create(
            owner=self.owner,
            folder=folder,
            shared_with=self.member,
            permission=LibraryShare.Permission.EDIT,
        )
        self.client.post(
            reverse("library:trash", kwargs={"kind": "folder", "pk": folder.id})
        )
        self.client.force_login(self.member)

        for name in ("library:preview", "library:stream", "library:download"):
            response = self.client.get(reverse(name, kwargs={"file_id": library_file.id}))
            self.assertEqual(response.status_code, 404, name)
        folder_view = self.client.get(
            reverse("library:folder", kwargs={"folder_id": folder.id})
        )
        self.assertEqual(folder_view.status_code, 404)

    def test_shared_folder_breadcrumbs_hide_private_ancestors(self):
        private = LibraryFolder.objects.create(owner=self.owner, name="Private folder")
        shared = LibraryFolder.objects.create(owner=self.owner, name="Shared folder", parent=private)
        child = LibraryFolder.objects.create(owner=self.owner, name="Nested folder", parent=shared)
        LibraryShare.objects.create(owner=self.owner, folder=shared, shared_with=self.member)
        self.client.force_login(self.member)

        response = self.client.get(reverse("library:folder", args=[child.id]))
        self.assertEqual(response.context["breadcrumbs"], [shared, child])
        self.assertNotContains(response, "Private folder")
        self.assertNotContains(response, str(private.id))

    def test_restored_file_does_not_inherit_a_trashed_folders_share(self):
        folder = LibraryFolder.objects.create(owner=self.owner, name="Shared folder")
        self.upload(folder=folder)
        library_file = LibraryFile.objects.get()
        LibraryShare.objects.create(owner=self.owner, folder=folder, shared_with=self.member)
        self.client.post(reverse("library:trash", args=["folder", folder.id]))
        self.client.post(reverse("library:restore", args=["file", library_file.id]))
        library_file.refresh_from_db()
        self.assertFalse(library_file.is_trashed)

        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("library:preview", args=[library_file.id])).status_code, 404)

        LibraryShare.objects.create(owner=self.owner, file=library_file, shared_with=self.member)
        response = self.client.get(reverse("library:preview", args=[library_file.id]))
        self.assertContains(response, "durable notes")
        self.assertNotContains(response, str(folder.id))

    def test_view_only_share_does_not_allow_rename(self):
        self.upload()
        library_file = LibraryFile.objects.get()
        LibraryShare.objects.create(
            owner=self.owner,
            file=library_file,
            shared_with=self.member,
            permission=LibraryShare.Permission.VIEW,
        )
        self.client.force_login(self.member)

        response = self.client.post(
            reverse(
                "library:rename",
                kwargs={"kind": "file", "pk": library_file.id},
            ),
            {"name": "not-allowed.txt"},
        )

        self.assertEqual(response.status_code, 404)
        library_file.refresh_from_db()
        self.assertEqual(library_file.name, "notes.txt")

    def test_link_share_grants_only_the_shared_target(self):
        self.upload("shared.txt", b"shared")
        shared_file = LibraryFile.objects.get(name="shared.txt")
        self.upload("private.txt", b"private")
        private_file = LibraryFile.objects.get(name="private.txt")
        share = LibraryShare.objects.create(
            owner=self.owner,
            file=shared_file,
            link_token=LibraryShare.new_link_token(),
            permission=LibraryShare.Permission.VIEW,
        )
        self.client.logout()

        page = self.client.get(
            reverse("library:shared", kwargs={"token": share.link_token})
        )
        allowed = self.client.get(
            reverse(
                "library:shared_download",
                kwargs={"token": share.link_token, "file_id": shared_file.id},
            )
        )
        denied = self.client.get(
            reverse(
                "library:shared_download",
                kwargs={"token": share.link_token, "file_id": private_file.id},
            )
        )

        self.assertEqual(page.status_code, 200)
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(denied.status_code, 404)
        b"".join(allowed.streaming_content)

    def test_shared_folder_link_includes_nested_files_but_not_siblings(self):
        shared_folder = LibraryFolder.objects.create(
            owner=self.owner, name="Shared folder"
        )
        nested_folder = LibraryFolder.objects.create(
            owner=self.owner, parent=shared_folder, name="Nested"
        )
        other_folder = LibraryFolder.objects.create(owner=self.owner, name="Other")
        self.upload("nested.txt", b"nested", folder=nested_folder)
        nested_file = LibraryFile.objects.get(name="nested.txt")
        self.upload("other.txt", b"other", folder=other_folder)
        other_file = LibraryFile.objects.get(name="other.txt")
        share = LibraryShare.objects.create(
            owner=self.owner,
            folder=shared_folder,
            link_token=LibraryShare.new_link_token(),
        )
        self.client.logout()

        allowed = self.client.get(
            reverse(
                "library:shared_download",
                kwargs={"token": share.link_token, "file_id": nested_file.id},
            )
        )
        denied = self.client.get(
            reverse(
                "library:shared_download",
                kwargs={"token": share.link_token, "file_id": other_file.id},
            )
        )

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(denied.status_code, 404)
        b"".join(allowed.streaming_content)

    def test_owner_can_create_and_revoke_a_share_link(self):
        self.upload()
        library_file = LibraryFile.objects.get()
        share_url = reverse(
            "library:share", kwargs={"kind": "file", "pk": library_file.id}
        )

        response = self.client.post(
            share_url,
            {"permission": LibraryShare.Permission.EDIT, "create_link": "1"},
        )

        self.assertRedirects(response, reverse("library:index"))
        share = LibraryShare.objects.get(file=library_file, link_token__isnull=False)
        self.assertEqual(share.permission, LibraryShare.Permission.VIEW)
        self.client.logout()
        self.assertEqual(
            self.client.get(
                reverse("library:shared", kwargs={"token": share.link_token})
            ).status_code,
            200,
        )

        self.client.force_login(self.owner)
        self.client.post(
            reverse(
                "library:revoke_link",
                kwargs={"kind": "file", "pk": library_file.id},
            )
        )
        self.assertFalse(LibraryShare.objects.filter(pk=share.pk).exists())
        self.client.logout()
        self.assertEqual(
            self.client.get(
                reverse("library:shared", kwargs={"token": share.link_token})
            ).status_code,
            404,
        )

    @override_settings(
        ANBLOQ_LIBRARY_PLANS={
            "premium": {
                "storage_bytes": 8,
                "max_file_bytes": 8,
                "trash_days": 30,
            },
        }
    )
    def test_storage_limit_is_enforced_server_side(self):
        first = self.upload("first.txt", b"123456")
        second = self.upload("second.txt", b"1234")

        self.assertEqual(first.status_code, 302)
        self.assertEqual(second.status_code, 302)
        self.assertEqual(LibraryFile.objects.count(), 1)
        self.assertEqual(calculate_storage_usage(self.owner), 6)

    def test_dangerous_active_content_is_rejected(self):
        response = self.upload("payload.html", b"<script>alert(1)</script>")

        self.assertEqual(response.status_code, 302)
        self.assertFalse(LibraryFile.objects.exists())

    def test_folder_trash_restore_and_permanent_delete_update_usage(self):
        parent = LibraryFolder.objects.create(owner=self.owner, name="Parent")
        child = LibraryFolder.objects.create(
            owner=self.owner, parent=parent, name="Child"
        )
        self.upload("trace.txt", b"trace", folder=child)
        library_file = LibraryFile.objects.get()

        self.client.post(
            reverse("library:trash", kwargs={"kind": "folder", "pk": parent.id})
        )
        parent.refresh_from_db()
        child.refresh_from_db()
        library_file.refresh_from_db()
        self.assertIsNotNone(parent.trashed_at)
        self.assertEqual(parent.trash_batch, child.trash_batch)
        self.assertEqual(parent.trash_batch, library_file.trash_batch)
        self.assertEqual(calculate_storage_usage(self.owner), 5)

        self.client.post(
            reverse("library:restore", kwargs={"kind": "folder", "pk": parent.id})
        )
        parent.refresh_from_db()
        child.refresh_from_db()
        library_file.refresh_from_db()
        self.assertIsNone(parent.trashed_at)
        self.assertIsNone(child.trashed_at)
        self.assertIsNone(library_file.trashed_at)

        self.client.post(
            reverse("library:trash", kwargs={"kind": "folder", "pk": parent.id})
        )
        self.client.post(
            reverse("library:delete", kwargs={"kind": "folder", "pk": parent.id})
        )
        self.assertFalse(LibraryFolder.objects.filter(pk=parent.id).exists())
        self.assertFalse(LibraryFile.objects.exists())
        self.assertEqual(calculate_storage_usage(self.owner), 0)

    def test_folder_cannot_be_moved_into_its_descendant(self):
        parent = LibraryFolder.objects.create(owner=self.owner, name="Parent")
        child = LibraryFolder.objects.create(
            owner=self.owner, parent=parent, name="Child"
        )

        response = self.client.post(
            reverse("library:move", kwargs={"kind": "folder", "pk": parent.id}),
            {"destination": str(child.id)},
        )

        self.assertEqual(response.status_code, 302)
        parent.refresh_from_db()
        self.assertIsNone(parent.parent_id)

    def test_create_move_and_favorite_actions_update_the_library(self):
        create_response = self.client.post(
            reverse("library:create_folder"), {"name": "Destination"}
        )
        destination = LibraryFolder.objects.get(name="Destination")
        self.upload()
        library_file = LibraryFile.objects.get()

        move_response = self.client.post(
            reverse(
                "library:move", kwargs={"kind": "file", "pk": library_file.id}
            ),
            {"destination": str(destination.id)},
        )
        favorite_response = self.client.post(
            reverse(
                "library:favorite", kwargs={"kind": "file", "pk": library_file.id}
            )
        )

        self.assertRedirects(create_response, reverse("library:index"))
        self.assertRedirects(move_response, reverse("library:index"))
        self.assertRedirects(favorite_response, reverse("library:index"))
        library_file.refresh_from_db()
        self.assertEqual(library_file.folder, destination)
        self.assertTrue(library_file.is_favorite)

    def test_folder_rename_rejects_duplicate_name_in_the_same_location(self):
        first = LibraryFolder.objects.create(owner=self.owner, name="First")
        second = LibraryFolder.objects.create(owner=self.owner, name="Second")

        response = self.client.post(
            reverse(
                "library:rename", kwargs={"kind": "folder", "pk": second.id}
            ),
            {"name": first.name},
        )

        self.assertRedirects(response, reverse("library:index"))
        second.refresh_from_db()
        self.assertEqual(second.name, "Second")

    def test_search_and_type_filter_find_uploaded_file(self):
        self.upload("archive-note.txt", b"history")

        found = self.client.get(reverse("library:index"), {"q": "archive-note"})
        filtered = self.client.get(
            reverse("library:index"), {"type": "documents"}
        )
        missing = self.client.get(reverse("library:index"), {"type": "images"})
        from_storage = self.client.get(
            reverse("library:index"),
            {"scope": "storage", "q": "archive-note"},
        )

        self.assertContains(found, "archive-note.txt")
        self.assertContains(filtered, "archive-note.txt")
        self.assertNotContains(missing, "archive-note.txt")
        self.assertContains(from_storage, "archive-note.txt")
        self.assertEqual(from_storage.context["selected_scope"], "mine")

    def test_search_stays_inside_folder_and_special_scopes(self):
        folder = LibraryFolder.objects.create(owner=self.owner, name="Folder")
        self.upload("nested-needle.txt", b"nested", folder=folder)
        self.upload("root-needle.txt", b"root")
        trashed = LibraryFile.objects.get(name="root-needle.txt")
        self.client.post(
            reverse("library:trash", kwargs={"kind": "file", "pk": trashed.id})
        )
        shared = LibraryFile.objects.get(name="nested-needle.txt")
        LibraryShare.objects.create(
            owner=self.owner,
            file=shared,
            shared_with=self.member,
            permission=LibraryShare.Permission.VIEW,
        )

        folder_result = self.client.get(
            reverse("library:folder", kwargs={"folder_id": folder.id}),
            {"q": "needle"},
        )
        trash_result = self.client.get(
            reverse("library:index"), {"scope": "trash", "q": "root"}
        )
        self.client.force_login(self.member)
        shared_result = self.client.get(
            reverse("library:index"), {"scope": "shared", "q": "nested"}
        )
        shared_missing = self.client.get(
            reverse("library:index"), {"scope": "shared", "q": "root"}
        )

        self.assertContains(folder_result, "nested-needle.txt")
        self.assertNotContains(folder_result, "root-needle.txt")
        self.assertContains(trash_result, "root-needle.txt")
        self.assertContains(shared_result, "nested-needle.txt")
        self.assertNotContains(shared_missing, "nested-needle.txt")

    def test_recent_scope_defaults_to_opened_order_but_respects_name_sort(self):
        self.upload("zulu.txt", b"zulu")
        self.upload("alpha.txt", b"alpha")
        zulu = LibraryFile.objects.get(name="zulu.txt")
        alpha = LibraryFile.objects.get(name="alpha.txt")
        now = timezone.now()
        LibraryFile.objects.filter(pk=alpha.pk).update(last_opened_at=now)
        LibraryFile.objects.filter(pk=zulu.pk).update(
            last_opened_at=now + timedelta(seconds=1)
        )

        default_response = self.client.get(
            reverse("library:index"), {"scope": "recent"}
        )
        name_response = self.client.get(
            reverse("library:index"), {"scope": "recent", "sort": "name"}
        )
        default_content = default_response.content.decode()
        name_content = name_response.content.decode()

        self.assertLess(
            default_content.index("zulu.txt"), default_content.index("alpha.txt")
        )
        self.assertLess(
            name_content.index("alpha.txt"), name_content.index("zulu.txt")
        )

    def test_action_next_parameter_cannot_redirect_to_an_external_host(self):
        self.upload()
        library_file = LibraryFile.objects.get()

        response = self.client.post(
            reverse(
                "library:favorite", kwargs={"kind": "file", "pk": library_file.id}
            ),
            {"next": "https://example.invalid/phishing"},
        )

        self.assertRedirects(response, reverse("library:index"))
