// Register the service worker so Anbloq can be installed and shows an offline page.
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {
      // Installation is optional; the site works normally without it.
    });
  });
}
