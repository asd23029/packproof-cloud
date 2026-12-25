// Formatting, small components and dialogs shared by the pages.
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fix = (v, d) => {
  const s = Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  return `${v < 0 && Number(s.replace(/,/g, '')) ? '−' : ''}${s}`;
};
export const n0 = (v) => fix(v, 0), n1 = (v) => fix(v, 1), n2 = (v) => fix(v, 2);
export const signed = (v, d) => `${v > 0 && Number(fix(v, d).replace(/,/g, '')) ? '+' : ''}${fix(v, d)}`;
export { pct } from './engine.js';
export const zhDate = (d) => { const [y, m, day] = d.split('-'); return `${y} 年 ${+m} 月 ${+day} 日`; };
export const zhTime = (t) => new Date(t).toLocaleString('zh-TW', { year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });

export const opts = (list, value) => list.map(([v, t]) => `<option value="${esc(v)}"${String(v) === String(value) ? ' selected' : ''}>${esc(t)}</option>`).join('');
export const seg = (name, list, value, label) => `<fieldset class="seg"><legend class="sr">${label}</legend>${list.map(([v, t, small]) =>
  `<label><input type="radio" name="${name}" data-set="${name}" value="${esc(v)}"${String(v) === String(value) ? ' checked' : ''}>${esc(t)}${small ? `<small>${esc(small)}</small>` : ''}</label>`).join('')}</fieldset>`;
export const tag = (state, text) => `<span class="tag ${state}">${text}</span>`;
const GLYPH = { ok: 'M3.5 8.6l3 3 6-7', todo: 'M8 3v6.2M8 12.6v.1', fail: 'M4 4l8 8M12 4l-8 8', info: 'M4 8h8' };
/** A drawn sign, the same on every system. It always stands beside text that says the same. */
export const icon = (name) => `<svg class="icon" viewBox="0 0 16 16" aria-hidden="true"><path d="${GLYPH[name]}"/></svg>`;
export const passTag = (ok) => tag(ok ? 'ok' : 'todo', ok ? '通過' : '待改善');
export const table = (head, rows, cls = '') => `<div class="scroll"><table class="${cls}"><thead><tr>${head.map((h) => (Array.isArray(h) ? `<th class="${h[1]}">${h[0]}</th>` : `<th>${h}</th>`)).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`;

/** Grey rows that stand in for a list while the server answers. */
export const skeleton = (text, rows = 5) => `<div class="skeleton" role="status"><span class="sr">${esc(text)}</span>${'<i></i>'.repeat(rows)}</div>`;

/** Press feedback, for mouse and touch alike: a wave that starts where the button was pressed. */
export function ripple(button, x, y) {
  const r = button.getBoundingClientRect(), w = document.createElement('i');
  w.className = 'ripple';
  w.style.setProperty('--reach', `${2 * Math.hypot(Math.max(x - r.left, r.right - x), Math.max(y - r.top, r.bottom - y))}px`);
  w.style.left = `${x - r.left}px`; w.style.top = `${y - r.top}px`;
  button.append(w);
  w.onanimationend = () => w.remove();
}
/** Run a line once around a result that has just been recalculated. */
export function beam(el) {
  const b = document.createElement('i');
  b.className = 'beam'; b.setAttribute('aria-hidden', 'true');
  el.append(b);
  b.onanimationend = () => b.remove();
}

let timer;
export function toast(text) {
  const el = document.getElementById('toast');
  el.textContent = text; el.classList.add('on');
  clearTimeout(timer); timer = setTimeout(() => el.classList.remove('on'), 4000);
}

/**
 * Ask in a dialog. `body` may hold named controls; `check(values)` returns a message to keep the
 * dialog open, or { name, text } to show it under that control. Resolves with the values, or null when cancelled.
 */
export function ask({ title, body = '', ok = '確定', cancel = '取消', danger = false, check = () => '' }) {
  return new Promise((resolve) => {
    const d = document.createElement('dialog');
    d.setAttribute('aria-labelledby', 'dialog-title');
    d.innerHTML = `<form method="dialog"><h2 id="dialog-title">${esc(title)}</h2><div class="dialog-body">${body}</div><p class="error" role="alert" hidden></p>
      <div class="dialog-buttons">${cancel ? `<button type="button" class="btn" value="no">${esc(cancel)}</button>` : ''}<button class="btn ${danger ? 'danger' : 'primary'}" value="yes">${esc(ok)}</button></div></form>`;
    const form = d.querySelector('form'), error = d.querySelector('.error');
    let answer = null;
    /** The message goes under the control it is about, and leaves as soon as that control is changed. */
    const complain = (problem) => {
      const control = form.elements[problem.name], field = control?.closest('.field');
      error.textContent = problem.text ?? problem; error.hidden = false; error.id = 'problem';
      if (!field) return;
      field.after(error);
      if (field.parentElement.classList.contains('row')) field.parentElement.append(error);
      control.setAttribute('aria-invalid', 'true'); control.setAttribute('aria-describedby', 'problem'); control.focus();
      control.addEventListener('input', () => { control.removeAttribute('aria-invalid'); control.removeAttribute('aria-describedby'); error.hidden = true; }, { once: true });
    };
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const values = Object.fromEntries(new FormData(form));
      form.querySelectorAll('input[type=checkbox][name]').forEach((x) => { values[x.name] = x.checked; });
      const button = form.querySelector('[value=yes]');
      button.disabled = true;
      const problem = await check(values);
      button.disabled = false;
      if (problem) return complain(problem);
      answer = values; d.close();
    });
    d.querySelector('[value=no]')?.addEventListener('click', () => d.close());
    d.addEventListener('close', () => { d.remove(); resolve(answer); });
    document.body.append(d);
    d.showModal();
    (form.querySelector('[autofocus]') ?? form.querySelector('.dialog-body input, .dialog-body select') ?? form.querySelector('[value=yes]')).focus();
  });
}

export function download(data, name, type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet') {
  const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(new Blob([data], { type })), download: name.replace(/[\\/:*?"<>|]/g, '_') });
  a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
