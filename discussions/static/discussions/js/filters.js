document.querySelectorAll("[data-auto-submit-filters]").forEach((form) => {
  form.addEventListener("change", (event) => {
    if (event.target.matches("select")) {
      form.requestSubmit();
    }
  });
});
