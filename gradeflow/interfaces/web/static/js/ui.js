// Utilitários de interface: criação de elementos, modais, avisos e datas.

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') el.className = value;
    else if (key === 'dataset') Object.assign(el.dataset, value);
    else if (key.startsWith('on') && typeof value === 'function') {
      el.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (key === 'html') el.innerHTML = value;
    else if (value === true) el.setAttribute(key, '');
    else el.setAttribute(key, value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

let toastTimer;
export function toast(message, kind = 'ok') {
  const el = document.getElementById('toast');
  el.textContent = message;
  el.className = `toast ${kind === 'error' ? 'error' : ''}`;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 3500);
}

export function alertBox(message, kind = 'error') {
  return h('div', { class: `alert ${kind}`, role: kind === 'error' ? 'alert' : 'status' }, message);
}

// Abre um modal; `build(close)` devolve o conteúdo. Retorna a função close.
export function openModal(build, { onClose } = {}) {
  const root = document.getElementById('modal-root');
  const previous = document.activeElement;
  let backdrop;
  const close = () => {
    backdrop.remove();
    document.removeEventListener('keydown', onKey);
    onClose?.();
    previous?.focus?.();
  };
  const onKey = (e) => { if (e.key === 'Escape') close(); };
  const modal = h('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true' }, build(close));
  backdrop = h('div', { class: 'modal-backdrop' }, modal);
  backdrop.addEventListener('mousedown', (e) => { if (e.target === backdrop) close(); });
  document.addEventListener('keydown', onKey);
  root.append(backdrop);
  modal.querySelector('input, button.primary, button')?.focus();
  return close;
}

// Confirmação construída na própria página (sem window.confirm).
export function confirmDialog({ title, message, confirmLabel = 'Confirmar', danger = false }) {
  return new Promise((resolve) => {
    let answered = false;
    const close = openModal((done) => h('div', {},
      h('h2', {}, title),
      Array.isArray(message)
        ? h('ul', { class: 'conflicts' }, message.map((m) => h('li', {}, m)))
        : h('p', {}, message),
      h('div', { class: 'actions' },
        h('button', { class: 'btn', onclick: () => done() }, 'Cancelar'),
        h('button', {
          class: `btn ${danger ? 'danger' : 'primary'}`,
          onclick: () => { answered = true; resolve(true); done(); },
        }, confirmLabel))),
    { onClose: () => { if (!answered) resolve(false); } });
    return close;
  });
}

export function formatDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  const pad = (n) => String(n).padStart(2, '0');
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()}`;
}

export function fieldErrors(form, details) {
  form.querySelectorAll('.field-error').forEach((el) => el.remove());
  for (const [field, message] of Object.entries(details || {})) {
    const input = form.querySelector(`[name="${field}"]`);
    const anchor = input?.closest('.course-list') || input;
    anchor?.after(h('div', { class: 'field-error' }, message));
  }
}

export const DAY_LABEL = { SEG: 'Seg', TER: 'Ter', QUA: 'Qua', QUI: 'Qui', SEX: 'Sex', SAB: 'Sáb' };

export const icons = {
  swap: () => svgIcon('<path d="M4 7h13l-3-3M20 17H7l3 3" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'),
  planet: () => svgIcon('<circle cx="10" cy="10" r="5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M2.5 12.5c3 1.5 11 -1.5 14 -5" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M15.5 15.5l5 5" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/>'),
  close: () => svgIcon('<path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'),
};

function svgIcon(inner) {
  const span = document.createElement('span');
  span.innerHTML = `<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">${inner}</svg>`;
  return span.firstChild;
}
