(() => {
  const dialog = document.querySelector("[data-profile-image-cropper]");
  const inputs = [...document.querySelectorAll("input[type='file'][data-profile-crop]")];

  if (!dialog || !inputs.length || typeof dialog.showModal !== "function") {
    return;
  }

  const viewport = dialog.querySelector("[data-crop-viewport]");
  const cropImage = dialog.querySelector("[data-crop-image]");
  const title = dialog.querySelector("[data-crop-title]");
  const zoomInput = dialog.querySelector("[data-crop-zoom]");
  const applyButton = dialog.querySelector("[data-crop-apply]");
  const status = dialog.querySelector("[data-crop-status]");
  const cancelButtons = dialog.querySelectorAll("[data-crop-cancel]");
  const moveButtons = dialog.querySelectorAll("[data-crop-move]");

  if (!viewport || !cropImage || !title || !zoomInput || !applyButton || !status) {
    return;
  }

  const state = {
    activeInput: null,
    objectUrl: "",
    naturalWidth: 0,
    naturalHeight: 0,
    viewportWidth: 0,
    viewportHeight: 0,
    baseScale: 1,
    zoom: 1,
    offsetX: 0,
    offsetY: 0,
    pointerId: null,
    pointerX: 0,
    pointerY: 0,
    cropApplied: false,
    isReady: false,
    generation: 0,
    exporting: false,
  };

  const setDialogStatus = (message, isError = false) => {
    status.textContent = message;
    status.classList.toggle("profile-cropper__status--error", isError);
  };

  const setFieldStatus = (input, message, isError = false) => {
    const field = input.closest(".form-field");
    if (!field) {
      return;
    }

    let result = field.querySelector("[data-profile-crop-result]");
    if (!result) {
      result = document.createElement("p");
      result.className = "profile-crop-result";
      result.dataset.profileCropResult = "";
      result.setAttribute("role", "status");
      field.append(result);
    }

    result.textContent = message;
    result.classList.toggle("profile-crop-result--error", isError);
  };

  const showPickedImage = (input, file) => {
    const picker = input.closest("[data-image-picker]");
    const preview = picker?.querySelector("[data-image-picker-preview]");
    if (!preview) {
      return;
    }
    if (preview.src.startsWith("blob:")) {
      URL.revokeObjectURL(preview.src);
    }
    preview.src = URL.createObjectURL(file);
    preview.hidden = false;
    picker.querySelector("[data-image-picker-empty]")?.setAttribute("hidden", "");
  };

  const revokeObjectUrl = () => {
    if (state.objectUrl) {
      URL.revokeObjectURL(state.objectUrl);
      state.objectUrl = "";
    }
  };

  const renderedScale = () => state.baseScale * state.zoom;

  const clampOffsets = () => {
    const width = state.naturalWidth * renderedScale();
    const height = state.naturalHeight * renderedScale();
    state.offsetX = Math.min(0, Math.max(state.viewportWidth - width, state.offsetX));
    state.offsetY = Math.min(0, Math.max(state.viewportHeight - height, state.offsetY));
  };

  const render = () => {
    if (!state.isReady || !dialog.open) {
      return;
    }

    const scale = renderedScale();
    cropImage.style.inlineSize = `${state.naturalWidth * scale}px`;
    cropImage.style.blockSize = `${state.naturalHeight * scale}px`;
    cropImage.style.transform = `translate3d(${state.offsetX}px, ${state.offsetY}px, 0)`;
  };

  const measureViewport = ({ preserveCenter = false } = {}) => {
    if (!state.isReady) {
      return;
    }

    const oldScale = renderedScale();
    const focalX = preserveCenter
      ? (state.viewportWidth / 2 - state.offsetX) / oldScale
      : state.naturalWidth / 2;
    const focalY = preserveCenter
      ? (state.viewportHeight / 2 - state.offsetY) / oldScale
      : state.naturalHeight / 2;
    const bounds = viewport.getBoundingClientRect();

    state.viewportWidth = bounds.width;
    state.viewportHeight = bounds.height;
    state.baseScale = Math.max(
      state.viewportWidth / state.naturalWidth,
      state.viewportHeight / state.naturalHeight,
    );

    const scale = renderedScale();
    state.offsetX = state.viewportWidth / 2 - focalX * scale;
    state.offsetY = state.viewportHeight / 2 - focalY * scale;
    clampOffsets();
    render();
  };

  const moveImage = (direction, distance = 12) => {
    if (!state.isReady) {
      return;
    }

    if (direction === "left") state.offsetX -= distance;
    if (direction === "right") state.offsetX += distance;
    if (direction === "up") state.offsetY -= distance;
    if (direction === "down") state.offsetY += distance;
    clampOffsets();
    render();
  };

  const closeDialog = () => {
    if (dialog.open) {
      dialog.close("cancel");
    }
  };

  const resetDialog = () => {
    state.generation += 1;
    cropImage.onload = null;
    cropImage.onerror = null;
    viewport.classList.remove("profile-cropper__viewport--dragging");
    cropImage.removeAttribute("src");
    cropImage.removeAttribute("style");
    state.activeInput = null;
    state.naturalWidth = 0;
    state.naturalHeight = 0;
    state.pointerId = null;
    state.isReady = false;
    state.exporting = false;
    setDialogStatus("");
    revokeObjectUrl();
  };

  const openCropper = (input, file) => {
    const generation = ++state.generation;
    state.activeInput = input;
    state.cropApplied = false;
    state.zoom = 1;
    state.offsetX = 0;
    state.offsetY = 0;
    state.isReady = false;
    state.exporting = false;
    zoomInput.value = "1";
    applyButton.disabled = true;
    setDialogStatus("");
    revokeObjectUrl();

    const kind = input.dataset.profileCrop;
    dialog.dataset.cropKind = kind;
    dialog.style.setProperty("--crop-aspect", input.dataset.cropAspect || "1");
    title.textContent = kind === "banner"
      ? dialog.dataset.bannerTitle
      : dialog.dataset.avatarTitle;

    state.objectUrl = URL.createObjectURL(file);
    // Wait for the displayed image itself, not a separate preload image.
    cropImage.onload = () => {
      if (generation !== state.generation || !dialog.open) return;
      state.naturalWidth = cropImage.naturalWidth;
      state.naturalHeight = cropImage.naturalHeight;
      if (!state.naturalWidth || !state.naturalHeight) {
        setDialogStatus(dialog.dataset.errorMessage, true);
        return;
      }
      state.isReady = true;
      requestAnimationFrame(() => {
        if (generation !== state.generation || !dialog.open) return;
        measureViewport();
        applyButton.disabled = !state.viewportWidth || !state.viewportHeight;
      });
    };
    cropImage.onerror = () => {
      if (generation !== state.generation || !dialog.open) return;
      applyButton.disabled = true;
      setDialogStatus(dialog.dataset.errorMessage, true);
    };

    dialog.showModal();
    cropImage.src = state.objectUrl;
  };

  let selectionSequence = 0;

  const isGifFile = async (file) => {
    if (file.type === "image/gif" || file.name.toLowerCase().endsWith(".gif")) return true;
    // Downloads can have a generic MIME type or an incorrect filename. Never
    // send an actual GIF through canvas, which would discard its animation.
    try {
      const header = new Uint8Array(await file.slice(0, 6).arrayBuffer());
      const signature = String.fromCharCode(...header);
      return signature === "GIF87a" || signature === "GIF89a";
    } catch (_) {
      return false;
    }
  };

  inputs.forEach((input) => {
    input.addEventListener("change", async () => {
      const sequence = ++selectionSequence;
      const [file] = input.files;
      if (!file) {
        return;
      }
      const isGif = await isGifFile(file);
      if (sequence !== selectionSequence || input.files[0] !== file) return;
      if (isGif) {
        const acceptsGif = input.accept.toLowerCase().includes("image/gif");
        const clearCheckbox = input.form?.querySelector(
          `input[type="checkbox"][name="${CSS.escape(input.name)}-clear"]`,
        );
        if (clearCheckbox) {
          clearCheckbox.checked = false;
        }
        if (acceptsGif) {
          showPickedImage(input, file);
        }
        setFieldStatus(
          input,
          acceptsGif
            ? dialog.dataset.gifReadyMessage
            : dialog.dataset.gifPremiumMessage,
          !acceptsGif,
        );
        return;
      }
      // Let the native file dialog finish its double-click/Enter interaction.
      requestAnimationFrame(() => {
        if (sequence === selectionSequence && input.files[0] === file) openCropper(input, file);
      });
    });
  });

  zoomInput.addEventListener("input", () => {
    if (!state.isReady) {
      return;
    }

    const oldScale = renderedScale();
    const focalX = (state.viewportWidth / 2 - state.offsetX) / oldScale;
    const focalY = (state.viewportHeight / 2 - state.offsetY) / oldScale;
    state.zoom = Number.parseFloat(zoomInput.value);
    const scale = renderedScale();
    state.offsetX = state.viewportWidth / 2 - focalX * scale;
    state.offsetY = state.viewportHeight / 2 - focalY * scale;
    clampOffsets();
    render();
  });

  viewport.addEventListener("pointerdown", (event) => {
    if (!state.isReady || event.button !== 0) {
      return;
    }

    state.pointerId = event.pointerId;
    state.pointerX = event.clientX;
    state.pointerY = event.clientY;
    viewport.setPointerCapture(event.pointerId);
    viewport.classList.add("profile-cropper__viewport--dragging");
  });

  viewport.addEventListener("pointermove", (event) => {
    if (state.pointerId !== event.pointerId) {
      return;
    }

    state.offsetX += event.clientX - state.pointerX;
    state.offsetY += event.clientY - state.pointerY;
    state.pointerX = event.clientX;
    state.pointerY = event.clientY;
    clampOffsets();
    render();
  });

  const endPointerDrag = (event) => {
    if (state.pointerId !== event.pointerId) {
      return;
    }
    state.pointerId = null;
    viewport.classList.remove("profile-cropper__viewport--dragging");
  };

  viewport.addEventListener("pointerup", endPointerDrag);
  viewport.addEventListener("pointercancel", endPointerDrag);

  viewport.addEventListener("keydown", (event) => {
    const directions = {
      ArrowLeft: "left",
      ArrowRight: "right",
      ArrowUp: "up",
      ArrowDown: "down",
    };
    const direction = directions[event.key];
    if (!direction) {
      return;
    }
    event.preventDefault();
    moveImage(direction, event.shiftKey ? 32 : 8);
  });

  moveButtons.forEach((button) => {
    button.addEventListener("click", () => moveImage(button.dataset.cropMove));
  });

  cancelButtons.forEach((button) => {
    button.addEventListener("click", closeDialog);
  });

  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    closeDialog();
  });

  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    if (!state.cropApplied && state.activeInput) {
      state.activeInput.value = "";
    }
    resetDialog();
  });

  // Only dismiss after a complete, deliberate backdrop click. A trailing click
  // from the native file picker must not clear the newly selected file.
  let backdropPointerDown = false;
  const isBackdrop = (event) => {
    if (event.target !== dialog) return false;
    const bounds = dialog.getBoundingClientRect();
    return event.clientX < bounds.left || event.clientX > bounds.right
      || event.clientY < bounds.top || event.clientY > bounds.bottom;
  };
  dialog.addEventListener("pointerdown", (event) => {
    backdropPointerDown = event.button === 0 && isBackdrop(event);
  });
  dialog.addEventListener("click", (event) => {
    const shouldClose = backdropPointerDown && event.detail === 1 && isBackdrop(event);
    backdropPointerDown = false;
    if (shouldClose) closeDialog();
  });
  dialog.addEventListener("close", () => {
    backdropPointerDown = false;
  });

  applyButton.addEventListener("click", () => {
    if (!state.isReady || !state.activeInput || state.exporting || applyButton.disabled) {
      return;
    }

    const input = state.activeInput;
    const generation = state.generation;
    const originalName = input.files[0]?.name || "profile-image";
    const outputWidth = Number.parseInt(input.dataset.cropWidth, 10);
    const outputHeight = Number.parseInt(input.dataset.cropHeight, 10);
    const scale = renderedScale();
    const sourceX = -state.offsetX / scale;
    const sourceY = -state.offsetY / scale;
    const sourceWidth = state.viewportWidth / scale;
    const sourceHeight = state.viewportHeight / scale;
    const canvas = document.createElement("canvas");
    canvas.width = outputWidth;
    canvas.height = outputHeight;
    const context = canvas.getContext("2d");

    if (!context || !window.DataTransfer) {
      setDialogStatus(dialog.dataset.errorMessage, true);
      return;
    }

    const exportFailed = () => {
      if (generation !== state.generation || !dialog.open) return;
      state.exporting = false;
      applyButton.disabled = false;
      setDialogStatus(dialog.dataset.errorMessage, true);
    };

    try {
      context.imageSmoothingEnabled = true;
      context.imageSmoothingQuality = "high";
      context.drawImage(
        cropImage,
        sourceX,
        sourceY,
        sourceWidth,
        sourceHeight,
        0,
        0,
        outputWidth,
        outputHeight,
      );

      applyButton.disabled = true;
      state.exporting = true;
      canvas.toBlob((blob) => {
        if (generation !== state.generation || input !== state.activeInput || !dialog.open) return;
        if (!blob) return exportFailed();

        try {
          const baseName = originalName.replace(/\.[^.]+$/, "");
          const extension = blob.type === "image/webp" ? "webp" : "png";
          const croppedFile = new File([blob], `${baseName}-cropped.${extension}`, {
            type: blob.type,
            lastModified: Date.now(),
          });
          const transfer = new DataTransfer();
          transfer.items.add(croppedFile);
          input.files = transfer.files;

          const clearCheckbox = input.form?.querySelector(
            `input[type="checkbox"][name="${CSS.escape(input.name)}-clear"]`,
          );
          if (clearCheckbox) {
            clearCheckbox.checked = false;
          }

          state.cropApplied = true;
          showPickedImage(input, croppedFile);
          setFieldStatus(input, dialog.dataset.readyMessage);
          dialog.close("applied");
        } catch (_) {
          exportFailed();
        }
      }, "image/webp", 0.9);
    } catch (_) {
      exportFailed();
    }
  });

  if ("ResizeObserver" in window) {
    const resizeObserver = new ResizeObserver(() => {
      if (dialog.open && state.isReady) {
        measureViewport({ preserveCenter: true });
      }
    });
    resizeObserver.observe(viewport);
  } else {
    window.addEventListener("resize", () => {
      if (dialog.open && state.isReady) {
        measureViewport({ preserveCenter: true });
      }
    });
  }
})();
