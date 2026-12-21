// Google's sign-in script is only loaded after an explicit click, so no data
// reaches Google before the visitor chooses to sign in with Google.
(() => {
  document.querySelectorAll("[data-google-signin-load]").forEach((button) => {
    button.addEventListener("click", () => {
      const providers = button.closest(".external-signin__providers");
      const panel = providers?.querySelector("[data-google-signin-panel]");
      if (!panel || button.disabled) {
        return;
      }
      button.disabled = true;
      button.querySelector("[data-google-signin-label]").textContent = button.dataset.loadingText;
      panel.hidden = false;
      panel.querySelector(".g_id_signin").dataset.width = String(Math.min(320, providers.clientWidth));

      const script = document.createElement("script");
      script.src = button.dataset.scriptSrc;
      script.async = true;
      script.addEventListener("load", () => {
        button.hidden = true;
      });
      script.addEventListener("error", () => {
        button.disabled = false;
        button.querySelector("[data-google-signin-label]").textContent = button.dataset.errorText;
        panel.hidden = true;
      });
      document.head.append(script);
    });
  });
})();
