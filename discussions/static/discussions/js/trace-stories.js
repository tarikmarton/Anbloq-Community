(() => {
  const viewer = document.querySelector("[data-story-viewer]");
  const triggers = Array.from(document.querySelectorAll("[data-story-trigger]"));
  if (!viewer || !triggers.length || typeof viewer.showModal !== "function") {
    return;
  }

  const FRAME_DURATION = 6000;
  const progressRoot = viewer.querySelector("[data-story-progress]");
  const media = viewer.querySelector("[data-story-media]");
  const textFrame = viewer.querySelector("[data-story-text-frame]");
  const caption = viewer.querySelector("[data-story-caption]");
  const author = viewer.querySelector("[data-story-author]");
  const time = viewer.querySelector("[data-story-time]");
  const avatar = viewer.querySelector("[data-story-avatar]");
  const initials = viewer.querySelector("[data-story-initials]");
  const profileLink = viewer.querySelector("[data-story-profile-link]");
  const pauseButton = viewer.querySelector("[data-story-pause]");
  const pauseIcon = viewer.querySelector("[data-story-pause-icon]");
  const playIcon = viewer.querySelector("[data-story-play-icon]");
  const deleteButton = viewer.querySelector("[data-story-delete]");
  const announcer = viewer.querySelector("[data-story-announcer]");
  const groups = Array.from(viewer.querySelectorAll("[data-story-group]")).map(
    (group) => ({
      author: group.dataset.author,
      profileUrl: group.dataset.profileUrl,
      avatar: group.dataset.avatar,
      canDelete: group.dataset.canDelete === "true" || group.dataset.owner === "true",
      frames: Array.from(group.querySelectorAll("[data-story-frame]")).map(
        (frame) => ({ ...frame.dataset }),
      ),
    }),
  );

  let groupIndex = 0;
  let frameIndex = 0;
  let progress = 0;
  let lastTick = 0;
  let animationFrame = 0;
  let manuallyPaused = false;
  let pressPaused = false;
  let touchStartX = 0;
  let suppressNextClick = false;
  const sentSeen = new Set();

  const csrfToken = () => {
    const match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  };

  const formatRelativeTime = (dateValue) => {
    const seconds = Math.round((new Date(dateValue).getTime() - Date.now()) / 1000);
    const formatter = new Intl.RelativeTimeFormat(document.documentElement.lang || undefined, {
      numeric: "auto",
    });
    if (Math.abs(seconds) < 60) {
      return formatter.format(seconds, "second");
    }
    const minutes = Math.round(seconds / 60);
    if (Math.abs(minutes) < 60) {
      return formatter.format(minutes, "minute");
    }
    return formatter.format(Math.round(minutes / 60), "hour");
  };

  const currentGroup = () => groups[groupIndex];
  const currentFrame = () => currentGroup()?.frames[frameIndex];
  const isPaused = () => manuallyPaused || pressPaused || document.hidden;
  const resetTickClock = () => {
    lastTick = performance.now();
  };

  const updatePauseControl = () => {
    pauseButton.setAttribute("aria-pressed", String(manuallyPaused));
    pauseButton.setAttribute(
      "aria-label",
      manuallyPaused ? viewer.dataset.pausedLabel : viewer.dataset.playingLabel,
    );
    pauseIcon.hidden = manuallyPaused;
    playIcon.hidden = !manuallyPaused;
  };

  const renderProgress = () => {
    const group = currentGroup();
    progressRoot.replaceChildren();
    group.frames.forEach((_frame, index) => {
      const track = document.createElement("span");
      const fill = document.createElement("span");
      fill.style.transform = `scaleX(${index < frameIndex ? 1 : 0})`;
      track.append(fill);
      progressRoot.append(track);
    });
  };

  const updateProgress = () => {
    const fills = progressRoot.querySelectorAll(":scope > span > span");
    fills.forEach((fill, index) => {
      const value = index < frameIndex ? 1 : index === frameIndex ? progress : 0;
      fill.style.transform = `scaleX(${Math.min(value, 1)})`;
    });
  };

  const markSeen = (frame) => {
    triggers[groupIndex]?.classList.add("trace-bubble--seen");
    if (!frame.seenUrl || sentSeen.has(frame.traceId) || !csrfToken()) {
      return;
    }
    sentSeen.add(frame.traceId);
    fetch(frame.seenUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "X-CSRFToken": csrfToken(),
      },
    }).catch(() => sentSeen.delete(frame.traceId));
  };

  const preloadNext = () => {
    const group = currentGroup();
    const next = group.frames[frameIndex + 1] || groups[groupIndex + 1]?.frames[0];
    if (next?.imageUrl) {
      const image = new Image();
      image.src = next.imageUrl;
    }
  };

  const renderFrame = () => {
    const group = currentGroup();
    const frame = currentFrame();
    if (!group || !frame) {
      viewer.close();
      return;
    }

    progress = 0;
    resetTickClock();
    renderProgress();
    author.textContent = group.author;
    time.textContent = formatRelativeTime(frame.createdAt);
    time.dateTime = frame.createdAt;
    profileLink.href = group.profileUrl;
    deleteButton.hidden = !group.canDelete;

    if (group.avatar) {
      avatar.src = group.avatar;
      avatar.hidden = false;
      initials.hidden = true;
    } else {
      avatar.removeAttribute("src");
      avatar.hidden = true;
      initials.textContent = group.author.slice(0, 1).toUpperCase();
      initials.hidden = false;
    }

    if (frame.imageUrl) {
      media.src = frame.imageUrl;
      media.alt = frame.imageAlt || "";
      if (frame.imageWidth) media.width = Number(frame.imageWidth);
      if (frame.imageHeight) media.height = Number(frame.imageHeight);
      media.hidden = false;
      textFrame.hidden = true;
      caption.textContent = frame.caption || "";
      caption.hidden = !frame.caption;
    } else {
      media.removeAttribute("src");
      media.alt = "";
      media.hidden = true;
      textFrame.textContent = frame.caption;
      textFrame.hidden = false;
      caption.hidden = true;
    }

    announcer.textContent = `${group.author}, ${frameIndex + 1} / ${group.frames.length}`;
    markSeen(frame);
    preloadNext();
  };

  const closeViewer = () => {
    if (viewer.open) {
      viewer.close();
    }
  };

  const nextFrame = () => {
    const group = currentGroup();
    if (frameIndex < group.frames.length - 1) {
      frameIndex += 1;
      renderFrame();
      return;
    }
    if (groupIndex < groups.length - 1) {
      groupIndex += 1;
      frameIndex = 0;
      renderFrame();
      return;
    }
    closeViewer();
  };

  const previousFrame = () => {
    if (progress > 0.18) {
      renderFrame();
      return;
    }
    if (frameIndex > 0) {
      frameIndex -= 1;
      renderFrame();
      return;
    }
    if (groupIndex > 0) {
      groupIndex -= 1;
      frameIndex = groups[groupIndex].frames.length - 1;
      renderFrame();
    } else {
      renderFrame();
    }
  };

  const tick = (now) => {
    if (!viewer.open) {
      return;
    }
    if (!isPaused()) {
      progress += (now - lastTick) / FRAME_DURATION;
      updateProgress();
      if (progress >= 1) {
        nextFrame();
      }
    }
    lastTick = now;
    animationFrame = requestAnimationFrame(tick);
  };

  const openViewer = (nextGroupIndex, nextFrameIndex = 0) => {
    groupIndex = nextGroupIndex;
    frameIndex = nextFrameIndex;
    manuallyPaused = false;
    pressPaused = false;
    updatePauseControl();
    if (!viewer.open) {
      viewer.showModal();
    }
    document.body.classList.add("trace-viewer-open");
    renderFrame();
    cancelAnimationFrame(animationFrame);
    animationFrame = requestAnimationFrame(tick);
  };

  triggers.forEach((trigger) => {
    trigger.addEventListener("click", () => openViewer(Number(trigger.dataset.storyGroupIndex)));
  });

  viewer.querySelector("[data-story-close]").addEventListener("click", closeViewer);
  viewer.querySelector("[data-story-next]").addEventListener("click", () => {
    if (suppressNextClick) {
      suppressNextClick = false;
      return;
    }
    nextFrame();
  });
  viewer.querySelector("[data-story-previous]").addEventListener("click", () => {
    if (suppressNextClick) {
      suppressNextClick = false;
      return;
    }
    previousFrame();
  });

  pauseButton.addEventListener("click", () => {
    manuallyPaused = !manuallyPaused;
    updatePauseControl();
  });

  deleteButton.addEventListener("click", async () => {
    const frame = currentFrame();
    if (!frame?.deleteUrl || !window.confirm(viewer.dataset.deleteConfirm)) {
      return;
    }
    manuallyPaused = true;
    updatePauseControl();
    const response = await fetch(frame.deleteUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "X-CSRFToken": csrfToken(),
      },
    });
    if (response.ok) {
      closeViewer();
      window.location.reload();
    } else {
      manuallyPaused = false;
      updatePauseControl();
    }
  });

  const navigationButtons = viewer.querySelectorAll("[data-story-previous], [data-story-next]");
  navigationButtons.forEach((button) => {
    button.addEventListener("pointerdown", () => {
      pressPaused = true;
    });
    ["pointerup", "pointercancel", "pointerleave"].forEach((eventName) => {
      button.addEventListener(eventName, () => {
        pressPaused = false;
      });
    });
  });

  viewer.querySelector("[data-story-stage]").addEventListener(
    "touchstart",
    (event) => {
      touchStartX = event.changedTouches[0].clientX;
    },
    { passive: true },
  );
  viewer.querySelector("[data-story-stage]").addEventListener(
    "touchend",
    (event) => {
      const distance = event.changedTouches[0].clientX - touchStartX;
      if (Math.abs(distance) < 52) {
        return;
      }
      suppressNextClick = true;
      if (distance < 0) nextFrame();
      else previousFrame();
    },
    { passive: true },
  );

  document.addEventListener("keydown", (event) => {
    if (!viewer.open) return;
    if (event.key === "ArrowRight") nextFrame();
    if (event.key === "ArrowLeft") previousFrame();
    if (event.key === " ") {
      event.preventDefault();
      manuallyPaused = !manuallyPaused;
      updatePauseControl();
    }
  });

  document.addEventListener("visibilitychange", resetTickClock);
  window.addEventListener("pageshow", resetTickClock);

  viewer.addEventListener("click", (event) => {
    if (event.target === viewer) closeViewer();
  });
  viewer.addEventListener("close", () => {
    cancelAnimationFrame(animationFrame);
    document.body.classList.remove("trace-viewer-open");
  });

  const requestedTrace = new URL(window.location.href).searchParams.get("trace");
  if (requestedTrace) {
    groups.some((group, nextGroupIndex) => {
      const nextFrameIndex = group.frames.findIndex(
        (frame) => String(frame.traceId) === requestedTrace,
      );
      if (nextFrameIndex < 0) return false;
      openViewer(nextGroupIndex, nextFrameIndex);
      const cleanUrl = new URL(window.location.href);
      cleanUrl.searchParams.delete("trace");
      history.replaceState({}, "", cleanUrl);
      return true;
    });
  }
})();
