# Community knowledge articles

Run `python manage.py migrate` after updating Python dependencies. Migration
`0003` adds the authoring and review tables; existing reference pages and
Wikipedia imports remain readable without changes.

## Knowledge forums

Knowledge links to subject directories under /knowledge/forums/. Advanced
Mathematics opens in English and has a German catalogue at ?lang=de. All
100 topics have English and German editions. Both URLs appear in the sitemap
and link to each other through the article header and hreflang metadata.
Migrations `0011` and `0012` publish the remaining English and German articles
from the `en/collection/` and `collection/` directories under
`migrations/data/advanced_mathematics/`. Both sets share the bibliography in
`en/collection/references.tsv`.

Basic Mathematics offers 500 English articles in 21 subject areas. Its
editorial texts are stored by subject in `migrations/data/basic_mathematics/`.
Migration `0010` publishes the collection with stable internal URLs and adds
contextual links in both editions of the first ten Advanced Mathematics articles.

Advanced Computer Science covers 100 topics across ten subject areas. Its
English and German manuscripts, topic list, and shared bibliography live in
`migrations/data/advanced_computer_science/`. Migration `0014` publishes the
forum and both editions. Each article has its own sitemap URL, with links to
the matching language edition where available. In the manuscripts, `cs-`
targets refer to this forum and `math-` targets refer to Advanced Mathematics.

Basic Computer Science publishes 500 English articles in 25 areas through
migration `0015`. Its manuscripts, bibliography, and links from both editions
of Advanced Computer Science live in `migrations/data/basic_computer_science/`.
In these manuscripts an `adv-` target points to the English Advanced edition.
The `advanced-links.tsv` rows specify the topic number and one linked paragraph
per language. The migration links matching phrases in the original prose and
uses those paragraphs where the wording needs additional context.

Keep released seed data unchanged when adding future migrations.

To extend a directory, manage its forum, subject areas, and topics in
Django admin. Assign the topic from each published article's admin form.
A topic can have one article per language. The directory uses the primary
edition when the requested version is unavailable.

The sitemap includes public articles and Wikipedia imports that have an
article body. Wiki imports retain source attribution and the text licence.
Search and import confirmation screens carry a noindex directive.

## Workflow

Members with verified email addresses (when verification is enabled) can use
**Knowledge → Create article**. Drafts autosave after eight seconds of inactivity
once a title has been entered. **My articles** contains private drafts, review
notes, pending submissions and published articles.

Submitting freezes that revision. Platform moderators, developers and
superusers use **Knowledge → Article review** or the account menu to review
the exact submitted content, compare it with the current public text, approve
it, or request changes with a reason. A reviewer cannot approve their own
submission. Review operations lock the page and reject withdrawn/already
reviewed revisions. Author saves use a version token to reject stale tabs.

Only approval copies a revision into the public page. Drafts and pending edits
never replace the published title, summary or body. Public detail pages,
indexes, related pages, search and sitemaps share `Page.objects.public()`;
history only exposes approved revisions. Review notes and unpublished work
require the author or a platform moderator and carry private/no-store headers.
The Django administration exposes revision snapshots as read-only records.

Existing Wikipedia imports offer **Edit article** to signed-in members. Each
contributor has a separate private draft and review submission; contributors
cannot read or change each other's unpublished text. The article's source,
original language, license link and initial import remain preserved. Changes
are local to Anbloq and are never sent to Wikipedia. Wikipedia imports with a
revision history are not automatically refreshed over local work.

The first saved edit records the original import as a separate historical
snapshot, without changing the public page. After another proposal is approved,
older proposals cannot be approved over it: moderators must return them for
updating. Migration `0004` adds per-contributor drafts and initializes the base
publication timestamp of existing drafts and pending submissions.

## Editor

The locally bundled Tiptap/ProseMirror editor provides headings, inline
formatting, lists, quotes, code, links, images by URL with alternative text,
editable tables, citations, undo/redo, an outline, HTML source mode, a
server-rendered preview and draft autosave. On narrow screens the formatting
toolbar scrolls horizontally. The HTML textarea remains usable if JavaScript
fails or is disabled. All article HTML is sanitized by nh3 on save and on
render; previews use that same path. Heading anchors and numbered source
references are generated on the server. No editor CDN or paid API is required.

Source and locked dependencies for the article and visual blog editors live in
`knowledge/editor/`. To rebuild:

```powershell
cd knowledge/editor
npm ci
npm run build
```

Commit the changed bundles (`article-editor.js` and `post-visual-editor.js`)
and the shared `article-editor.LICENSE.txt` when they change, so deployment
continues to need Python only. Increment the asset query version in
`article_form.html` or `post_form.html` when shipping changes to that editor.

New interface messages are marked for gettext and ship in English and German.
Other interface languages use Django's English fallback for new messages until
their catalogs are updated.

## Validation

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test knowledge discussions.tests.test_search discussions.tests.test_seo discussions.tests.test_languages moderation.test_roles
```

`knowledge/test_authoring.py` covers privacy, permissions, CSRF, verification,
sanitization, stale drafts, review decisions, resubmission, withdrawal races,
publication and approved version history.
