import { Editor, Node, mergeAttributes } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import Image from "@tiptap/extension-image";
import { TableKit } from "@tiptap/extension-table";
import Subscript from "@tiptap/extension-subscript";
import Superscript from "@tiptap/extension-superscript";
import Highlight from "@tiptap/extension-highlight";
import Placeholder from "@tiptap/extension-placeholder";

const form = document.querySelector("[data-article-form]");
if (form) initialize(form);

function initialize(form) {
  const source = form.querySelector("[data-article-source]");
  const visual = form.querySelector("[data-visual-editor]");
  const toolbar = form.querySelector("[data-toolbar]");
  const preview = form.querySelector("[data-article-preview]");
  const outline = form.querySelector("[data-editor-outline]");
  const status = document.querySelector("[data-save-status]");
  const csrf = form.querySelector("[name=csrfmiddlewaretoken]").value;
  const token = form.querySelector("[name=revision_token]");
  const heading = form.querySelector("[data-heading]");
  const dialog = document.querySelector("[data-insert-dialog]");
  const insertForm = dialog.querySelector("form");
  const dialogLabels = dialog.querySelector("[data-dialog-labels]").dataset;
  const text = key => form.dataset[key] || "";
  let mode = "visual";
  let dirty = false;
  let sequence = 0;
  let saveTimer;
  let saving = null;
  let previewSequence = 0;
  let dialogKind = "";
  let dialogSelection = null;
  let navigating = false;
  let lastSaved = "";
  let savedStatus = status.textContent.trim();

  const safeURL = value => {
    try {
      const url = new URL(value);
      return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password && !/\s/.test(value);
    } catch { return false; }
  };

  const Citation = Node.create({
    name: "citation", group: "inline", inline: true, atom: true,
    addAttributes() {
      return {
        url: { default: "", parseHTML: element => element.getAttribute("data-source-url"), renderHTML: attrs => ({ "data-source-url": attrs.url }) },
        title: { default: "", parseHTML: element => element.getAttribute("data-source-title"), renderHTML: attrs => ({ "data-source-title": attrs.title }) },
      };
    },
    parseHTML() { return [{ tag: "cite[data-source-url]" }]; },
    renderHTML({ HTMLAttributes }) { return ["cite", mergeAttributes(HTMLAttributes), "[↗]"]; },
  });

  const editor = new Editor({
    element: visual,
    extensions: [
      StarterKit.configure({
        heading: { levels: [2, 3, 4] },
        link: { openOnClick: false, autolink: true, defaultProtocol: "https", isAllowedUri: safeURL },
      }),
      Image.configure({ allowBase64: false }), TableKit.configure({ table: { resizable: false } }),
      Subscript, Superscript, Highlight, Citation,
      Placeholder.configure({ placeholder: text("placeholder") }),
    ],
    content: source.value,
    editorProps: {
      attributes: { role: "textbox", "aria-multiline": "true", "aria-label": source.labels[0]?.textContent || "", dir: "auto" },
    },
    onUpdate: () => { source.value = editor.getHTML(); changed(); refresh(); },
    onSelectionUpdate: () => refresh(),
  });
  source.hidden = true;
  visual.hidden = false;
  toolbar.hidden = false;

  // Keep the fallback textarea's HTML untouched until the first edit. This also
  // avoids rewriting a draft simply because the editor normalized its markup.
  const snapshot = () => JSON.stringify([...new FormData(form).entries()].filter(([key]) => !["csrfmiddlewaretoken", "revision_token", "action"].includes(key)));
  lastSaved = snapshot();

  function changed() {
    sequence++;
    dirty = snapshot() !== lastSaved;
    status.textContent = dirty ? text("unsaved") : savedStatus;
    clearTimeout(saveTimer);
    if (dirty) saveTimer = setTimeout(() => saveDraft(), 8000);
  }

  function refresh() {
    const headings = [];
    const count = editor.getText({ blockSeparator: " " }).trim().split(/\s+/u).filter(Boolean).length;
    editor.state.doc.descendants((node, pos) => {
      if (node.type.name === "heading") headings.push({ text: node.textContent, level: node.attrs.level, pos });
    });
    form.querySelector("[data-word-count]").textContent = `${count} ${text("words")}`;
    outline.replaceChildren();
    if (!headings.length) {
      const item = document.createElement("li");
      item.textContent = text("emptyOutline");
      outline.append(item);
    }
    headings.forEach(item => {
      const li = document.createElement("li");
      li.dataset.level = item.level;
      const link = document.createElement("a");
      link.href = "#";
      link.textContent = item.text;
      link.addEventListener("click", event => {
        event.preventDefault();
        setMode("visual");
        editor.chain().focus().setTextSelection(item.pos + 1).scrollIntoView().run();
      });
      li.append(link);
      outline.append(li);
    });
    toolbar.querySelectorAll("[data-command]").forEach(button => {
      const command = button.dataset.command;
      if (!["undo", "redo", "clear", "horizontalRule"].includes(command)) button.setAttribute("aria-pressed", String(editor.isActive(command)));
      if (command === "undo") button.disabled = !editor.can().undo();
      if (command === "redo") button.disabled = !editor.can().redo();
    });
    heading.value = editor.isActive("heading") ? String(editor.getAttributes("heading").level) : "0";
    form.querySelector("[data-table-tools]").hidden = mode !== "visual" || !editor.isActive("table");
  }

  async function setMode(nextMode) {
    previewSequence++;
    if (mode === "source" && nextMode !== "source") editor.commands.setContent(source.value, { emitUpdate: false });
    if (mode === "visual") source.value = editor.getHTML();
    mode = nextMode;
    source.hidden = mode !== "source";
    visual.hidden = mode !== "visual";
    toolbar.hidden = mode !== "visual";
    preview.hidden = mode !== "preview";
    form.querySelectorAll("[data-mode]").forEach(button => button.setAttribute("aria-pressed", String(button.dataset.mode === mode)));
    refresh();
    if (mode === "preview") {
      const current = previewSequence;
      preview.textContent = "…";
      try {
        const response = await fetch(form.dataset.previewUrl, { method: "POST", body: new FormData(form), headers: { "X-CSRFToken": csrf, Accept: "application/json" }, credentials: "same-origin" });
        if (!response.ok || response.redirected) throw new Error("preview failed");
        const result = await response.json();
        if (current === previewSequence) preview.innerHTML = result.html; // Server-rendered, nh3-sanitized HTML only.
      } catch {
        if (current === previewSequence) preview.textContent = text("previewError");
      }
    }
  }
  form.querySelectorAll("[data-mode]").forEach(button => button.addEventListener("click", () => setMode(button.dataset.mode)));
  heading.addEventListener("change", () => {
    const level = Number(heading.value);
    if (level) editor.chain().focus().setHeading({ level }).run();
    else editor.chain().focus().setParagraph().run();
  });
  toolbar.querySelectorAll("[data-command]").forEach(button => button.addEventListener("click", () => {
    const command = button.dataset.command;
    const chain = editor.chain().focus();
    if (command === "clear") chain.unsetAllMarks().clearNodes().run();
    else if (command === "horizontalRule") chain.setHorizontalRule().run();
    else if (command === "undo" || command === "redo") chain[command]().run();
    else chain[`toggle${command[0].toUpperCase()}${command.slice(1)}`]().run();
    refresh();
  }));
  form.querySelectorAll("[data-table]").forEach(button => button.addEventListener("click", () => editor.chain().focus()[button.dataset.table]().run()));
  // Native buttons and select remain tabbable; arrow keys also move through the toolbar.
  toolbar.addEventListener("keydown", event => {
    if (!event.target.matches("button") || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const buttons = [...toolbar.querySelectorAll("button:not(:disabled), select")];
    const direction = document.documentElement.dir === "rtl" ? -1 : 1;
    const delta = (event.key === "ArrowRight" ? 1 : -1) * direction;
    const index = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1 : (buttons.indexOf(event.target) + delta + buttons.length) % buttons.length;
    event.preventDefault();
    buttons[index].focus();
  });

  toolbar.querySelectorAll("[data-dialog]").forEach(button => button.addEventListener("click", () => {
    dialogKind = button.dataset.dialog;
    dialogSelection = { from: editor.state.selection.from, to: editor.state.selection.to };
    insertForm.reset();
    dialog.querySelector("[data-dialog-title]").textContent = dialogLabels[dialogKind];
    dialog.querySelector("[data-dialog-error]").textContent = "";
    const isTable = dialogKind === "table";
    dialog.querySelector("[data-url-field]").hidden = isTable;
    dialog.querySelector("[data-label-field]").hidden = isTable;
    dialog.querySelector("[data-table-fields]").hidden = !isTable;
    insertForm.elements.url.required = !isTable;
    insertForm.elements.label.required = dialogKind === "image" || dialogKind === "citation";
    insertForm.elements.rows.disabled = !isTable;
    insertForm.elements.columns.disabled = !isTable;
    dialog.querySelector("[data-insert-label]").textContent = dialogKind === "image" ? dialogLabels.alt : dialogKind === "citation" ? dialogLabels.sourceTitle : dialogLabels.linkText;
    const link = editor.getAttributes("link");
    if (dialogKind === "link") {
      insertForm.elements.url.value = link.href || "";
      insertForm.elements.label.value = editor.state.doc.textBetween(dialogSelection.from, dialogSelection.to, " ");
    }
    if (dialogKind === "citation" && editor.isActive("citation")) {
      const citation = editor.getAttributes("citation");
      insertForm.elements.url.value = citation.url || "";
      insertForm.elements.label.value = citation.title || "";
    }
    if (dialogKind === "image" && editor.isActive("image")) {
      const image = editor.getAttributes("image");
      insertForm.elements.url.value = image.src || "";
      insertForm.elements.label.value = image.alt || "";
    }
    dialog.querySelector("[data-remove-link]").hidden = dialogKind !== "link" || !link.href;
    dialog.showModal();
    (isTable ? insertForm.elements.rows : insertForm.elements.url).focus();
  }));
  dialog.querySelectorAll("[data-close-dialog]").forEach(button => button.addEventListener("click", () => dialog.close()));
  dialog.querySelector("[data-remove-link]").addEventListener("click", () => {
    editor.chain().focus().setTextSelection(dialogSelection).extendMarkRange("link").unsetLink().run();
    dialog.close();
  });
  insertForm.addEventListener("submit", event => {
    event.preventDefault();
    const url = insertForm.elements.url.value.trim();
    const label = insertForm.elements.label.value.trim();
    if (dialogKind !== "table" && !safeURL(url)) {
      dialog.querySelector("[data-dialog-error]").textContent = text("invalidUrl");
      return;
    }
    const chain = editor.chain().focus().setTextSelection(
      ["image", "table"].includes(dialogKind) ? dialogSelection.to : dialogSelection,
    );
    if (dialogKind === "image") {
      if (editor.isActive("image")) editor.chain().focus().updateAttributes("image", { src: url, alt: label }).run();
      else chain.setImage({ src: url, alt: label }).run();
    }
    if (dialogKind === "citation") chain.insertContent({ type: "citation", attrs: { url, title: label } }).run();
    if (dialogKind === "table") chain.insertTable({ rows: Number(insertForm.elements.rows.value), cols: Number(insertForm.elements.columns.value), withHeaderRow: true }).run();
    if (dialogKind === "link") {
      if (dialogSelection.from === dialogSelection.to && !editor.isActive("link")) {
        chain.insertContent({ type: "text", text: label || url, marks: [{ type: "link", attrs: { href: url } }] }).run();
      } else chain.extendMarkRange("link").setLink({ href: url }).run();
    }
    dialog.close();
    refresh();
  });

  form.addEventListener("input", event => {
    if (!event.target.closest("[data-visual-editor]")) changed();
  });

  async function saveDraft() {
    if (!dirty || saving || navigating) return;
    const hasText = ["title", "summary", "topic", "edit_summary"].some(name => form.elements[name].value.trim());
    const hasBody = mode === "visual" ? !editor.isEmpty : source.value.trim();
    if (!token.value && !hasText && !hasBody) return;
    const startSequence = sequence;
    const data = new FormData(form);
    const savedSnapshot = snapshot();
    data.set("action", "save");
    status.textContent = text("saving");
    saving = (async () => {
      try {
        const response = await fetch(form.getAttribute("action") || location.pathname, { method: "POST", body: data, headers: { Accept: "application/json", "X-CSRFToken": csrf }, credentials: "same-origin" });
        if (!response.headers.get("content-type")?.includes("application/json")) throw new Error(text("saveError"));
        const result = await response.json();
        if (!response.ok || response.redirected) {
          const errors = Object.values(result.errors || {}).flat().map(error => error.message).join(" ");
          throw new Error(errors || result.error || text("saveError"));
        }
        token.value = result.revision_token;
        form.setAttribute("action", result.edit_url);
        history.replaceState(null, "", result.edit_url);
        lastSaved = savedSnapshot;
        dirty = startSequence !== sequence;
        savedStatus = text("saved");
        status.textContent = dirty ? text("unsaved") : savedStatus;
      } catch (error) {
        status.textContent = error.message || text("saveError");
        dirty = true;
      } finally { saving = null; }
    })();
    await saving;
    if (!navigating && dirty && startSequence !== sequence) saveTimer = setTimeout(() => saveDraft(), 8000);
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (navigating) return;
    navigating = true;
    clearTimeout(saveTimer);
    if (saving) await saving;
    if (mode === "visual") source.value = editor.getHTML();
    const action = document.createElement("input");
    action.type = "hidden";
    action.name = "action";
    action.value = event.submitter?.value || "save";
    form.append(action);
    HTMLFormElement.prototype.submit.call(form);
  });
  window.addEventListener("beforeunload", event => {
    if (dirty && !navigating) { event.preventDefault(); event.returnValue = text("leave"); }
  });
  refresh();
}
