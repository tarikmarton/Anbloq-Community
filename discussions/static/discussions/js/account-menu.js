(() => {
  "use strict";
  const menu = document.querySelector("[data-account-menu]");
  if (!menu) return;
  const trigger = menu.querySelector("summary");
  const panel = menu.querySelector(".account-menu__panel");
  const moderation = panel.querySelector("[data-account-moderation]");
  const mobile = window.matchMedia("(max-width: 760px)");
  const panelHome = document.createComment("account panel location");
  panel.before(panelHome);

  const sheet = document.createElement("dialog");
  if (typeof sheet.showModal !== "function") return; // Native details remains the fallback.
  sheet.className = "account-sheet";
  sheet.id = "account-sheet";
  sheet.setAttribute("aria-labelledby", "account-menu-title");
  sheet.setAttribute("closedby", "any");
  document.body.append(sheet);
  document.documentElement.classList.add("account-menu-enhanced");
  let dragging = null;

  function closeSheet() {
    dragging = null;
    if (sheet.open) sheet.close();
    sheet.style.transform = "";
    menu.open = false;
    trigger.setAttribute("aria-expanded", "false");
    document.documentElement.classList.remove("account-sheet-open");
  }

  function layout() {
    closeSheet();
    if (mobile.matches) {
      sheet.append(panel);
      if (moderation) moderation.open = false;
      trigger.setAttribute("aria-controls", sheet.id);
      trigger.setAttribute("aria-haspopup", "dialog");
    } else {
      panelHome.after(panel);
      if (moderation) moderation.open = true;
      trigger.setAttribute("aria-controls", panel.id);
      trigger.removeAttribute("aria-haspopup");
    }
  }

  trigger.addEventListener("click", event => {
    if (!mobile.matches) return;
    event.preventDefault();
    if (sheet.open) { closeSheet(); return; }
    menu.open = true;
    trigger.setAttribute("aria-expanded", "true");
    panel.querySelector(".account-menu__scroll").scrollTop = 0;
    document.documentElement.classList.add("account-sheet-open");
    panel.querySelector("[data-account-close]").autofocus = true;
    sheet.showModal();
  });
  menu.addEventListener("toggle", () => trigger.setAttribute("aria-expanded", String(menu.open)));
  panel.querySelector("[data-account-close]").addEventListener("click", () => closeSheet());
  sheet.addEventListener("close", () => {
    // A rapid breakpoint change may already have opened a new sheet.
    if (!sheet.open) {
      dragging = null;
      menu.open = false;
      sheet.style.transform = "";
      trigger.setAttribute("aria-expanded", "false");
      document.documentElement.classList.remove("account-sheet-open");
    }
  });
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = event => {
      const rect = sheet.getBoundingClientRect();
      return event.clientY < rect.top || event.clientY > rect.bottom || event.clientX < rect.left || event.clientX > rect.right;
    };
    let pressedOutside = false;
    sheet.addEventListener("pointerdown", event => { pressedOutside = outside(event); });
    sheet.addEventListener("pointerup", event => { if (pressedOutside && outside(event)) closeSheet(); });
  }
  document.addEventListener("click", event => {
    if (!mobile.matches && menu.open && !menu.contains(event.target)) menu.open = false;
  });
  document.addEventListener("keydown", event => {
    if (!mobile.matches && event.key === "Escape" && menu.open) {
      menu.open = false;
      trigger.focus({ preventScroll: true });
    }
  });
  // Reset the overlay when a cached page is restored by browser Back.
  window.addEventListener("pagehide", closeSheet);
  mobile.addEventListener("change", layout);

  const dragHandle = panel.querySelector("[data-sheet-drag]");
  dragHandle.addEventListener("pointerdown", event => {
    if (!mobile.matches || !sheet.open || event.target.closest("button") || event.button !== 0) return;
    dragging = { pointer: event.pointerId, start: event.clientY, distance: 0 };
    dragHandle.setPointerCapture(event.pointerId);
  });
  dragHandle.addEventListener("pointermove", event => {
    if (!dragging || event.pointerId !== dragging.pointer) return;
    dragging.distance = Math.max(0, event.clientY - dragging.start);
    sheet.style.transform = `translateY(${dragging.distance}px)`;
  });
  const endDrag = event => {
    if (!dragging || event.pointerId !== dragging.pointer) return;
    const dismiss = event.type !== "pointercancel" && dragging.distance > Math.min(90, sheet.clientHeight * .15);
    dragging = null;
    sheet.style.transform = "";
    if (dismiss) closeSheet();
  };
  dragHandle.addEventListener("pointerup", endDrag);
  dragHandle.addEventListener("pointercancel", endDrag);
  layout();
})();
