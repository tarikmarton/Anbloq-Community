(() => {
  const feed = document.querySelector("[data-feed-list]");
  const pagination = document.querySelector("[data-feed-pagination]");

  if (!feed || !pagination) {
    return;
  }

  let loading = false;
  let observer;

  const nextLink = () => pagination.querySelector("[data-feed-next]");
  const status = () => pagination.querySelector("[data-feed-status]");

  const observeNextPage = () => {
    observer?.disconnect();

    const link = nextLink();
    if (!link || !("IntersectionObserver" in window)) {
      return;
    }

    observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          loadNextPage(false);
        }
      },
      { rootMargin: "600px 0px" },
    );
    observer.observe(link);
  };

  const loadNextPage = async (manual) => {
    const link = nextLink();
    if (!link || loading) {
      return;
    }

    loading = true;
    observer?.unobserve(link);
    feed.setAttribute("aria-busy", "true");

    const originalLabel = link.textContent.trim();
    link.setAttribute("aria-disabled", "true");
    link.textContent = pagination.dataset.loadingText;
    status().textContent = "";
    let pageLoaded = false;

    try {
      const url = new URL(link.href);
      url.searchParams.set("feed_fragment", "1");
      const response = await fetch(url, {
        credentials: "same-origin",
        headers: { Accept: "text/html" },
      });
      if (!response.ok) {
        throw new Error(`Feed request failed with ${response.status}`);
      }

      const documentFragment = new DOMParser().parseFromString(
        await response.text(),
        "text/html",
      );
      const fragment = documentFragment.querySelector("[data-feed-fragment]");
      const incomingItems = fragment?.querySelector("[data-feed-items]");
      const incomingPagination = fragment?.querySelector("[data-feed-pagination]");
      if (!incomingItems || !incomingPagination) {
        throw new Error("Feed response did not contain the expected fragment");
      }

      const firstNewPost = incomingItems.firstElementChild;
      feed.append(...incomingItems.children);
      pagination.innerHTML = incomingPagination.innerHTML;
      pagination.querySelector("[data-feed-previous]")?.remove();
      status().textContent = pagination.dataset.loadedText;

      if (manual) {
        firstNewPost?.querySelector(".post-card__title a")?.focus();
      }
      pageLoaded = true;
    } catch {
      link.removeAttribute("aria-disabled");
      link.textContent = originalLabel;
      status().textContent = pagination.dataset.errorText;
    } finally {
      loading = false;
      feed.removeAttribute("aria-busy");
    }

    if (pageLoaded) {
      observeNextPage();
    }
  };

  pagination.addEventListener("click", (event) => {
    const link = event.target.closest("[data-feed-next]");
    if (!link) {
      return;
    }
    event.preventDefault();
    loadNextPage(true);
  });

  observeNextPage();
})();
