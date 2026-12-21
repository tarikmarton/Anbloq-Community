(() => {
  "use strict";

  document.querySelectorAll("[data-post-actions]").forEach((menu) => {
    const trigger = menu.querySelector("summary");
    const panel = menu.querySelector(".post-actions__panel");
    const items = () => [...panel.querySelectorAll("a[href], button:not(:disabled)")];
    const close = (restoreFocus = false) => {
      menu.open = false;
      if (restoreFocus) trigger.focus({ preventScroll: true });
    };

    menu.addEventListener("toggle", () => {
      trigger.setAttribute("aria-expanded", String(menu.open));
    });

    document.addEventListener("click", (event) => {
      if (menu.open && !menu.contains(event.target)) close();
    });

    document.addEventListener("focusin", (event) => {
      if (menu.open && !menu.contains(event.target)) close();
    });

    menu.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && menu.open) {
        event.preventDefault();
        event.stopPropagation();
        close(true);
        return;
      }

      if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      menu.open = true;
      const controls = items();
      const current = controls.indexOf(document.activeElement);
      const last = controls.length - 1;
      const next = event.key === "Home" ? 0 : event.key === "End" ? last :
        (current + (event.key === "ArrowUp" ? -1 : 1) + controls.length) % controls.length;
      // ArrowUp on the trigger enters at the last option.
      controls[current === -1 && event.key === "ArrowUp" ? last : next]?.focus();
    });

    panel.addEventListener("click", (event) => {
      if (event.target.closest("a[href]")) close(true);
    });

    // Let the form's own confirmation and interaction handlers run first.
    panel.addEventListener("submit", (event) => {
      if (!event.defaultPrevented) close(true);
    });

    window.addEventListener("pagehide", () => close());
  });
})();
