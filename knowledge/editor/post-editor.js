import { Editor, Extension, Node } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import Placeholder from "@tiptap/extension-placeholder";
import { DOMParser } from "@tiptap/pm/model";
import { Plugin } from "@tiptap/pm/state";
import MarkdownIt from "markdown-it";
import { postMarkup } from "./post-markup.js";

const markdown = new MarkdownIt({ breaks: true, html: false, linkify: true });
const localImage = /^\/media\/(?:posts\/[0-9]+\/images\/(?:display|feed)|comments\/[0-9]+)\/[a-f0-9]{32}\.(?:webp|gif)$/;
const mediaKind = url => localImage.test(url) ? "image" : window.AnbloqEditorMedia?.mediaKind(url);
const safeLink = value => {
  if (!value || value.length > 2048 || /[\s\x00-\x1f\x7f\\]/.test(value)) return false;
  if (/^(#|\/(?!\/))/.test(value)) return true;
  if (!/^https?:\/\//i.test(value)) return false;
  try {
    const url = new URL(value);
    return !!url.hostname && !url.username && !url.password;
  } catch { return false; }
};

const PostMedia = Node.create({
  name: "postMedia", group: "inline", inline: true, atom: true,
  addAttributes() {
    return { url: { default: "" }, alt: { default: "" }, objectUrl: { default: null } };
  },
  parseHTML() {
    return [{
      tag: "img[src]",
      getAttrs(element) {
        const url = element.getAttribute("src");
        return mediaKind(url) ? { url, alt: element.getAttribute("alt") || "" } : false;
      },
    }];
  },
  renderHTML({ node }) {
    const { url, alt, objectUrl } = node.attrs;
    const kind = objectUrl ? "image" : mediaKind(url);
    const image = ["img", {
      src: objectUrl || url, alt, referrerpolicy: "no-referrer",
      class: kind === "emote" ? "post-emote" : "post-inline-image",
    }];
    return kind === "gif" ? ["span", { class: "post-gif" }, image] : image;
  },
});

const marks = { bold: "bold", italic: "italic", strike: "strike", code: "code" };
const nodes = { quote: "blockquote", list: "bulletList", ordered: "orderedList", codeblock: "codeBlock" };
const headings = { heading: 2, subheading: 3, smallheading: 4 };
const formatting = {
  bold: "toggleBold", italic: "toggleItalic", strike: "toggleStrike",
  quote: "toggleBlockquote", list: "toggleBulletList", ordered: "toggleOrderedList",
  code: "toggleCode", codeblock: "toggleCodeBlock", rule: "setHorizontalRule",
  undo: "undo", redo: "redo",
};

function preparePaste(html, fromMarkdown = false) {
  const template = document.createElement("template");
  template.innerHTML = html;
  // Whitespace between block elements is HTML layout, not an editable paragraph.
  for (const parent of [template.content, ...template.content.querySelectorAll("blockquote,ul,ol")]) {
    for (const child of Array.from(parent.childNodes)) {
      if (child.nodeType === 3 && !child.textContent.trim() &&
          (!child.previousSibling || /^(H[1-6]|P|DIV|PRE|BLOCKQUOTE|UL|OL|LI|HR)$/.test(child.previousSibling.nodeName)) &&
          (!child.nextSibling || /^(H[1-6]|P|DIV|PRE|BLOCKQUOTE|UL|OL|LI|HR)$/.test(child.nextSibling.nodeName))) child.remove();
    }
  }
  const fromEditor = template.content.querySelector("[data-pm-slice]");
  template.content.querySelectorAll("h1,h2,h3,h4,h5,h6").forEach(element => {
    const oldLevel = Number(element.tagName[1]);
    const level = Math.max(2, Math.min(4, oldLevel + (fromEditor ? 0 : 1)));
    if (level === oldLevel) return;
    const heading = document.createElement("h" + level);
    if (element.hasAttribute("data-pm-slice")) heading.setAttribute("data-pm-slice", element.getAttribute("data-pm-slice"));
    heading.append(...element.childNodes);
    element.replaceWith(heading);
  });
  template.content.querySelectorAll("img").forEach(image => {
    if (!mediaKind(image.getAttribute("src"))) image.replaceWith(image.getAttribute("alt") || "");
  });
  template.content.querySelectorAll("ol[start]").forEach(element => element.removeAttribute("start"));
  if (fromMarkdown) {
    // The Markdown renderer adds a final newline before every closing code tag.
    template.content.querySelectorAll("pre > code").forEach(code => {
      code.textContent = code.textContent.replace(/\n$/, "");
    });
  }
  return template;
}

function create(root, textarea) {
  const element = root.querySelector("[data-editor-visual]");
  const initial = root.querySelector("[data-editor-initial]");
  const validation = root.querySelector("[data-editor-validation]");
  const status = root.querySelector("[data-editor-status]");
  const label = textarea.labels[0];
  const limit = textarea.maxLength;
  initial.content.querySelectorAll(".post-gif__credit").forEach(credit => credit.remove());
  initial.content.querySelectorAll(".post-image-link").forEach(link => link.replaceWith(...link.childNodes));
  initial.content.querySelectorAll("[data-inline-upload]").forEach(upload => upload.replaceWith(upload.textContent));
  if (label && !label.id) label.id = textarea.id + "-label";
  const attributes = {
    role: "textbox", "aria-multiline": "true", dir: "auto",
    "aria-required": String(textarea.required), "aria-keyshortcuts": "Alt+F10",
    ...(label ? { "aria-labelledby": label.id } : { "aria-label": textarea.placeholder }),
  };
  for (const name of ["aria-describedby", "aria-invalid"]) {
    if (textarea.hasAttribute(name)) attributes[name] = textarea.getAttribute(name);
  }
  const description = [attributes["aria-describedby"], validation.id].filter(Boolean).join(" ");
  const limitExtension = Extension.create({
    name: "postLengthLimit",
    addProseMirrorPlugins: () => [new Plugin({
      filterTransaction(transaction, state) {
        if (!transaction.docChanged || limit < 0 || postMarkup(transaction.doc).length <= limit) return true;
        if (postMarkup(transaction.doc).length < postMarkup(state.doc).length) return true;
        status.textContent = root.dataset.limitError;
        return false;
      },
    })],
  });
  const editor = new Editor({
    element,
    content: initial.innerHTML,
    extensions: [
      StarterKit.configure({
        heading: { levels: [2, 3, 4] },
        link: { openOnClick: false, defaultProtocol: "https", isAllowedUri: safeLink },
        underline: false,
      }),
      PostMedia, limitExtension, Placeholder.configure({ placeholder: textarea.placeholder }),
    ],
    editorProps: {
      attributes,
      transformPastedHTML: html => preparePaste(html).innerHTML,
      clipboardTextParser(text, context, plain, view) {
        // Clipboard text can carry Markdown even without a rich HTML flavor.
        const template = plain ? document.createElement("template") : preparePaste(markdown.render(text), true);
        if (plain) {
          text.split(/\r\n?|\n/).forEach(line => {
            const paragraph = document.createElement("p");
            paragraph.textContent = line;
            template.content.append(paragraph);
          });
        }
        return DOMParser.fromSchema(view.state.schema).parseSlice(template.content, {
          context, preserveWhitespace: plain,
        });
      },
    },
  });
  const surface = editor.view.dom;
  const restore = selection => editor.chain().focus().setTextSelection(selection.range);
  const insert = (selection, content) => {
    const previous = editor.state.doc;
    restore(selection).insertContent(content).run();
    return editor.state.doc !== previous;
  };
  const media = (url, alt, objectUrl = null) => ({ type: "postMedia", attrs: { url, alt, objectUrl } });

  editor.on("update", () => {
    textarea.value = postMarkup(editor.state.doc);
    surface.removeAttribute("aria-invalid");
    surface.setAttribute("aria-describedby", description);
    validation.hidden = true;
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
  });
  textarea.addEventListener("invalid", event => {
    event.preventDefault();
    validation.textContent = textarea.validationMessage;
    validation.hidden = false;
    surface.setAttribute("aria-invalid", "true");
    surface.setAttribute("aria-describedby", description);
    editor.commands.focus();
  });
  label?.addEventListener("click", event => { event.preventDefault(); editor.commands.focus(); });
  textarea.hidden = true;
  element.hidden = false;
  initial.remove();

  return {
    surface,
    onSelection: callback => editor.on("transaction", callback),
    snapshot: () => ({ value: textarea.value, range: { from: editor.state.selection.from, to: editor.state.selection.to } }),
    restore: selection => restore(selection).run(),
    selectedText: ({ range }) => editor.state.doc.textBetween(range.from, range.to, " "),
    can: name => editor.can()[formatting[name]](),
    action(name) {
      const chain = editor.chain().focus();
      if (headings[name]) chain.toggleHeading({ level: headings[name] }).run();
      else if (formatting[name]) chain[formatting[name]]().run();
    },
    pressed(name) {
      if (headings[name]) return editor.isActive("heading", { level: headings[name] });
      const type = marks[name] || nodes[name];
      return type ? editor.isActive(type) : null;
    },
    insertSource(selection, url, text) {
      return safeLink(url) && insert(selection, { type: "text", text, marks: [{ type: "link", attrs: { href: url } }] });
    },
    insertMedia(selection, item) {
      if (mediaKind(item.url) !== item.kind) return false;
      const image = media(item.url, item.name || "");
      return insert(selection, item.kind === "gif"
        ? [{ type: "paragraph", content: [image] }, { type: "paragraph" }]
        : [image, { type: "text", text: " " }]);
    },
    insertImages(selection, items) {
      return insert(selection, [...items.map(item => ({
        type: "paragraph", content: [media("upload:" + item.key, "", item.url)],
      })), { type: "paragraph" }]);
    },
    selectDrop(event) {
      const point = editor.view.posAtCoords({ left: event.clientX, top: event.clientY });
      if (point) editor.commands.setTextSelection(point.pos);
    },
  };
}

window.AnbloqVisualPostEditor = { create };
