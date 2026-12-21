# Third-party notices and content scope

The [software license](LICENSE) covers original Anbloq code. Separate notices apply to material distributed with the application.

| Component | Notice or source |
| --- | --- |
| Inter font files | [SIL Open Font License 1.1](discussions/share_fonts/LICENSE.txt) |
| KaTeX 0.16.22 and bundled assets | [MIT notice](knowledge/static/knowledge/vendor/katex/LICENSE) and [upstream](https://github.com/KaTeX/KaTeX/tree/v0.16.22) |
| Visual and knowledge editors | [Dependency lock](knowledge/editor/package-lock.json), [license notices](knowledge/static/knowledge/js/article-editor.LICENSE.txt) and [build script](knowledge/editor/build.mjs) |
| Python libraries | [Runtime dependencies](requirements.txt) are installed separately. Retain their license notices when distributing an installation. |

## Editorial material and branding

The software license does not grant rights to the Anbloq name and logos, badges, illustrations, editorial collections in `knowledge/migrations/data/`, or text embedded in article migrations. Review permissions for these items separately before redistribution. The application uses some of these files during database migration.

User submissions and remotely imported articles retain their own rights and attribution requirements. Preserve source, revision and license information for imported material. Never package a running site's database or uploads as example content.
