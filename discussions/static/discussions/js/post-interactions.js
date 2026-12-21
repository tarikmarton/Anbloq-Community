(() => {
  const interactionSelector = "form[data-post-interaction]";

  const rememberScrollPosition = () => {
    try {
      sessionStorage.setItem(
        "anbloq-post-scroll",
        JSON.stringify({ path: `${location.pathname}${location.search}`, y: scrollY }),
      );
    } catch {
      // The regular form submission still works when storage is unavailable.
    }
  };

  const restoreScrollPosition = () => {
    try {
      const storedPosition = sessionStorage.getItem("anbloq-post-scroll");
      if (!storedPosition) return;

      sessionStorage.removeItem("anbloq-post-scroll");
      const position = JSON.parse(storedPosition);
      if (
        position.path === `${location.pathname}${location.search}` &&
        Number.isFinite(position.y)
      ) {
        scrollTo(0, position.y);
      }
    } catch {
      // Ignore unavailable or malformed session storage.
    }
  };

  const updateVoteButtons = (group, { vote, upvotes, downvotes }) => {
    group.querySelectorAll("[data-vote-kind]").forEach((button) => {
      const isActive = button.dataset.voteKind === vote;
      button.classList.toggle("reaction-button--active", isActive);
      button.setAttribute("aria-pressed", String(isActive));

      const count = button.querySelector(".post-vote-button__count");
      if (count) {
        count.textContent = button.dataset.voteKind === "upvote" ? upvotes : downvotes;
      }
    });
  };

  const updateSaveButton = (button, isSaved) => {
    button.classList.toggle("reaction-button--active", isSaved);
    button.setAttribute("aria-pressed", String(isSaved));

    const label = button.querySelector("[data-save-button-label]");
    if (label) {
      label.textContent = isSaved ? button.dataset.savedLabel : button.dataset.saveLabel;
    }
  };

  document.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.matches(interactionSelector)) return;

    event.preventDefault();
    const button = event.submitter || form.querySelector('button[type="submit"]');
    if (!(button instanceof HTMLButtonElement) || button.disabled) return;
    const voteGroup = form.closest("[data-vote-group]");
    const busyTarget = voteGroup || form;
    if (busyTarget.getAttribute("aria-busy") === "true") return;

    const commentVote = form.hasAttribute("data-comment-vote");
    const voteError = form.querySelector("[data-comment-vote-error]");
    const body = new FormData(form, button);
    if (voteError) voteError.hidden = true;
    if (!commentVote) button.disabled = true;
    busyTarget.setAttribute("aria-busy", "true");

    try {
      const response = await fetch(form.action, {
        method: "POST",
        body,
        credentials: "same-origin",
        headers: {
          Accept: "application/json",
          "X-Requested-With": "XMLHttpRequest",
        },
      });

      if (commentVote && response.redirected) {
        location.assign(response.url);
        return;
      }
      if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) {
        throw new Error("Interaction request failed");
      }

      const result = await response.json();
      if (voteGroup) {
        updateVoteButtons(voteGroup, result);
      } else {
        updateSaveButton(button, result.saved);
      }
    } catch {
      if (voteError) {
        // A failed response does not mean the vote was not saved. Do not submit it twice.
        voteError.hidden = false;
      } else {
        rememberScrollPosition();
        HTMLFormElement.prototype.submit.call(form);
      }
    } finally {
      if (!commentVote) button.disabled = false;
      busyTarget.removeAttribute("aria-busy");
    }
  });

  restoreScrollPosition();
})();
