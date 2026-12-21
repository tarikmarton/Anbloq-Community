(() => {
  document.querySelectorAll("[data-source-editor]").forEach((root) => {
    const field = root.querySelector("textarea");
    const library = root.querySelector("[data-source-library]");
    const choice = root.querySelector("[data-source-choice]");
    const insert = root.querySelector("[data-source-insert]");
    const status = root.querySelector("[data-source-status]");
    if (!field || !library || !choice || !insert || !status) return;

    library.hidden = false;
    choice.addEventListener("change", () => { insert.disabled = !choice.value; });
    insert.addEventListener("click", () => {
      const selected = choice.selectedOptions[0];
      const url = selected?.dataset.sourceUrl;
      if (!url) return;
      const existing = field.value.split(/\r?\n/).map((line) => line.split("|", 1)[0].trim());
      if (existing.includes(url)) {
        status.textContent = root.dataset.duplicate;
        field.focus();
        return;
      }
      const title = (selected.dataset.sourceTitle || "").replace(/[\r\n|]/g, " ").trim();
      const line = title ? `${url} | ${title}` : url;
      field.value = [field.value.trimEnd(), line].filter(Boolean).join("\n");
      field.dispatchEvent(new Event("input", { bubbles: true }));
      status.textContent = root.dataset.added;
      choice.value = "";
      insert.disabled = true;
      field.focus();
    });
  });
})();
