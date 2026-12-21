const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");

// Exercise event order and async image/export races without a native file picker.
function fixture() {
  class Element {
    constructor() {
      this.listeners = {};
      this.dataset = {};
      this.style = { setProperty() {} };
      this.classList = { add() {}, remove() {}, toggle() {} };
      this.src = "";
    }
    addEventListener(type, listener) { (this.listeners[type] ||= []).push(listener); }
    emit(type, values = {}) {
      return Promise.all((this.listeners[type] || []).map(listener => listener({ target: this, preventDefault() {}, ...values })));
    }
    setAttribute() {}
    removeAttribute() {}
    getBoundingClientRect() { return { width: 300, height: 300, top: 20, left: 20, right: 320, bottom: 320 }; }
    closest() { return null; }
  }
  const dialog = new Element();
  const image = new Element();
  image.naturalWidth = 600;
  image.naturalHeight = 400;
  const apply = new Element();
  const status = new Element();
  const cancel = new Element();
  const elements = {
    "[data-crop-viewport]": new Element(), "[data-crop-image]": image,
    "[data-crop-title]": new Element(), "[data-crop-zoom]": new Element(),
    "[data-crop-apply]": apply, "[data-crop-status]": status,
  };
  dialog.querySelector = selector => elements[selector];
  dialog.querySelectorAll = selector => selector === "[data-crop-cancel]" ? [cancel] : [];
  dialog.dataset.errorMessage = "Image error";
  dialog.dataset.readyMessage = "Crop ready";
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; dialog.emit("close"); };
  const inputs = [new Element(), new Element()];
  for (const input of inputs) {
    input.accept = 'image/jpeg,image/png,image/gif,.gif';
    input.dataset = { profileCrop: "avatar", cropWidth: "960", cropHeight: "960" };
    input.files = [];
    Object.defineProperty(input, "value", { set(value) { if (value === "") this.files = []; } });
  }
  const frames = [];
  const exports = [];
  const context = { drawImage() {} };
  const canvas = { getContext: () => context, toBlob: callback => exports.push(callback) };
  class Transfer {
    constructor() { this.files = []; this.items = { add: file => this.files.push(file) }; }
  }
  const sandbox = {
    document: {
      querySelector: () => dialog, querySelectorAll: () => inputs,
      createElement: () => canvas,
    },
    window: { DataTransfer: Transfer, addEventListener() {} },
    DataTransfer: Transfer, File, CSS: { escape: value => value },
    URL: { createObjectURL: () => "blob:picture", revokeObjectURL() {} },
    requestAnimationFrame: callback => frames.push(callback),
  };
  vm.runInNewContext(readFileSync(join(__dirname, "../../discussions/static/discussions/js/profile-image-cropper.js"), "utf8"), sandbox);
  const flush = () => { while (frames.length) frames.shift()(); };
  const select = async (input = inputs[0], file = new File(["picture"], "photo.jfif", { type: "image/jpeg" })) => {
    input.files = [file];
    await input.emit("change");
    flush();
  };
  const load = () => { image.onload(); flush(); };
  return { dialog, image, apply, status, cancel, inputs, exports, context, flush, select, load };
}

test("a trailing double-click cannot discard the selected picture", async () => {
  const f = fixture();
  await f.select();
  f.dialog.emit("click", { clientX: 500, clientY: 500, detail: 2 });
  assert.equal(f.dialog.open, true);
  assert.equal(f.inputs[0].files.length, 1);
  f.dialog.emit("pointerdown", { clientX: 500, clientY: 500, button: 0 });
  f.dialog.emit("click", { clientX: 500, clientY: 500, detail: 1 });
  assert.equal(f.dialog.open, false);
  assert.equal(f.inputs[0].files.length, 0);
});

test("apply waits for the displayed image to load and the viewport to be measured", async () => {
  const f = fixture();
  await f.select();
  f.apply.emit("click");
  assert.equal(f.exports.length, 0);
  assert.equal(f.apply.disabled, true);
  f.load();
  assert.equal(f.apply.disabled, false);
  f.apply.emit("click");
  assert.equal(f.exports.length, 1);
});

test("an old image load cannot reactivate a cancelled crop", async () => {
  const f = fixture();
  await f.select();
  const oldLoad = f.image.onload;
  f.cancel.emit("click");
  oldLoad();
  f.flush();
  assert.equal(f.dialog.open, false);
  assert.equal(f.apply.disabled, true);
  await f.select();
  f.load();
  assert.equal(f.apply.disabled, false);
});

test("a cancelled async export cannot replace a later avatar or banner selection", async () => {
  const f = fixture();
  await f.select();
  f.load();
  f.apply.emit("click");
  const oldExport = f.exports[0];
  f.cancel.emit("click");
  await f.select(f.inputs[1]);
  oldExport(new Blob(["old crop"], { type: "image/webp" }));
  assert.equal(f.dialog.open, true);
  assert.equal(f.inputs[1].files[0].name, "photo.jfif");
});

test("a browser PNG canvas fallback has the correct file extension and MIME type", async () => {
  const f = fixture();
  await f.select();
  f.load();
  f.apply.emit("click");
  f.exports[0](new Blob(["crop"], { type: "image/png" }));
  assert.equal(f.inputs[0].files[0].name, "photo-cropped.png");
  assert.equal(f.inputs[0].files[0].type, "image/png");
  assert.equal(f.dialog.open, false);
});

test("failed image loads and canvas exports keep a recoverable error", async () => {
  const f = fixture();
  await f.select();
  f.image.onerror();
  assert.equal(f.status.textContent, "Image error");
  assert.equal(f.apply.disabled, true);
  f.load();
  f.context.drawImage = () => { throw new Error("decode failed"); };
  f.apply.emit("click");
  assert.equal(f.status.textContent, "Image error");
  assert.equal(f.apply.disabled, false);
  assert.equal(f.dialog.open, true);
});

test("Premium avatar and banner GIFs bypass the still-image cropper even with incorrect file metadata", async () => {
  for (const [name, type] of [['animation.gif', 'image/gif'], ['download.jpg', 'image/jpeg'], ['download', 'application/octet-stream']]) {
    const f = fixture();
    for (const input of f.inputs) {
      const file = new File(['GIF89a', 'animation'], name, { type });
      await f.select(input, file);
      assert.notEqual(f.dialog.open, true, name);
      assert.equal(input.files[0], file);
      assert.equal(f.exports.length, 0);
    }
  }
});

test("a slow file-type check cannot reopen the cropper after a later banner GIF selection", async () => {
  const f = fixture();
  let finishHeader;
  const oldFile = new File(['picture'], 'old.jpg', { type: 'image/jpeg' });
  oldFile.slice = () => ({ arrayBuffer: () => new Promise(resolve => { finishHeader = resolve; }) });
  const pending = f.select(f.inputs[0], oldFile);
  const banner = new File(['GIF89a', 'animation'], 'banner.gif', { type: 'image/gif' });
  await f.select(f.inputs[1], banner);
  finishHeader(new Uint8Array([0, 1, 2, 3, 4, 5]).buffer);
  await pending;
  assert.notEqual(f.dialog.open, true);
  assert.equal(f.inputs[1].files[0], banner);
});
