# Contributing to Anbloq

Start from `master`. Keep changes focused and explain how readers, moderators or administrators can verify them. Use synthetic data for tests and screenshots. Do not include production exports, secrets, private attachments or real account information.

## Checks

Use the development environment from the [README](README.md). Run the Python suite with SQLite for a quick local check. The GitHub workflow also tests PostgreSQL for database-specific behaviour. The JavaScript tests use Node.js.

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test --noinput
node --test accounts/js_tests/*.test.cjs discussions/js_tests/*.test.cjs
```

For interface changes, check keyboard use, mobile layouts, both themes and [translations](I18N.md). Keep [editor sources and their generated bundles](knowledge/README.md) together. Document migrations and how they affect existing installations.

Before opening a pull request, review the staged diff and your commit email. Use the GitHub noreply address if you prefer to keep your personal address private. Contributions to the software must be available under AGPL-3.0-only. Identify the source and license of any third-party material. Follow [the private reporting process](SECURITY.md) for security issues.
