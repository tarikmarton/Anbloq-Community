# Anbloq

Anbloq is a self-hosted discussion platform built with Django. Threads retain their history, readers choose how to sort the feed, and pseudonymous accounts can publish posts and maintain knowledge articles. The interface includes eight languages, moderation tools and a private file library.

## Local development

Use Python 3.13. SQLite works for a local instance. A fresh migration imports the bundled reference collections and can take a little time. Use an empty directory for local data.

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
export DJANGO_DEBUG=true
export DJANGO_SECRET_KEY="$(python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())')"
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

On Windows PowerShell, use the following commands from the repository root.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DJANGO_DEBUG = "true"
$env:DJANGO_SECRET_KEY = .\.venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver
```

Open [the local site](http://127.0.0.1:8000/). The optional `seed_mvp` command populates sample discussions on a disposable development database. Its demo author has no usable password. Local email goes to the console by default. Keep verification and password reset links private.

## Deployment

The application reads process environment variables. [The example file](.env.example) lists the available settings. Keep actual values in the hosting service. In production, set the following values for your installation.

| Setting | Purpose |
| --- | --- |
| `DJANGO_DEBUG=false`, `DJANGO_SECRET_KEY` | Disable development mode and supply a unique, persistent secret. |
| `DATABASE_URL` | Use a PostgreSQL connection for this installation. |
| `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` | Set permitted hosts and trusted HTTPS origins. Include any aliases you actually serve. |
| `ANBLOQ_SITE_URL` | Public HTTPS origin for canonical links, authentication, webhooks and mail. |
| `ANBLOQ_PROVIDER_NAME`, `ANBLOQ_PROVIDER_ADDRESS` | Operator and postal address. Separate address lines with a vertical bar. |
| `ANBLOQ_PROVIDER_EMAIL`, `ANBLOQ_PROVIDER_PHONE` | Public contact details used in legal notices. Report notifications use the operator email for replies. |
| `DEFAULT_FROM_EMAIL`, `RESEND_API_KEY` | Verified sender and transactional email credentials. |
| `ANBLOQ_SOURCE_URL` | HTTPS link to the corresponding source for the deployed version. Set it before offering a modified AGPL version over a network. |

Run `python manage.py check --deploy` with production settings. Configure persistent [media and library storage](DATABASE.md) before uploads. Test backups and recovery, collect static files, run migrations, and serve `anbloq.wsgi:application` behind HTTPS. Keep private library files outside the public media tree.

Review the imprint, terms, privacy, moderation, youth protection and billing flows for your own operations. Check any published overrides in the admin panel and all supported languages. The included legal texts describe a specific deployment and need review before reuse. New paid subscriptions are disabled by default.

## Development and policies

- [Contribution guide](CONTRIBUTING.md) and [security reporting](SECURITY.md)
- [Data and storage](DATABASE.md), [email](EMAIL.md), [library](LIBRARY.md) and [billing](BILLING.md)
- [Knowledge articles and editor builds](knowledge/README.md) and [localization](I18N.md)

## License

The project's original software is licensed under the [GNU Affero General Public License version 3 only](LICENSE) (AGPL-3.0-only). See [third-party notices and content scope](THIRD_PARTY.md) for bundled components, editorial material and branding.
