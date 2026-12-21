(() => {
  "use strict";

  const root = document.querySelector("[data-knowledge-search]");
  const query = root?.querySelector("[data-knowledge-input]").defaultValue.trim();
  if (!query) return;

  const status = root.querySelector("[data-search-status]");
  const list = root.querySelector("[data-results-list]");
  const supportedLanguages = new Set(root.dataset.supportedLanguages.split(","));
  const language = supportedLanguages.has(root.dataset.language) ? root.dataset.language : "en";
  const wikipedia = "https://" + language + ".wikipedia.org";
  const canImport = root.dataset.authenticated === "true";
  const imageHosts = new Set(["upload.wikimedia.org", "thumb.wikimedia.org"]);

  const safeThumbnail = (candidate) => {
    try {
      const url = new URL(candidate);
      if (url.protocol === "https:" && imageHosts.has(url.hostname)) return url.href;
    } catch {
      // Articles may lack a thumbnail.
    }
    return "";
  };

  const createResult = (page) => {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.className = "knowledge-result";
    link.href = wikipedia + "/?curid=" + page.pageid;
    link.lang = language;

    const thumbnail = safeThumbnail(page.thumbnail?.source);
    if (thumbnail) {
      const image = document.createElement("img");
      image.className = "knowledge-result__image";
      image.src = thumbnail;
      image.alt = "";
      image.loading = "lazy";
      image.decoding = "async";
      link.classList.add("knowledge-result--with-image");
      link.append(image);
    }

    const content = document.createElement("div");
    content.className = "knowledge-result__content";
    const title = document.createElement("h3");
    title.textContent = page.title;
    content.append(title);
    const description = page.terms?.description?.[0];
    if (description) {
      const summary = document.createElement("p");
      summary.textContent = description;
      content.append(summary);
    }
    link.append(content);
    item.append(link);

    if (canImport) {
      const importUrl = new URL(root.dataset.detailUrl, window.location.origin);
      importUrl.searchParams.set("title", page.title);
      const importLink = document.createElement("a");
      importLink.className = "knowledge-wikipedia-import";
      importLink.href = importUrl.href;
      importLink.textContent = root.dataset.importText;
      importLink.setAttribute("aria-label", root.dataset.importText + " — " + page.title);
      item.append(importLink);
    }
    return item;
  };

  const params = new URLSearchParams({
    action: "query",
    generator: "search",
    gsrsearch: query,
    gsrnamespace: "0",
    gsrlimit: "8",
    prop: "pageimages|pageterms",
    piprop: "thumbnail",
    pithumbsize: "128",
    wbptterms: "description",
    format: "json",
    formatversion: "2",
    origin: "*",
  });

  status.textContent = root.dataset.loadingText;
  fetch(wikipedia + "/w/api.php?" + params, {
    headers: { Accept: "application/json" },
    referrerPolicy: "no-referrer",
  }).then((response) => {
    if (!response.ok) throw new Error("Wikipedia search failed");
    return response.json();
  }).then((data) => {
    if (data.error) throw new Error("Wikipedia search failed");
    const pages = (data.query?.pages || []).filter((page) => Number.isInteger(page.pageid))
      .sort((left, right) => left.index - right.index);
    list.replaceChildren(...pages.map(createResult));
    list.hidden = pages.length === 0;
    status.textContent = pages.length ? "" : root.dataset.noResultsText;
  }).catch(() => {
    status.textContent = root.dataset.searchErrorText;
  });
})();
