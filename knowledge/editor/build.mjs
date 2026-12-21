import { build } from "esbuild";
import { readFileSync, writeFileSync, existsSync, readdirSync } from "node:fs";
import { join } from "node:path";

const bundles = {
  "editor.js": "../static/knowledge/js/article-editor.js",
  "post-editor.js": "../../discussions/static/discussions/js/post-visual-editor.js",
};
await Promise.all(Object.entries(bundles).map(([entry, outfile]) => build({
  entryPoints: [entry], bundle: true, minify: true, format: "iife",
  target: "es2022", outfile, legalComments: "inline",
  // Escape semantic trailing spaces in the post bundle's Markdown strings.
  ...(entry === "post-editor.js" ? { supported: { "template-literal": false } } : {}),
})));
const lock = JSON.parse(readFileSync("package-lock.json", "utf8"));
const licenses = [];
for (const [directory, metadata] of Object.entries(lock.packages)) {
  if (!directory || metadata.dev || !existsSync(directory)) continue;
  for (const file of readdirSync(directory).filter(name => /^licen[sc]e([.-]|$)/i.test(name))) {
    licenses.push(`${directory} ${metadata.version}\n${readFileSync(join(directory, file), "utf8")}`);
  }
}
writeFileSync("../static/knowledge/js/article-editor.LICENSE.txt", licenses.join("\n\n----------------\n\n"));
