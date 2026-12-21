(() => {
  const dialog = document.querySelector("[data-guest-auth-dialog]");
  if (typeof dialog?.showModal !== "function" || document.documentElement.hasAttribute("data-style-error")) return;

  const key = "anbloq-guest-auth-shown";
  try {
    if (sessionStorage.getItem(key)) return;
  } catch {
    // The prompt still works when the browser blocks storage.
  }

  dialog.showModal();
  dialog.addEventListener("close", () => {
    try {
      sessionStorage.setItem(key, "1");
    } catch {
      // Dismissing the current dialog does not depend on storage.
    }
  }, { once: true });
  window.addEventListener("pagehide", () => dialog.close(), { once: true });
})();
