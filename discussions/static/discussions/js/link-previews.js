(() => {
  'use strict';
  const requests = new Map();
  const queue = [];
  let active = 0;

  function drain() {
    // Avoid bursts of rate-limit writes, including SQLite's single-writer setup.
    while (active < 1 && queue.length) {
      active++;
      queue.shift()().finally(() => { active--; drain(); });
    }
  }

  function metadata(endpoint, url, csrf) {
    const key = `${endpoint}|${url}`;
    if (!requests.has(key)) {
      requests.set(key, new Promise(resolve => {
        queue.push(async () => {
          try {
            const options = { credentials: 'same-origin', headers: { Accept: 'application/json' }, signal: AbortSignal.timeout(10000) };
            let address = endpoint;
            if (csrf) {
              options.method = 'POST';
              options.headers['X-CSRFToken'] = csrf;
              options.body = new URLSearchParams({ url });
            } else {
              address += '?' + new URLSearchParams({ url });
            }
            const response = await fetch(address, options);
            resolve(response.ok ? await response.json() : null);
          } catch (_) { resolve(null); }
        });
        drain();
      }));
    }
    return requests.get(key);
  }

  function fill(card, data) {
    if (!data) return;
    const title = card.querySelector('.link-preview__title');
    title.textContent = data.title || card.dataset.url;
    let description = card.querySelector('.link-preview__description');
    if (data.description && !description) {
      description = document.createElement('p');
      description.className = 'link-preview__description';
      description.textContent = data.description;
      title.after(description);
    }
    if (data.image && !card.querySelector('img')) {
      let imageUrl;
      try { imageUrl = new URL(data.image); } catch (_) { return; }
      if (imageUrl.protocol !== 'https:') return;
      const image = document.createElement('img');
      image.className = 'link-preview__image';
      image.alt = '';
      image.loading = 'lazy';
      image.decoding = 'async';
      image.referrerPolicy = 'no-referrer';
      const imageLink = document.createElement('a');
      imageLink.className = 'link-preview__image-link';
      imageLink.href = title.href;
      imageLink.target = '_blank';
      imageLink.rel = title.rel;
      imageLink.setAttribute('aria-label', title.textContent);
      image.addEventListener('error', () => imageLink.remove(), { once: true });
      image.src = imageUrl.href;
      imageLink.append(image);
      (description || title).after(imageLink);
    }
  }

  function createCard(url) {
    const card = document.createElement('article');
    card.className = 'link-preview';
    card.dir = 'auto';
    card.dataset.url = url;
    const domain = document.createElement('span');
    domain.className = 'link-preview__domain';
    domain.textContent = new URL(url).hostname;
    const title = document.createElement('a');
    title.className = 'link-preview__title';
    title.href = url;
    title.target = '_blank';
    title.rel = 'nofollow ugc noopener noreferrer';
    title.textContent = url;
    card.append(domain, title);
    return card;
  }

  function initComposer(root) {
    const list = root.querySelector('[data-composer-link-previews]');
    if (!list) return;
    const textarea = root.querySelector('textarea');
    const enabled = root.querySelector('[name=show_link_previews]');
    const exclusions = textarea.form.querySelector('[name=link_preview_exclusions]');
    const csrf = textarea.form.querySelector('[name=csrfmiddlewaretoken]').value;
    let hidden;
    try { hidden = new Set(JSON.parse(exclusions.value || '[]')); } catch (_) { hidden = new Set(); }
    let entries = new Map();
    let timer;
    let sequence = 0;
    let controller;

    function updateCard(url, card) {
      const suppressed = hidden.has(url);
      card.classList.toggle('is-suppressed', suppressed);
      const toggle = card.querySelector('button');
      toggle.textContent = suppressed ? root.dataset.showLinkPreview : root.dataset.hideLinkPreview;
      toggle.setAttribute('aria-label', `${toggle.textContent}: ${url}`);
      if (enabled.checked && !suppressed) {
        metadata(root.dataset.linkPreviewUrl, url, csrf).then(data => {
          if (entries.get(url) === card && !hidden.has(url) && enabled.checked) fill(card, data);
        });
      }
    }

    function sync(urls) {
      const next = new Map();
      urls.forEach(url => {
        let card = entries.get(url);
        if (!card) {
          card = createCard(url);
          const toggle = document.createElement('button');
          toggle.type = 'button';
          toggle.className = 'link-preview__toggle';
          toggle.addEventListener('click', () => {
            if (hidden.has(url)) hidden.delete(url); else hidden.add(url);
            exclusions.value = JSON.stringify([...hidden]);
            updateCard(url, card);
          });
          card.append(toggle);
        }
        next.set(url, card);
      });
      entries.forEach((card, url) => { if (!next.has(url)) card.remove(); });
      entries = next;
      let index = 0;
      entries.forEach((card, url) => {
        if (list.children[index] !== card) list.insertBefore(card, list.children[index] || null);
        index++;
        updateCard(url, card);
      });
      list.hidden = !enabled.checked;
    }

    async function detect(current) {
      if (!/(?:https?:\/\/|www\.)/i.test(textarea.value)) { sync([]); return; }
      controller = new AbortController();
      try {
        const response = await fetch(root.dataset.previewUrl, {
          method: 'POST', credentials: 'same-origin', signal: controller.signal,
          headers: { 'X-CSRFToken': csrf, Accept: 'application/json' },
          body: new URLSearchParams({ content: textarea.value, kind: 'post' }),
        });
        if (!response.ok) return;
        const data = await response.json();
        if (current === sequence && Array.isArray(data.links)) sync(data.links);
      } catch (_) { /* Writing and publishing also work without preview requests. */ }
    }

    function schedule() {
      clearTimeout(timer);
      controller?.abort();
      const current = ++sequence;
      timer = setTimeout(() => detect(current), 700);
    }
    textarea.addEventListener('input', schedule);
    enabled.addEventListener('change', () => {
      list.hidden = !enabled.checked;
      entries.forEach((card, url) => updateCard(url, card));
    });
    schedule();
  }

  function observePublished(container) {
    container.querySelectorAll('[data-link-preview]:not([data-preview-ready])').forEach(card => {
      card.dataset.previewReady = 'true';
      observer.observe(card);
    });
  }
  const observer = new IntersectionObserver(entries => {
    entries.filter(entry => entry.isIntersecting).forEach(({ target: card }) => {
      observer.unobserve(card);
      metadata(card.dataset.endpoint, card.dataset.url).then(data => fill(card, data));
    });
  }, { rootMargin: '200px' });
  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-post-composer]').forEach(initComposer);
    observePublished(document);
    new MutationObserver(records => {
      records.forEach(record => record.addedNodes.forEach(node => {
        if (node.nodeType === Node.ELEMENT_NODE) observePublished(node);
      }));
    }).observe(document.body, { childList: true, subtree: true });
  });
})();
