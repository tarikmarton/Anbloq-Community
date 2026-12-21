(() => {
  "use strict";
  const commands = window.AnbloqPostComposer;
  if (!commands) return;

  document.querySelectorAll("[data-post-composer]").forEach(root => {
    if (root.dataset.ready) return;
    const textarea = root.querySelector("textarea");
    const toolbar = root.querySelector("[data-editor-toolbar]");
    const buttons = Array.from(toolbar.querySelectorAll("[data-editor-action]"));
    const count = root.querySelector("[data-editor-count]");
    const status = root.querySelector("[data-editor-status]");
    const limit = textarea.maxLength;
    const initialContent = commands.clearPendingUploads(textarea.value);
    const needsUpload = initialContent !== textarea.value;
    if (needsUpload) textarea.value = initialContent;
    const visual = window.AnbloqVisualPostEditor?.create(root, textarea);
    const snapshot = () => visual ? visual.snapshot()
      : { value: textarea.value, start: textarea.selectionStart, end: textarea.selectionEnd };
    const restore = selection => {
      if (visual) visual.restore(selection);
      else {
        textarea.focus({ preventScroll: true });
        textarea.setSelectionRange(selection.start, selection.end);
      }
    };
    const history = visual ? null : new commands.History(snapshot());
    const number = new Intl.NumberFormat(document.documentElement.lang || "en");
    let replaying = false;
    let toolbarIndex = 0;
    let mediaPicker = null;
    let imageSelection = null;
    let sourceSelection = null;
    const imageRoot = root.querySelector('[data-image-uploader]');
    const sourcePanel = root.querySelector('[data-editor-source-panel]');
    const sourceUrl = root.querySelector('[data-editor-source-url]');
    const sourceTitle = root.querySelector('[data-editor-source-title]');
    const uploadStatus = root.querySelector('[data-editor-upload-status]');
    if (needsUpload) {
      uploadStatus.textContent = root.dataset.uploadReselect;
      uploadStatus.hidden = false;
    }

    function closeSource(focus = false) {
      if (!sourcePanel) return;
      sourcePanel.hidden = true;
      sourcePanel.querySelectorAll('input, select').forEach(field => { field.disabled = true; });
      sourceUrl.setCustomValidity('');
      buttons.find(button => button.dataset.editorAction === 'sources')?.setAttribute('aria-expanded', 'false');
      if (focus && sourceSelection) restore(sourceSelection);
      sourceSelection = null;
    }

    function openSource() {
      if (!sourcePanel) return;
      if (mediaPicker) mediaPicker.close();
      sourceSelection = snapshot();
      sourcePanel.hidden = false;
      sourcePanel.querySelectorAll('input, select').forEach(field => { field.disabled = false; });
      sourceUrl.value = '';
      sourceTitle.value = (visual ? visual.selectedText(sourceSelection)
        : textarea.value.slice(sourceSelection.start, sourceSelection.end)).slice(0, 180);
      const choice = sourcePanel.querySelector('[data-editor-source-choice]');
      if (choice) choice.value = '';
      buttons.find(button => button.dataset.editorAction === 'sources').setAttribute('aria-expanded', 'true');
      sourceUrl.focus();
    }

    function insertSource() {
      let url;
      try { url = new URL(sourceUrl.value.trim()); } catch (_) { /* Report below. */ }
      const valid = url && ['http:', 'https:'].includes(url.protocol) && url.hostname && !url.username && !/[\s\x00-\x1f\x7f]/.test(sourceUrl.value);
      sourceUrl.setCustomValidity(valid ? '' : root.dataset.invalidLink);
      if (!valid) { sourceUrl.reportValidity(); return; }
      const selection = sourceSelection;
      const title = (sourceTitle.value.trim() || url.hostname).replace(/[\[\]\r\n]/g, ' ');
      closeSource(true);
      if (visual) visual.insertSource(selection, url.href, title);
      else apply(commands.format(textarea.value, selection.start, selection.end, 'link', { url: url.href, text: title }));
    }

    function announce(message) { status.textContent = message; }

    function update() {
      count.textContent = `${number.format(textarea.value.length)} / ${number.format(limit)}`;
      count.classList.toggle("is-near-limit", textarea.value.length >= limit * .9);
      buttons.find(button => button.dataset.editorAction === "undo").disabled = !(visual ? visual.can("undo") : history.canUndo);
      buttons.find(button => button.dataset.editorAction === "redo").disabled = !(visual ? visual.can("redo") : history.canRedo);
      if (buttons[toolbarIndex].disabled) toolbarIndex = 0;
      buttons.forEach((button, index) => {
        button.tabIndex = index === toolbarIndex ? 0 : -1;
        const pressed = visual ? visual.pressed(button.dataset.editorAction) : null;
        if (pressed !== null) button.setAttribute("aria-pressed", String(pressed));
      });
    }

    function apply(result, restore = false) {
      if (!result) return false;
      if (limit >= 0 && result.value.length > limit) {
        announce(root.dataset.limitError);
        return false;
      }
      if (!restore) history.rememberSelection(snapshot());
      textarea.value = result.value;
      textarea.focus({ preventScroll: true });
      textarea.setSelectionRange(result.start, result.end);
      replaying = restore;
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
      replaying = false;
      return true;
    }

    function action(name) {
      if (name === 'sources') { openSource(); return; }
      closeSource();
      if (name === 'images') {
        if (mediaPicker) mediaPicker.close();
        imageSelection = snapshot();
        imageRoot?.querySelector('input[type="file"]')?.click();
        return;
      }
      if (name === "gif" || name === "emote") {
        if (mediaPicker) mediaPicker.open(name);
        return;
      }
      if (mediaPicker) mediaPicker.close();
      if (visual) { visual.action(name); return; }
      if (name === "undo" || name === "redo") {
        history.rememberSelection(snapshot());
        apply(history[name](), true);
        update();
        return;
      }
      const selection = snapshot();
      if (apply(commands.format(selection.value, selection.start, selection.end, name, {
        placeholder: name === "codeblock" ? root.dataset.codePlaceholder : root.dataset.textPlaceholder,
      }))) announce(root.dataset.formatMessage);
    }

    if (!visual) textarea.addEventListener("beforeinput", event => {
      history.rememberSelection(snapshot());
      if (event.inputType === "historyUndo" || event.inputType === "historyRedo") {
        if (event.cancelable) {
          event.preventDefault();
          action(event.inputType === "historyUndo" ? "undo" : "redo");
        }
      }
    });
    textarea.addEventListener("input", event => {
      closeSource();
      if (!visual && !replaying) {
        const group = event.inputType === "insertText" && event.data && !/\s/.test(event.data)
          ? "typing" : event.inputType === "deleteContentBackward" ? "delete" : "";
        history.record(snapshot(), group);
      }
      announce("");
      update();
    });
    if (!visual) textarea.addEventListener("select", () => history.rememberSelection(snapshot()));
    const surface = visual ? visual.surface : textarea;
    surface.addEventListener("keydown", event => {
      if (event.isComposing) return;
      const key = event.key.toLowerCase();
      if (!visual && (event.ctrlKey || event.metaKey) && !event.altKey) {
        const name = { b: "bold", i: "italic", z: event.shiftKey ? "redo" : "undo", y: "redo" }[key];
        if (name) { event.preventDefault(); action(name); return; }
      }
      if (event.altKey && event.key === "F10") {
        event.preventDefault();
        buttons[toolbarIndex].focus();
      } else if (!visual && event.key === "Enter" && !event.shiftKey && !event.ctrlKey && !event.metaKey && !event.altKey) {
        const result = commands.continueList(textarea.value, textarea.selectionStart, textarea.selectionEnd);
        if (result) { event.preventDefault(); apply(result); }
      }
    });
    buttons.forEach((button, index) => {
      const shortcut = button.dataset.shortcut;
      button.title = button.getAttribute("aria-label") + (shortcut ? ` (Ctrl+${shortcut})` : "");
      if (shortcut) button.setAttribute("aria-keyshortcuts", `Control+${shortcut.toLowerCase()} Meta+${shortcut.toLowerCase()}`);
      button.addEventListener("focus", () => { toolbarIndex = index; update(); });
      button.addEventListener("click", () => action(button.dataset.editorAction));
    });
    toolbar.addEventListener("keydown", event => {
      const enabled = buttons.filter(button => !button.disabled);
      const current = enabled.indexOf(document.activeElement);
      const direction = getComputedStyle(toolbar).direction === "rtl" ? -1 : 1;
      let next;
      if (event.key === "Home") next = 0;
      if (event.key === "End") next = enabled.length - 1;
      if (event.key === "ArrowRight") next = (current + direction + enabled.length) % enabled.length;
      if (event.key === "ArrowLeft") next = (current - direction + enabled.length) % enabled.length;
      if (next !== undefined) { event.preventDefault(); enabled[next].focus(); }
    });
    sourcePanel?.querySelector('[data-editor-source-insert]').addEventListener('click', insertSource);
    sourcePanel?.querySelector('[data-editor-source-cancel]').addEventListener('click', () => closeSource(true));
    sourceUrl?.addEventListener('input', () => sourceUrl.setCustomValidity(''));
    sourcePanel?.querySelector('[data-editor-source-choice]')?.addEventListener('change', event => {
      const option = event.target.selectedOptions[0];
      sourceUrl.value = option?.dataset.url || '';
      sourceTitle.value = option?.dataset.title || '';
      sourceUrl.setCustomValidity('');
    });
    sourcePanel?.addEventListener('keydown', event => {
      if (event.key === 'Escape') { event.preventDefault(); closeSource(true); }
      if (event.key === 'Enter' && event.target.tagName === 'INPUT') { event.preventDefault(); insertSource(); }
    });
    root.addEventListener('composer:images-added', event => {
      const selection = imageSelection && imageSelection.value === textarea.value ? imageSelection : snapshot();
      const added = visual ? visual.insertImages(selection, event.detail.items) : insertImageMarkup(selection, event.detail.items);
      if (!added) {
        event.preventDefault();
        uploadStatus.hidden = false;
        uploadStatus.textContent = root.dataset.limitError;
      }
      imageSelection = null;
    });
    function insertImageMarkup(selection, items) {
      const markup = items.map(item => `![](upload:${item.key})`).join('\n\n');
      const inserted = '\n\n' + markup + '\n\n';
      const position = selection.start + inserted.length;
      return apply({ value: textarea.value.slice(0, selection.start) + inserted + textarea.value.slice(selection.end), start: position, end: position });
    }
    root.addEventListener('composer:image-status', event => {
      if (uploadStatus.textContent !== event.detail.message) uploadStatus.textContent = event.detail.message;
      uploadStatus.hidden = !event.detail.message;
    });
    ['drop', 'paste'].forEach(name => surface.addEventListener(name, event => {
      const files = (event.dataTransfer || event.clipboardData)?.files;
      if (!files?.length || !imageRoot) return;
      event.preventDefault();
      if (visual) {
        event.stopImmediatePropagation();
        if (name === 'drop') visual.selectDrop(event);
      }
      imageSelection = snapshot();
      imageRoot.dispatchEvent(new CustomEvent('composer:add-files', { detail: { files } }));
    }, Boolean(visual)));
    root.dataset.ready = "true";
    const inlineFlag = textarea.form.querySelector('[name="inline_editor"]');
    if (inlineFlag) inlineFlag.value = '1';
    if (window.AnbloqEditorMedia) mediaPicker = window.AnbloqEditorMedia.init(root, {
      snapshot, apply, announce, restore, insertMedia: visual ? visual.insertMedia : null,
    });
    if (!mediaPicker) buttons.filter(button => ["gif", "emote"].includes(button.dataset.editorAction)).forEach(button => { button.hidden = true; button.disabled = true; });
    root.classList.add("post-composer--enhanced");
    root.querySelectorAll("[data-editor-controls]").forEach(element => { element.hidden = false; });
    toolbar.hidden = false;
    const help = document.getElementById(`${textarea.id}-help`);
    if (help) help.hidden = true;
    if (visual) visual.onSelection(update);
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
  });
})();
