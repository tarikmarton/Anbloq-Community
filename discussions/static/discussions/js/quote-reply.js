(() => {
  "use strict";

  const form = document.querySelector("#comment-form");
  if (!form) return;

  const textField = form.querySelector("#id_quoted_text");
  const commentField = form.querySelector("#id_quoted_comment_id");
  const preview = form.querySelector("[data-quote-preview]");
  const previewText = form.querySelector("[data-quote-preview-text]");
  const previewSource = form.querySelector("[data-quote-preview-source]");
  const clearButton = form.querySelector("[data-quote-clear]");
  if (!textField || !commentField || !preview) return;

  const normalize = (value) => value.replace(/\s+/g, " ").trim();
  const authoredText = (node) => {
    const copy = node.cloneNode(true);
    copy.querySelectorAll('.link-preview').forEach(card => card.remove());
    copy.querySelectorAll('br').forEach(br => br.replaceWith(' '));
    copy.querySelectorAll('p, li, blockquote, h2, h3, h4').forEach(block => block.append(' '));
    return normalize(copy.textContent);
  };

  const selectedTextInside = (target) => {
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || selection.rangeCount === 0) return "";
    const range = selection.getRangeAt(0);
    if (!target.contains(range.commonAncestorContainer)) return "";
    return authoredText(range.cloneContents()).slice(0, 500);
  };

  const clearQuote = () => {
    textField.value = "";
    commentField.value = "";
    preview.hidden = true;
    previewText.textContent = "";
    previewSource.textContent = "";
  };

  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-quote-trigger]");
    if (!trigger) return;
    const target = document.getElementById(trigger.dataset.quoteTarget || "");
    if (!target) return;

    const sourceText = authoredText(target) || normalize(
      Array.from(target.querySelectorAll("img[alt]"), image => image.alt).join(" ")
    );
    const quote = selectedTextInside(target) || sourceText.slice(0, 420);
    if (!quote) return;

    textField.value = quote;
    commentField.value = trigger.dataset.quoteCommentId || "";
    previewText.textContent = quote;
    previewSource.textContent = [trigger.dataset.quoteAuthor, trigger.dataset.quoteDate]
      .filter(Boolean)
      .join(" · ");
    preview.hidden = false;
    form.dispatchEvent(new CustomEvent("comment:quote", { detail: { id: trigger.dataset.quoteCommentId || "", author: trigger.dataset.quoteAuthor || "" } }));
    form.scrollIntoView({ behavior: "smooth", block: "center" });
  });

  if (textField.value) {
    previewText.textContent = textField.value;
    preview.hidden = false;
  }

  clearButton?.addEventListener("click", clearQuote);
})();
