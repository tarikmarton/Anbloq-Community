(() => {
  "use strict";

  const panel = document.getElementById("notification-popover");
  if (typeof panel?.showPopover !== "function") return;

  const home = panel.parentElement;
  const close = panel.querySelector("[data-notification-close]");
  const loading = panel.querySelector("[data-notification-loading]");
  const results = panel.querySelector("[data-notification-results]");
  const retry = panel.querySelector("[data-notification-retry]");
  const mobile = matchMedia("(max-width: 760px)");
  const buttons = Array.from(document.querySelectorAll("[data-notification-trigger]"), link => {
    const button = document.createElement("button");
    button.type = "button";
    for (const { name, value } of link.attributes) {
      if (name !== "href") button.setAttribute(name, value);
    }
    button.setAttribute("aria-haspopup", "dialog");
    button.setAttribute("aria-controls", panel.id);
    button.setAttribute("aria-expanded", "false");
    button.append(...link.childNodes);
    link.replaceWith(button);
    return button;
  });
  const bell = buttons.find(button => button.classList.contains("notification-link"));
  let trigger = null;
  let request = null;

  function position() {
    if (mobile.matches) return;
    const rect = bell.getBoundingClientRect();
    const end = getComputedStyle(bell).direction === "rtl"
      ? rect.left : document.documentElement.clientWidth - rect.right;
    panel.style.setProperty("--notification-popover-top", `${rect.bottom + 8}px`);
    panel.style.setProperty("--notification-popover-end", `${end}px`);
  }

  async function load() {
    request?.abort();
    const pending = new AbortController();
    request = pending;
    const timeout = setTimeout(() => pending.abort(), 10000);
    loading.hidden = false;
    retry.hidden = true;
    results.replaceChildren();

    try {
      const response = await fetch(panel.dataset.url, {
        credentials: "same-origin", cache: "no-store", redirect: "error", signal: pending.signal,
      });
      if (!response.ok) throw new Error("Notification preview unavailable");
      const documentFragment = new DOMParser().parseFromString(await response.text(), "text/html");
      const preview = documentFragment.querySelector("[data-notification-preview]");
      if (!preview) throw new Error("Notification preview missing");
      if (request !== pending || !panel.matches(":popover-open")) return;

      results.replaceChildren(preview);
      for (const button of buttons) {
        const count = button.querySelector(".notification-count");
        count.textContent = preview.dataset.count;
        count.hidden = !preview.dataset.count;
        button.setAttribute("aria-label", preview.dataset.label);
      }
    } catch {
      if (request === pending && panel.matches(":popover-open")) retry.hidden = false;
    } finally {
      clearTimeout(timeout);
      if (request === pending) loading.hidden = true;
    }
  }

  for (const button of buttons) {
    button.addEventListener("click", () => {
      if (panel.matches(":popover-open")) {
        panel.hidePopover();
        return;
      }
      const accountSheet = button.closest("dialog");
      const container = accountSheet || home;
      if (panel.parentElement !== container) container.append(panel);
      trigger = mobile.matches ? button : bell;
      if (!mobile.matches && button !== bell) button.closest("details").open = false;
      position();
      trigger.focus({ preventScroll: true });
      panel.showPopover({ source: trigger });
      load();
    });
  }

  panel.addEventListener("toggle", () => {
    const open = panel.matches(":popover-open");
    for (const button of buttons) button.setAttribute("aria-expanded", String(open && button === trigger));
    if (!open) request?.abort();
  });
  close.addEventListener("click", () => {
    panel.hidePopover();
    trigger.focus({ preventScroll: true });
  });
  retry.addEventListener("click", () => {
    close.focus();
    load();
  });
  window.addEventListener("resize", () => {
    if (panel.matches(":popover-open")) position();
  });
  mobile.addEventListener("change", () => panel.hidePopover());
  document.getElementById("account-sheet")?.addEventListener("close", () => {
    if (panel.closest("dialog")) panel.hidePopover();
  });
  window.addEventListener("pagehide", () => {
    panel.hidePopover();
    request?.abort();
  });
})();
