(function () {
  const roots = document.querySelectorAll("[data-image-uploader]");

  const fileSignature = function (file) {
    return [file.name, file.size, file.lastModified].join(":");
  };

  const isAllowedImage = function (file) {
    if (["image/jpeg", "image/png", "image/webp", "image/gif"].includes(file.type)) {
      return true;
    }
    return /\.(jpe?g|png|webp|gif)$/i.test(file.name) && !file.type;
  };

  roots.forEach(function (root) {
    const input = root.querySelector(".post-image-picker__input");
    const dropzone = root.querySelector("[data-image-dropzone]");
    const list = root.querySelector("[data-image-list]");
    const orderInput = root.querySelector("[data-image-order]");
    const status = root.querySelector("[data-image-status]");
    const inlineRoot = root.closest('[data-inline-assets]')?.closest('[data-post-composer]');
    const isInline = () => inlineRoot?.dataset.ready === "true";
    const body = inlineRoot?.querySelector('.post-composer__textarea');
    const keysInput = input?.form?.querySelector('[name="image_upload_keys"]');
    let lastCount = null;

    const imageStatus = function (message) {
      status.textContent = message;
      if (isInline()) root.dispatchEvent(new CustomEvent('composer:image-status', { bubbles: true, detail: { message } }));
    };
    const maxCount = Number(root.dataset.maxCount);
    const maxBytes = Number(root.dataset.maxBytes);
    const totalBytes = Number(root.dataset.totalBytes);
    const newFiles = new Map();
    let nextKey = 1;
    let dragDepth = 0;

    if (!input || !dropzone || !list || !orderInput || !status) {
      return;
    }

    root.dataset.enhanced = "true";

    const activeItems = function () {
      return Array.from(list.querySelectorAll("[data-image-item]")).filter(function (item) {
        if (isInline()) {
          const url = item.dataset.newKey ? 'upload:' + item.dataset.newKey : item.dataset.imageUrl;
          return body.value.includes(`](${url})`);
        }
        const checkbox = item.querySelector('input[name="remove_image_ids"]');
        return !checkbox || !checkbox.checked;
      });
    };

    const newItems = function () {
      return activeItems().filter(function (item) {
        return Boolean(item.dataset.newKey);
      });
    };

    const syncInputFiles = function () {
      if (typeof DataTransfer === "undefined") {
        return;
      }
      const transfer = new DataTransfer();
      newItems().forEach(function (item) {
        const entry = newFiles.get(item.dataset.newKey);
        if (entry) {
          transfer.items.add(entry.file);
        }
      });
      input.files = transfer.files;
    };

    const updateControls = function () {
      const items = activeItems();
      list.querySelectorAll("[data-image-item]").forEach(function (item) {
        const earlier = item.querySelector('[data-image-move="earlier"]');
        const later = item.querySelector('[data-image-move="later"]');
        const index = items.indexOf(item);
        if (earlier) {
          earlier.hidden = false;
          earlier.disabled = index <= 0;
        }
        if (later) {
          later.hidden = false;
          later.disabled = index < 0 || index === items.length - 1;
        }
        const remove = item.querySelector("[data-image-remove]");
        if (remove) {
          remove.hidden = false;
        }
      });
    };

    const updateState = function (announce) {
      const items = activeItems();
      orderInput.value = items
        .map(function (item) {
          return item.dataset.existingId ? `existing:${item.dataset.existingId}` : "new";
        })
        .join(",");
      syncInputFiles();
      if (keysInput) keysInput.value = newItems().map(item => item.dataset.newKey).join(',');
      updateControls();
      list.hidden = list.children.length === 0;
      if (announce || (isInline() && lastCount !== null && lastCount !== items.length)) {
        imageStatus(items.length === 1
          ? root.dataset.addedOne
          : root.dataset.addedMany.replace("{count}", items.length));
      }
      lastCount = items.length;
    };

    const createButton = function (label, attribute, value) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = attribute === "data-image-remove" ? "button button--danger" : "button button--ghost";
      button.textContent = label;
      button.setAttribute(attribute, value || "");
      return button;
    };

    const createNewPreview = function (file) {
      const key = `new-${nextKey}`;
      nextKey += 1;
      const objectUrl = URL.createObjectURL(file);
      newFiles.set(key, { file: file, objectUrl: objectUrl });

      const item = document.createElement("li");
      item.className = "post-image-preview";
      item.dataset.imageItem = "";
      item.dataset.newKey = key;

      const image = document.createElement("img");
      image.src = objectUrl;
      image.alt = "";
      image.decoding = "async";
      item.appendChild(image);

      const details = document.createElement("div");
      details.className = "post-image-preview__details";
      const name = document.createElement("strong");
      name.textContent = `${file.name} · ${(file.size / (1024 * 1024)).toLocaleString(undefined, { maximumFractionDigits: 1 })} MB`;
      const label = document.createElement("label");
      const altId = `new-image-alt-${key}`;
      label.htmlFor = altId;
      label.textContent = root.dataset.altLabel;
      const altInput = document.createElement("input");
      altInput.id = altId;
      altInput.name = "image_alt_texts";
      altInput.type = "text";
      altInput.maxLength = 300;
      altInput.placeholder = root.dataset.altLabel;
      const help = document.createElement("small");
      help.textContent = root.dataset.altHelp;
      details.append(name, label, altInput, help);
      item.appendChild(details);

      const actions = document.createElement("div");
      actions.className = "post-image-preview__actions";
      actions.append(
        createButton(root.dataset.moveEarlier, "data-image-move", "earlier"),
        createButton(root.dataset.moveLater, "data-image-move", "later"),
        createButton(root.dataset.remove, "data-image-remove")
      );
      item.appendChild(actions);
      list.appendChild(item);
      return { key, url: objectUrl };
    };

    const addFiles = function (files) {
      const currentSignatures = new Set(
        (isInline() ? newItems().map(item => newFiles.get(item.dataset.newKey)) : Array.from(newFiles.values())).map(function (entry) {
          return fileSignature(entry.file);
        })
      );
      const candidates = Array.from(files).filter(function (file) {
        return !currentSignatures.has(fileSignature(file));
      });
      const availableSlots = Math.max(maxCount - activeItems().length, 0);

      if (candidates.length > availableSlots) {
        imageStatus(root.dataset.tooMany);
        syncInputFiles();
        return;
      }
      const invalidType = candidates.find(function (file) {
        return !isAllowedImage(file);
      });
      if (invalidType) {
        imageStatus(`${invalidType.name}: ${root.dataset.wrongType}`);
        syncInputFiles();
        return;
      }
      const oversized = candidates.find(function (file) {
        return file.size > maxBytes;
      });
      if (oversized) {
        imageStatus(`${oversized.name}: ${root.dataset.tooLarge}`);
        syncInputFiles();
        return;
      }
      const currentTotal = (isInline() ? newItems().map(item => newFiles.get(item.dataset.newKey)) : Array.from(newFiles.values())).reduce(function (sum, entry) {
        return sum + entry.file.size;
      }, 0);
      const candidateTotal = candidates.reduce(function (sum, file) {
        return sum + file.size;
      }, 0);
      if (currentTotal + candidateTotal > totalBytes) {
        imageStatus(root.dataset.totalTooLarge);
        syncInputFiles();
        return;
      }

      const added = candidates.map(createNewPreview);
      if (isInline() && added.length) {
        const event = new CustomEvent('composer:images-added', { bubbles: true, cancelable: true, detail: { items: added } });
        root.dispatchEvent(event);
        if (event.defaultPrevented) {
          added.forEach(item => {
            URL.revokeObjectURL(newFiles.get(item.key).objectUrl);
            newFiles.delete(item.key);
            Array.from(list.querySelectorAll('[data-new-key]')).find(element => element.dataset.newKey === item.key)?.remove();
          });
          updateState(false);
          return;
        }
      }
      updateState(true);
    };

    const moveItem = function (item, direction) {
      const items = activeItems();
      const index = items.indexOf(item);
      const target = direction === "earlier" ? items[index - 1] : items[index + 1];
      if (!target) {
        return;
      }
      if (direction === "earlier") {
        list.insertBefore(item, target);
      } else {
        list.insertBefore(target, item);
      }
      updateState(false);
      item.querySelector(`[data-image-move="${direction}"]`).focus();
    };

    list.addEventListener("click", function (event) {
      const moveButton = event.target.closest("[data-image-move]");
      const removeButton = event.target.closest("[data-image-remove]");
      const item = event.target.closest("[data-image-item]");
      if (!item) {
        return;
      }

      if (moveButton) {
        moveItem(item, moveButton.dataset.imageMove);
        return;
      }
      if (!removeButton) {
        return;
      }

      if (item.dataset.newKey) {
        const entry = newFiles.get(item.dataset.newKey);
        if (entry) {
          URL.revokeObjectURL(entry.objectUrl);
          newFiles.delete(item.dataset.newKey);
        }
        item.remove();
      } else {
        const checkbox = item.querySelector('input[name="remove_image_ids"]');
        checkbox.checked = !checkbox.checked;
        item.classList.toggle("post-image-preview--removed", checkbox.checked);
        removeButton.textContent = checkbox.checked ? root.dataset.restore : root.dataset.remove;
      }
      updateState(true);
    });

    input.addEventListener("change", function () {
      addFiles(input.files);
    });
    if (inlineRoot) {
      body.addEventListener('input', () => updateState(false));
      root.addEventListener('composer:add-files', event => addFiles(event.detail.files));
    }

    ["dragenter", "dragover"].forEach(function (eventName) {
      dropzone.addEventListener(eventName, function (event) {
        event.preventDefault();
        if (eventName === "dragenter") {
          dragDepth += 1;
        }
        dropzone.classList.add("post-image-picker__dropzone--active");
      });
    });

    dropzone.addEventListener("dragleave", function () {
      dragDepth = Math.max(dragDepth - 1, 0);
      if (!dragDepth) {
        dropzone.classList.remove("post-image-picker__dropzone--active");
      }
    });

    dropzone.addEventListener("drop", function (event) {
      event.preventDefault();
      dragDepth = 0;
      dropzone.classList.remove("post-image-picker__dropzone--active");
      if (event.dataTransfer && event.dataTransfer.files.length) {
        addFiles(event.dataTransfer.files);
      }
    });

    window.addEventListener("beforeunload", function () {
      newFiles.forEach(function (entry) {
        URL.revokeObjectURL(entry.objectUrl);
      });
    });

    updateState(false);
  });
})();
