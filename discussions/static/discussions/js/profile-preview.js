(() => {
  "use strict";

  const root = document.querySelector("[data-profile-preview-root]");
  if (!root) return;

  const nameInput = root.querySelector("#id_display_name");
  const bioInput = root.querySelector("#id_bio");
  const accentInput = root.querySelector("#id_accent_color");
  const namePreview = root.querySelector("[data-preview-name]");
  const bioPreview = root.querySelector("[data-preview-bio]");
  const previewCard = root.querySelector(".profile-edit-preview");

  const updateText = () => {
    if (nameInput && namePreview) namePreview.textContent = nameInput.value.trim() || namePreview.dataset.fallback || "@";
    if (bioInput && bioPreview) bioPreview.textContent = bioInput.value.trim() || bioPreview.dataset.fallback || "";
  };

  nameInput?.addEventListener("input", updateText);
  bioInput?.addEventListener("input", updateText);
  accentInput?.addEventListener("input", () => {
    previewCard?.style.setProperty("--profile-accent", accentInput.value);
  });
  updateText();
})();
