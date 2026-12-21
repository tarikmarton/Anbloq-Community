((root, factory) => {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.AnbloqEditorMedia = api;
})(globalThis, () => {
  "use strict";
  const emoteId = "(?:[a-fA-F0-9]{24}|[0-9A-HJKMNP-TV-Z]{26})";
  const emotePath = new RegExp(`^/emote/${emoteId}/[1-4]x(?:_static)?\\.(?:webp|avif|png|gif)$`);
  const emoteRenditions = ["2x.webp", "1x.webp", "2x.avif", "1x.avif", "2x.png", "1x.png"];
  const gifHosts = new Set(["media.giphy.com", "i.giphy.com", ...[0, 1, 2, 3, 4].map(i => `media${i}.giphy.com`)]);

  function mediaKind(value) {
    if (typeof value !== "string" || value.length > 2048 || /[\s\x00-\x1f\x7f\\()]/.test(value)) return null;
    try {
      const url = new URL(value);
      if (url.protocol !== "https:" || url.username || url.password || url.hash || !value.startsWith(`https://${url.hostname}/`)) return null;
      const path = value.slice(`https://${url.hostname}`.length).split("?", 1)[0];
      if (url.hostname === "cdn.7tv.app" && emotePath.test(path)) return "emote";
      if (gifHosts.has(url.hostname) && /^\/(?:media\/)?[A-Za-z0-9_./=-]+\.(?:gif|webp)$/.test(path) && !path.includes("..")) return "gif";
    } catch (_) { /* Unsupported URLs remain plain text. */ }
    return null;
  }

  function insertion(value, start, end, item) {
    if (mediaKind(item.url) !== item.kind) return null;
    const name = String(item.name || (item.kind === "gif" ? "GIF" : "7TV")).replace(/[\[\]\r\n]/g, " ").slice(0, 120);
    const markup = `![${name}](${item.url})`;
    const text = item.kind === "gif" ? `\n\n${markup}\n\n` : `${markup} `;
    return { value: value.slice(0, start) + text + value.slice(end), start: start + text.length, end: start + text.length };
  }

  function emoteItem(name, urls) {
    const assets = urls.filter(url => mediaKind(url) === "emote");
    for (const rendition of emoteRenditions) {
      const url = assets.find(url => url.endsWith(`/${rendition}`));
      if (url) return { kind: "emote", url, preview: url, name: String(name || "7TV").slice(0, 120) };
    }
    return null;
  }

  function emotesFromSet(data) {
    return (Array.isArray(data.emotes) ? data.emotes : []).flatMap(entry => {
      const emote = entry.data || entry;
      const host = emote.host;
      if (!host || !Array.isArray(host.files) || typeof host.url !== "string") return [];
      const base = host.url.startsWith("//") ? `https:${host.url}` : host.url;
      const item = emoteItem(entry.name || emote.name, host.files.map(file => `${base}/${file.name}`));
      return item ? [item] : [];
    });
  }

  function gifsFromResponse(data) {
    return (Array.isArray(data.data) ? data.data : []).flatMap(gif => {
      const images = gif.images || {};
      const full = images.downsized_medium || images.original;
      const thumb = images.fixed_width_small || images.fixed_width || full;
      const url = full && full.url;
      const preview = thumb && (thumb.webp || thumb.url);
      if (mediaKind(url) !== "gif" || mediaKind(preview) !== "gif") return [];
      return [{ kind: "gif", url, preview, name: String(gif.title || "GIF").slice(0, 120) }];
    });
  }

  async function fetchJson(url, options = {}) {
    const response = await fetch(url, { cache: "no-store", credentials: "omit", referrerPolicy: "no-referrer", ...options });
    if (!response.ok) throw new Error("media");
    return response.json();
  }

  async function searchEmotes(query, page, perPage, signal) {
    const data = await fetchJson("https://7tv.io/v4/gql", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query: `query SearchEmotes($query: String!, $page: Int!, $perPage: Int!) {
          emotes {
            search(query: $query, page: $page, perPage: $perPage,
                   sort: {sortBy: TOP_ALL_TIME, order: DESCENDING}, filters: {nsfw: false}) {
              pageCount
              items { defaultName images { url } }
            }
          }
        }`,
        variables: { query, page, perPage },
      }),
      signal,
    });
    const result = data?.data?.emotes?.search;
    if (data?.errors?.length || !Array.isArray(result?.items)) throw new Error("7TV emote search");
    const items = result.items.flatMap(entry => {
      if (!Array.isArray(entry?.images)) return [];
      const item = emoteItem(entry.defaultName, entry.images.map(image => image.url));
      return item ? [item] : [];
    });
    return { items, hasMore: page < result.pageCount };
  }

  function init(root, editor) {
    const panel = root.querySelector("[data-editor-media-panel]");
    if (!panel) return null;
    const textarea = root.querySelector("textarea");
    const search = panel.querySelector("[data-media-search]");
    const results = panel.querySelector("[data-media-results]");
    const status = panel.querySelector("[data-media-status]");
    const more = panel.querySelector("[data-media-more]");
    const direct = panel.querySelector("[data-media-direct]");
    const urlInput = panel.querySelector("[data-media-url]");
    const providers = Array.from(panel.querySelectorAll("[data-media-provider]"));
    const launchers = Array.from(root.querySelectorAll('[data-editor-action="gif"], [data-editor-action="emote"]'));
    let provider = "gif";
    let selection = null;
    let configPromise = null;
    let emoteCache = null;
    let controller = null;
    let sequence = 0;
    let timer = null;
    let offset = 0;
    let currentQuery = "";
    const pageSize = 24;

    function config() {
      if (!configPromise) {
        const configController = new AbortController();
        const timeout = setTimeout(() => configController.abort(), 12000);
        configPromise = fetchJson(root.dataset.mediaConfigUrl, { credentials: "same-origin", signal: configController.signal })
          .catch(error => { configPromise = null; throw error; }).finally(() => clearTimeout(timeout));
      }
      return configPromise;
    }

    function close(focus = false) {
      ++sequence;
      clearTimeout(timer);
      if (controller) controller.abort();
      controller = null;
      panel.hidden = true;
      search.disabled = true;
      urlInput.disabled = true;
      urlInput.setCustomValidity("");
      launchers.forEach(button => button.setAttribute("aria-expanded", "false"));
      if (focus && selection) editor.restore(selection);
      selection = null;
    }

    function insert(item) {
      if (!selection || textarea.value !== selection.value) { close(); return; }
      const selected = selection;
      close();
      const inserted = editor.insertMedia ? editor.insertMedia(selected, item)
        : editor.apply(insertion(selected.value, selected.start, selected.end, item));
      if (inserted) editor.announce(panel.dataset.inserted);
    }

    function render(items, append) {
      if (!append) results.replaceChildren();
      const fragment = document.createDocumentFragment();
      items.forEach(item => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "post-media-picker__item";
        button.title = item.name;
        button.setAttribute("aria-label", item.name);
        const image = document.createElement("img");
        image.src = item.preview;
        image.alt = "";
        image.loading = "lazy";
        image.decoding = "async";
        image.referrerPolicy = "no-referrer";
        button.append(image);
        if (provider === "emote") {
          const label = document.createElement("span");
          label.textContent = item.name;
          button.append(label);
        }
        button.addEventListener("click", () => insert(item));
        fragment.append(button);
      });
      results.append(fragment);
      results.classList.toggle("post-media-picker__results--emotes", provider === "emote");
      status.textContent = results.childElementCount ? panel.dataset.results.replace("{count}", new Intl.NumberFormat(document.documentElement.lang).format(results.childElementCount)) : panel.dataset.empty;
    }

    async function load(append = false) {
      clearTimeout(timer);
      const request = ++sequence;
      if (controller) controller.abort();
      controller = new AbortController();
      const signal = controller.signal;
      const timeout = setTimeout(() => controller && request === sequence && controller.abort(), 15000);
      if (!append) { offset = 0; currentQuery = search.value.trim(); results.replaceChildren(); }
      more.hidden = true;
      status.textContent = panel.dataset.loading;
      results.setAttribute("aria-busy", "true");
      try {
        if (provider === "emote" && currentQuery) {
          const page = offset / pageSize + 1;
          const { items, hasMore } = await searchEmotes(currentQuery, page, pageSize, signal);
          if (request !== sequence || panel.hidden) return;
          render(items, append);
          offset += pageSize;
          more.hidden = !hasMore;
          return;
        }

        const settings = await config();
        if (request !== sequence || panel.hidden) return;
        if (provider === "gif") {
          if (!settings.giphy_key) { status.textContent = panel.dataset.gifUnavailable; return; }
          const url = new URL(`https://api.giphy.com/v1/gifs/${currentQuery ? "search" : "trending"}`);
          url.search = new URLSearchParams({ api_key: settings.giphy_key, limit: pageSize, offset, rating: "pg-13", lang: (document.documentElement.lang || "en").split("-")[0] });
          if (currentQuery) url.searchParams.set("q", currentQuery);
          const data = await fetchJson(url.href, { signal });
          if (request !== sequence || panel.hidden) return;
          render(gifsFromResponse(data), append);
          const pagination = data.pagination || {};
          offset = Number(pagination.offset || 0) + Number(pagination.count || 0);
          more.hidden = !pagination.count || offset >= Number(pagination.total_count || 0) || offset > (currentQuery ? 4999 : 499);
        } else {
          if (!emoteCache) {
            const set = /^(?:global|[a-fA-F0-9]{24}|[0-9A-HJKMNP-TV-Z]{26})$/.test(settings.emote_set) ? settings.emote_set : "global";
            const data = await fetchJson(`https://7tv.io/v3/emote-sets/${set}`, { signal });
            if (request !== sequence || panel.hidden) return;
            emoteCache = emotesFromSet(data);
          }
          render(emoteCache.slice(offset, offset + pageSize), append);
          offset += pageSize;
          more.hidden = offset >= emoteCache.length;
        }
      } catch (_) {
        if (request === sequence && !panel.hidden) {
          status.textContent = panel.dataset.error;
          if (append) more.hidden = false;
        }
      } finally {
        clearTimeout(timeout);
        if (request === sequence) results.removeAttribute("aria-busy");
      }
    }

    function setProvider(next) {
      provider = next;
      search.value = "";
      search.placeholder = provider === "gif" ? panel.dataset.searchGifs : panel.dataset.searchEmotes;
      search.setAttribute("aria-label", search.placeholder);
      urlInput.value = "";
      urlInput.setCustomValidity("");
      urlInput.disabled = provider !== "gif";
      direct.hidden = provider !== "gif";
      providers.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.mediaProvider === provider)));
      launchers.forEach(button => button.setAttribute("aria-expanded", String(button.dataset.editorAction === provider)));
      panel.querySelector("[data-media-credit-gif]").hidden = provider !== "gif";
      panel.querySelector("[data-media-credit-emote]").hidden = provider !== "emote";
      load();
    }

    function open(next) {
      selection = editor.snapshot();
      panel.hidden = false;
      search.disabled = false;
      setProvider(next);
      search.focus();
    }

    providers.forEach(button => button.addEventListener("click", () => setProvider(button.dataset.mediaProvider)));
    panel.querySelector("[data-media-close]").addEventListener("click", () => close(true));
    panel.querySelector("[data-media-search-button]").addEventListener("click", () => load());
    search.addEventListener("input", () => {
      clearTimeout(timer);
      ++sequence;
      if (controller) controller.abort();
      more.hidden = true;
      timer = setTimeout(() => load(), 500);
    });
    search.addEventListener("keydown", event => { if (event.key === "Enter") { event.preventDefault(); load(); } });
    more.addEventListener("click", () => load(true));
    function insertUrl() {
      const url = urlInput.value.trim();
      urlInput.setCustomValidity(mediaKind(url) === "gif" ? "" : panel.dataset.invalidUrl);
      if (!urlInput.checkValidity()) { urlInput.reportValidity(); return; }
      insert({ kind: "gif", url, name: "GIF" });
    }
    panel.querySelector("[data-media-insert-url]").addEventListener("click", insertUrl);
    urlInput.addEventListener("input", () => urlInput.setCustomValidity(""));
    urlInput.addEventListener("keydown", event => { if (event.key === "Enter") { event.preventDefault(); insertUrl(); } });
    panel.addEventListener("keydown", event => { if (event.key === "Escape") { event.preventDefault(); close(true); } });
    textarea.addEventListener("input", () => close());
    return { open, close };
  }

  return { mediaKind, insertion, emotesFromSet, searchEmotes, gifsFromResponse, init };
});
