(() => {
  const root = document.querySelector("[data-library-root]");
  if (!root) return;

  const uploadForm = root.querySelector("[data-upload-form]");
  const dropzone = root.querySelector("[data-library-dropzone]");
  const progressPanel = root.querySelector("[data-upload-progress]");
  const progressStatus = progressPanel?.querySelector("[data-upload-status]");
  const progressMeter = progressPanel?.querySelector("[data-upload-meter]");

  const uploadFiles = (files) => {
    if (!uploadForm || !files?.length) return;

    const data = new FormData();
    const csrf = uploadForm.querySelector("[name=csrfmiddlewaretoken]");
    const folder = uploadForm.querySelector("[name=folder]");
    if (csrf) data.append("csrfmiddlewaretoken", csrf.value);
    if (folder) data.append("folder", folder.value);
    Array.from(files).forEach((file) => data.append("files", file));

    const request = new XMLHttpRequest();
    request.open("POST", uploadForm.action);
    request.setRequestHeader("X-Requested-With", "XMLHttpRequest");
    if (progressPanel) progressPanel.hidden = false;
    if (progressMeter) progressMeter.value = 0;

    request.upload.addEventListener("progress", (event) => {
      if (!event.lengthComputable) return;
      const percentage = Math.round((event.loaded / event.total) * 100);
      if (progressMeter) progressMeter.value = percentage;
      if (progressStatus) progressStatus.textContent = `${percentage}%`;
    });

    request.addEventListener("load", () => {
      let payload = {};
      try {
        payload = JSON.parse(request.responseText);
      } catch (_error) {
        payload = {};
      }
      if (request.status >= 200 && request.status < 300 && payload.redirect) {
        window.location.assign(payload.redirect);
        return;
      }
      if (progressStatus) {
        progressStatus.textContent =
          payload.errors?.join(" ") || progressPanel.dataset.uploadError;
      }
      if (progressMeter) progressMeter.removeAttribute("value");
    });

    request.addEventListener("error", () => {
      if (progressStatus) {
        progressStatus.textContent = progressPanel.dataset.networkError;
      }
      if (progressMeter) progressMeter.removeAttribute("value");
    });

    request.send(data);
  };

  root.querySelectorAll("[data-upload-input]").forEach((input) => {
    input.addEventListener("change", () => {
      uploadFiles(input.files);
      input.value = "";
    });
  });

  if (dropzone && uploadForm) {
    let dragDepth = 0;
    const hasFiles = (event) =>
      Array.from(event.dataTransfer?.types || []).includes("Files");

    dropzone.addEventListener("dragenter", (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      dragDepth += 1;
      dropzone.dataset.dragActive = "true";
    });

    dropzone.addEventListener("dragover", (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "copy";
    });

    dropzone.addEventListener("dragleave", (event) => {
      if (!hasFiles(event)) return;
      dragDepth = Math.max(0, dragDepth - 1);
      if (!dragDepth) delete dropzone.dataset.dragActive;
    });

    dropzone.addEventListener("drop", (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      dragDepth = 0;
      delete dropzone.dataset.dragActive;
      uploadFiles(event.dataTransfer.files);
    });
  }

  document.querySelectorAll("[data-dialog-open]").forEach((button) => {
    button.addEventListener("click", () => {
      const dialog = document.getElementById(button.dataset.dialogOpen);
      if (!dialog) return;
      dialog.showModal();
      dialog.querySelector("input:not([type=hidden])")?.focus();
    });
  });

  document.querySelectorAll("[data-dialog-close]").forEach((button) => {
    button.addEventListener("click", () => button.closest("dialog")?.close());
  });

  document.querySelectorAll("dialog").forEach((dialog) => {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
  });

  root.querySelectorAll("[data-submit-on-change]").forEach((control) => {
    control.addEventListener("change", () => control.form?.requestSubmit());
  });

  root.querySelectorAll("[data-copy-target]").forEach((button) => {
    button.addEventListener("click", async () => {
      const input = document.getElementById(button.dataset.copyTarget);
      if (!input) return;
      try {
        await navigator.clipboard.writeText(input.value);
      } catch (_error) {
        input.select();
        document.execCommand("copy");
      }
      const previous = button.textContent;
      button.textContent = button.dataset.copiedLabel;
      window.setTimeout(() => {
        button.textContent = previous;
      }, 1600);
    });
  });

  document.addEventListener("click", (event) => {
    document
      .querySelectorAll(".library-item-actions[open]")
      .forEach((details) => {
        if (!details.contains(event.target)) details.removeAttribute("open");
      });
  });
})();
