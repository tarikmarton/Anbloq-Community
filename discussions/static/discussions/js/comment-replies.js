(() => {
  "use strict";
  const form = document.getElementById("comment-form");
  if (!form) return;
  const parent = form.querySelector("#id_parent_comment_id");
  const preview = form.querySelector("[data-reply-preview]");
  const author = form.querySelector("[data-reply-preview-author]");
  const body = form.querySelector("#id_content");
  const panel = form.closest(".comment-composer-panel");
  const openComposer = () => {
    if (panel) panel.open = true;
  };
  const focusEditor = () => {
    const editor = form.querySelector('[data-editor-visual]:not([hidden]) [contenteditable="true"]') || body;
    editor.focus({ preventScroll: true });
  };
  if (window.location.hash === "#comment-form") openComposer();
  window.addEventListener("hashchange", () => {
    if (window.location.hash === "#comment-form") openComposer();
  });
  form.addEventListener("invalid", openComposer, true);
  const selectReply = (id, name) => {
    parent.value = id;
    author.textContent = name;
    preview.hidden = !id;
  };
  const clearQuote = () => form.querySelector("[data-quote-clear]")?.click();
  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-reply-trigger]");
    if (!trigger) return;
    event.preventDefault();
    clearQuote();
    selectReply(trigger.dataset.replyId, trigger.dataset.replyAuthor);
    openComposer();
    form.scrollIntoView({ behavior: "smooth", block: "center" });
    focusEditor();
  });
  form.querySelector("[data-reply-clear]")?.addEventListener("click", () => {
    selectReply("", "");
    clearQuote();
    focusEditor();
  });
  form.addEventListener("comment:quote", (event) => {
    openComposer();
    selectReply(event.detail.id, event.detail.author);
    focusEditor();
  });
})();
