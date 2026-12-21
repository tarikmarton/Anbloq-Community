# Anbloq Library

Anbloq Library is the private file area included with **Anbloq Premium**. Free and
Badge accounts cannot create folders, upload, edit or share files. It provides folders,
uploads, editable text notes, list and grid views, search, previews, trash,
storage accounting, and simple sharing without changing the existing forum,
archive, profile, Sources, or Premium data models.

Choose **New → New note** to write and save a UTF-8 text file in the current
folder or in My files. Open the note again to continue editing it, or download
the `.txt` file. Notes count toward the same storage and item limits as uploads
and work with favorites, folders, and trash. Each note can hold up to 100,000
characters. Sharing uses the usual Library file and folder permissions; only
the owner can edit a note's text.

## Private storage

Library files are stored below `ANBLOQ_LIBRARY_STORAGE_ROOT`. This directory
must not be `MEDIA_ROOT`, a static directory, or a path exposed directly by a
reverse proxy. File names on disk use random identifiers. Users receive file
content only through Library views that check ownership, an Anbloq user share,
or a valid unguessable link token.

The default development location is `library_files/` below the repository and
is ignored by Git. A production deployment should use a durable mounted volume:

```env
ANBLOQ_LIBRARY_STORAGE_ROOT=/var/lib/anbloq/library
```

When the application is deployed behind a reverse proxy, its request-body
limit must be at least as large as the maximum file size of the largest enabled
plan. Uploads still pass through Django in Phase 1.

## Personal storage limits

The Library is a small private file space for material used on Anbloq, not a
general-purpose cloud drive. Its limits are configured centrally in
`anbloq/settings.py` and can be overridden with the byte-valued environment
variables documented in `.env.example`.

| Storage | Maximum file | Trash retention |
| ---: | ---: | ---: |
| 5 GB | 100 MB | 30 days |

Trash contents continue to count toward storage. Usage is recalculated
server-side. Uploads stop when a new file would exceed the limit, while
existing files remain available. The interface warns at 80%, 95%, and 100%.
No file is deleted automatically.

Each upload accepts up to 10 files and 200 MB total, with at most 10,000 Library
items per account. Earlier Premium uploads count towards the same storage quota.
Configure the reverse proxy to reject request bodies above 202 MB. Django also
checks Content-Length and enforces the file-byte limit while streaming.

After Premium ends, existing owners can download and delete their files through
the upgrade page. New uploads, changes and sharing require an active subscription.
Share links stop working when the owner's Premium ends, their account is banned
or deactivated, or their address becomes unconfirmed. Files are retained.

## Security behavior

- Upload names are normalized and storage paths are randomized.
- File size and detected type are validated server-side.
- Executables and active-content file types such as HTML, SVG, JavaScript, and
  shell scripts are rejected.
- Images and PDFs receive signature/readability checks.
- Supported previews are image, PDF, UTF-8 text, video, and audio.
- Other safe file types are delivered as downloads.
- Responses use `nosniff`, private no-store caching, and restrictive content
  security headers.
- Mutations use authenticated POST requests with Django CSRF protection.
- Uploads require Premium and a confirmed email; the service checks this again.
- Request limits are stored in the database and shared across Gunicorn workers.
- Old `/media/premium/...` URLs are blocked; legacy downloads check ownership.
- Share links are bearer credentials; revoking a link invalidates it
  immediately.

## Operations

Apply the migration:

```powershell
.\.venv\Scripts\python.exe manage.py migrate
```

Run Library tests:

```powershell
.\.venv\Scripts\python.exe manage.py test library
```
