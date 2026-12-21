(() => {
  "use strict";

  const root = document.querySelector("[data-knowledge-article]");
  if (!root) return;

  const supportedLanguages = new Set((root.dataset.supportedLanguages || "en").split(","));
  const requestedLanguage = root.dataset.language;
  const language = supportedLanguages.has(requestedLanguage) ? requestedLanguage : "en";
  const titleNode = document.querySelector("#knowledge-article-title");
  const articleTitle = titleNode ? JSON.parse(titleNode.textContent) : "";
  const content = root.querySelector("[data-article-content]");
  const status = root.querySelector("[data-article-status]");
  const image = root.querySelector("[data-article-image]");
  const title = root.querySelector("[data-article-title]");
  const description = root.querySelector("[data-article-description]");
  const summarySection = root.querySelector("[data-article-summary-section]");
  const extract = root.querySelector("[data-article-extract]");
  const controller = new AbortController();

  const safeThumbnailUrl = (candidate) => {
    try {
      const url = new URL(candidate);
      if (url.protocol === "https:" && url.hostname.endsWith(".wikimedia.org")) return url.href;
    } catch {
      // Invalid or non-Wikimedia image URLs are omitted.
    }
    return "";
  };

  const loadArticle = async () => {
    if (!articleTitle) {
      status.textContent = root.dataset.errorText;
      content.setAttribute("aria-busy", "false");
      return;
    }

    const endpoint = `https://${language}.wikipedia.org/api/rest_v1/page/summary/${encodeURIComponent(articleTitle.replaceAll(" ", "_"))}?redirect=true`;

    try {
      const response = await fetch(endpoint, {
        headers: { Accept: "application/json" },
        signal: controller.signal,
      });
      if (!response.ok) throw new Error(`Knowledge request failed with status ${response.status}`);
      const summary = await response.json();
      const resolvedTitle = summary.title || articleTitle;
      const thumbnail = safeThumbnailUrl(summary.thumbnail?.source);

      title.textContent = resolvedTitle;
      description.textContent = summary.description || root.dataset.descriptionFallback;
      extract.textContent = summary.extract || root.dataset.errorText;
      document.title = `${resolvedTitle} · Anbloq`;

      if (thumbnail) {
        image.src = thumbnail;
        image.alt = `${root.dataset.thumbnailAltText} ${resolvedTitle}`;
        image.hidden = false;
      }

      status.textContent = "";
      summarySection.hidden = false;
    } catch (error) {
      if (error.name === "AbortError") return;
      status.textContent = root.dataset.errorText;
    } finally {
      content.setAttribute("aria-busy", "false");
    }
  };

  window.addEventListener("pagehide", () => controller.abort(), { once: true });
  loadArticle();
})();
