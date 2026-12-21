(() => {
  "use strict";
  const panel = document.getElementById("badge-info-panel");
  if (!panel) return;
  const panelHome = panel.parentElement;
  const name = panel.querySelector("#badge-info-name");
  const description = panel.querySelector("#badge-info-description");
  let active = null;

  const close = (restoreFocus = false) => {
    if (!active) return;
    const previous = active;
    previous.setAttribute("aria-expanded", "false");
    active = null;
    panel.hidden = true;
    if (restoreFocus && previous.isConnected) previous.focus({ preventScroll: true });
  };

  const position = () => {
    const rect = active.getBoundingClientRect();
    const margin = 12;
    const width = panel.offsetWidth;
    const height = panel.offsetHeight;
    const left = Math.max(margin, Math.min(rect.left + rect.width / 2 - width / 2,
      document.documentElement.clientWidth - width - margin));
    const above = rect.top - height - 8;
    const top = above >= margin ? above : Math.max(margin,
      Math.min(rect.bottom + 8, window.innerHeight - height - margin));
    panel.style.left = `${left}px`;
    panel.style.top = `${top}px`;
  };

  document.addEventListener("click", (event) => {
    const trigger = event.target.closest(".badge-info-trigger");
    if (trigger) {
      event.preventDefault();
      event.stopPropagation();
      if (trigger === active) {
        close(true);
        return;
      }
      close();
      active = trigger;
      const host = trigger.closest("dialog[open]") || panelHome;
      if (panel.parentElement !== host) host.append(panel);
      name.textContent = trigger.dataset.badgeName;
      description.textContent = trigger.dataset.badgeDescription;
      active.setAttribute("aria-expanded", "true");
      panel.hidden = false;
      position();
      panel.focus({ preventScroll: true });
    } else if (event.target.closest("[data-badge-close]")) {
      close(true);
    } else if (!panel.contains(event.target)) {
      close();
    }
  }, true);

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && active) {
      event.preventDefault();
      event.stopPropagation();
      close(true);
    }
  }, true);
  document.addEventListener("focusin", (event) => {
    if (active && event.target !== active && !panel.contains(event.target)) close();
  });
  window.addEventListener("resize", () => close());
  window.addEventListener("scroll", () => close(), { capture: true, passive: true });
  document.addEventListener("close", (event) => {
    if (event.target.contains(panel)) {
      close();
      panelHome.append(panel);
    }
  }, true);
})();
