(() => {
  document.querySelectorAll('[data-poll-composer]').forEach((composer) => {
    const fallback = composer.querySelector('[data-poll-fallback]');
    const textarea = fallback.querySelector('textarea');
    const options = composer.querySelector('[data-poll-options]');
    const add = composer.querySelector('[data-poll-add]');
    const clear = composer.querySelector('[data-poll-clear]');
    const form = composer.closest('form');
    const inputs = () => [...options.querySelectorAll('input')];
    const sync = () => {
      textarea.value = inputs().map((input) => input.value).filter((value) => value.trim()).join('\n');
    };
    const update = () => {
      inputs().forEach((input, index) => {
        const label = `${composer.dataset.optionLabel} ${index + 1}`;
        input.setAttribute('aria-label', label);
        input.placeholder = label;
        input.closest('.poll-composer__option').querySelector('button').disabled = inputs().length <= 2;
      });
      add.disabled = inputs().length >= 8;
      sync();
    };
    const append = (value = '') => {
      const row = document.createElement('div');
      row.className = 'poll-composer__option';
      const input = document.createElement('input');
      input.type = 'text';
      input.value = value;
      input.maxLength = 120;
      input.autocomplete = 'off';
      if (textarea.getAttribute('aria-invalid')) input.setAttribute('aria-invalid', 'true');
      if (textarea.getAttribute('aria-describedby')) input.setAttribute('aria-describedby', textarea.getAttribute('aria-describedby'));
      input.addEventListener('input', sync);
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'button button--ghost';
      remove.textContent = '×';
      remove.setAttribute('aria-label', composer.dataset.removeLabel);
      remove.addEventListener('click', () => {
        const index = inputs().indexOf(input);
        row.remove();
        update();
        inputs()[Math.max(0, index - 1)].focus();
      });
      row.append(input, remove);
      options.append(row);
      return input;
    };
    const initial = textarea.value.split('\n').map((value) => value.trim()).filter(Boolean);
    // Preserve invalid submitted answers so the server's validation can be corrected.
    (initial.length ? initial : ['', '']).forEach((value) => append(value));
    if (inputs().length < 2) append();
    fallback.hidden = true;
    add.hidden = false;
    clear.hidden = false;
    update();
    add.addEventListener('click', () => {
      if (inputs().length >= 8) return;
      const input = append();
      update();
      input.focus();
    });
    clear.addEventListener('click', () => {
      options.replaceChildren();
      append();
      append();
      composer.querySelector('select').value = '';
      update();
      composer.open = false;
      composer.querySelector('summary').focus();
    });
    form.addEventListener('submit', sync);
    form.addEventListener('reset', () => {
      setTimeout(() => {
        options.replaceChildren();
        (initial.length ? initial : ['', '']).forEach((value) => append(value));
        update();
      }, 0);
    });
  });
})();
