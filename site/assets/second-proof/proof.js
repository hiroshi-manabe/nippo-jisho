const get = id => document.getElementById(id);
const decisions = ['Accept', 'Keep', 'Revisit'];
const batch = 16;
// The cards are fetched after navigation, too late for native restoration.
if ('scrollRestoration' in history) history.scrollRestoration = 'manual';

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function link(url, label) {
  const a = el('a', label);
  a.href = url;
  a.target = '_blank';
  a.rel = 'noopener';
  return a;
}

// Lossless JPEG strips start at the preceding 16-pixel block boundary.
// Clip that padding and reuse the same strip for the enlarged detail.
function scan(id, crop, detail) {
  const [x, y, w, h] = crop.xywh;
  const [left, top, width, height] = (detail || crop).xywh;
  const src = 'scans/' + [id.slice(4), x, y, w, h].join('-') + '.jpg';
  const frame = link(src);
  frame.className = detail ? 'scan detail' : 'scan';
  frame.style.aspectRatio = width + '/' + height;
  const img = el('img');
  img.alt = detail ? 'Enlarged scan detail' : 'Original line';
  img.loading = 'lazy';
  img.style.width = (w + x % 16) * 100 / width + '%';
  img.style.left = (x - x % 16 - left) * 100 / width + '%';
  img.style.top = (y - y % 16 - top) * 100 / height + '%';
  img.onerror = () => frame.replaceChildren('Scan unavailable. Tap to retry in a new tab.');
  img.src = src;
  frame.append(img);
  return frame;
}

function original(q) {
  const line = el('div', null, 'source');
  let pos = 0;
  for (const run of q.runs) {
    const span = el(run.typeface === 'italic' ? 'i' : run.typeface === 'display' ? 'b' : 'span');
    const chars = Array.from(run.text);
    const start = Math.max(0, q.offset - pos);
    const end = Math.min(chars.length, q.end - pos);
    if (start < end) {
      span.append(chars.slice(0, start).join(''), el('mark', chars.slice(start, end).join('')), chars.slice(end).join(''));
    } else {
      span.textContent = run.text;
    }
    line.append(span);
    pos += chars.length;
  }
  return line;
}

function start(data) {
  const storeKey = 'nippo-proof:' + data.baseline;
  const positionKey = storeKey + ':from-f305:position';
  // Keep the full, frozen proof for comparison and old decision files.
  const allKeys = new Set(data.proposals.map(q => q.key));
  const proposals = data.proposals.filter(q =>
    Number(q.view.slice(1)) > 304 && q.category !== 'Spacing' &&
    (q.confidence === 'medium' || q.category === 'Typeface'));
  const keys = new Set(proposals.map(q => q.key));
  const pageCounts = new Map();
  for (const q of proposals) pageCounts.set(q.id, (pageCounts.get(q.id) || 0) + 1);
  const choices = new Map();
  const filters = ['search', 'category', 'confidence', 'filter'].map(get);
  let visible;
  let pageOffset = 0;

  const readDecisions = () => JSON.parse(localStorage.getItem(storeKey) || '{}');
  try {
    const saved = readDecisions();
    for (const [key, decision] of Object.entries(saved)) {
      if (keys.has(key) && decisions.includes(decision)) choices.set(key, decision);
    }
  } catch {
    get('warning').textContent = 'Saved decisions could not be read. Import your latest export if available.';
  }

  function count() {
    get('count').textContent = (keys.size - choices.size) + ' unmarked · ' +
      [...choices.values()].filter(v => v === 'Revisit').length + ' to revisit';
    get('export').disabled = !choices.size;
  }

  function save() {
    try {
      const saved = readDecisions();
      for (const key of keys) delete saved[key];
      Object.assign(saved, Object.fromEntries(choices));
      localStorage.setItem(storeKey, JSON.stringify(saved));
    } catch {
      get('warning').textContent = 'Storage unavailable. Export your decisions before leaving.';
    }
    count();
  }

  function card(q) {
    const article = el('article');
    article.id = q.key;
    const header = el('div', null, 'row linehead');
    header.append(link('../../#' + q.view, q.view + '/' + q.line),
      el('small', q.category + ' · ' + q.confidence + ' confidence'));
    if (q.issues.length) header.append(el('small', 'Previous edits: #' + q.issues.join(', #')));
    header.append(link(q.source, 'Original scan ↗'));
    article.append(header, scan(q.id, q.crop));
    const body = el('div', null, 'bottom');
    if (q.detail) body.append(scan(q.id, q.crop, q.detail));
    if (q.extra) body.append(el('small', q.extra.label), scan(q.also[0], q.extra));
    const change = el('div', null, 'row change');
    const proposed = [q.new.replaceAll(' ', '␣') || 'Delete', q.typeface, q.role].filter(Boolean);
    change.append(el('span', q.old.replaceAll(' ', '␣')), '→', el('span', proposed.join(' · ')));
    body.append(change, original(q), el('p', q.reason));
    if (q.reading) body.append(el('small', 'Original hint: ' + q.reading));
    const picks = el('div', null, 'row picks');
    function update() {
      for (const btn of picks.children) btn.setAttribute('aria-pressed', choices.get(q.key) === btn.textContent);
    }
    for (const decision of decisions) {
      const button = el('button', decision);
      button.onclick = () => {
        if (choices.get(q.key) === decision) choices.delete(q.key);
        else choices.set(q.key, decision);
        save();
        update();
      };
      picks.append(button);
    }
    update();
    body.append(picks);
    article.append(body);
    return article;
  }

  // Keep a filtered list stable during marking so the next card doesn't jump
  // under a finger. Refilter on a new search, import, or revisit.
  function filter(position) {
    const [term, type, confidence, decision] = filters.map(n => n.value.trim());
    const search = term.toLowerCase();
    const pageOnly = /^f\d+$/.test(search);
    visible = proposals.filter(q =>
      (!type || q.category === type) &&
      (!confidence || q.confidence === confidence) &&
      (!decision || (choices.get(q.key) || 'Unmarked') === decision) &&
      (pageOnly ? q.view === search :
        !search || [q.view + '/' + q.line, q.before, q.after, q.reason].join(' ').toLowerCase().includes(search)));
    const index = visible.findIndex(q => q.key === position?.key);
    const fallback = Number.isInteger(position?.pageOffset) ? position.pageOffset : 0;
    const target = index >= 0 ? index : Math.max(0, Math.min(fallback, visible.length - 1));
    show(Math.floor(target / batch) * batch);
  }

  function show(offset) {
    pageOffset = offset;
    const end = Math.min(offset + batch, visible.length);
    get('cards').replaceChildren(...visible.slice(offset, end).map(card));
    if (!visible.length) get('cards').append(el('p', 'No matching suggestions.'));
    for (const pager of document.querySelectorAll('.pager')) {
      const prev = el('button', '← Previous');
      const next = el('button', 'Next →');
      prev.disabled = offset === 0;
      next.disabled = end === visible.length;
      function go(to) {
        show(to);
        window.scrollTo(0, document.querySelector('.pager').offsetTop - readingEdge());
        remember();
      }
      prev.onclick = () => go(offset - batch);
      next.onclick = () => go(end);
      pager.replaceChildren(prev, el('span', (visible.length ? offset + 1 : 0) + '–' + end + ' of ' + visible.length), next);
      pager.hidden = visible.length <= batch;
    }
  }

  function readingEdge() {
    const tools = get('tools');
    return getComputedStyle(tools).position === 'sticky' ? tools.offsetHeight : 0;
  }

  // Save the card as well as the pixel position: a change in iPad width
  // can reflow every preceding line. Scans reserve their size before loading.
  let saveTimer;
  function remember() {
    clearTimeout(saveTimer);
    const edge = readingEdge();
    const anchor = [...get('cards').children].find(node =>
      node.id && node.getBoundingClientRect().bottom > edge);
    const position = {
      filters: filters.map(n => n.value), pageOffset, scrollY: window.scrollY,
      key: anchor?.id, top: anchor && anchor.getBoundingClientRect().top - edge,
      summary: get('summary').open,
    };
    try {
      localStorage.setItem(positionKey, JSON.stringify(position));
    } catch {
      get('warning').textContent = 'Could not save your reading position in this browser.';
    }
  }

  function resume() {
    let position;
    try { position = JSON.parse(localStorage.getItem(positionKey)); } catch { /* Start at the top. */ }
    if (Array.isArray(position?.filters)) {
      filters.forEach((n, i) => { n.value = position.filters[i] || ''; });
    }
    if (position?.summary) {
      get('summary').open = true;
      renderSummary();
    }
    filter(position);
    if (!Number.isFinite(position?.scrollY)) return;
    const anchor = keys.has(position.key) && get(position.key);
    const y = anchor && position.scrollY > 0 && Number.isFinite(position.top)
      ? window.scrollY + anchor.getBoundingClientRect().top - readingEdge() - position.top
      : position.scrollY;
    window.scrollTo(0, y);
  }

  get('export').onclick = () => {
    const records = proposals.filter(q => choices.has(q.key)).map(q => ({...q, decision: choices.get(q.key)}));
    const blob = new Blob([JSON.stringify({baseline: data.baseline, records}, null, 2)], {type: 'application/json'});
    const a = el('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'nippo-proof-' + data.baseline.slice(0, 8) + '-f305-on.json';
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  };

  get('import').onclick = () => get('file').click();
  get('file').onchange = async event => {
    const [file] = event.target.files;
    if (!file) return;
    event.target.value = '';
    const incoming = new Map();
    try {
      const saved = JSON.parse(await file.text());
      if (saved.baseline !== data.baseline || !Array.isArray(saved.records)) throw Error();
      for (const {key, decision} of saved.records) {
        if (!allKeys.has(key) || incoming.has(key) || !decisions.includes(decision)) throw Error();
        if (keys.has(key)) incoming.set(key, decision);
      }
    } catch {
      get('notice').textContent = 'Not a valid decisions file for this proof. No changes made.';
      return;
    }
    const conflicts = [...incoming].filter(([k, v]) => choices.has(k) && choices.get(k) !== v).length;
    if (conflicts && !confirm('Replace ' + conflicts + ' different local decisions with those in the file?')) return;
    for (const [k, v] of incoming) choices.set(k, v);
    save();
    get('notice').textContent = 'Imported ' + incoming.size + ' decisions in this queue. Other local choices were kept.';
    filter({pageOffset});
    remember();
  };

  get('scope').textContent = 'After f304 · ' + keys.size + ' suggestions on ' + pageCounts.size +
    ' pages · medium confidence and all typeface changes · no spacing-only changes';
  for (const category of [...new Set(proposals.map(q => q.category))].sort()) {
    const n = proposals.filter(q => q.category === category).length;
    get('category').add(new Option(category + ' · ' + n, category));
  }
  for (const control of filters) {
    control.oninput = () => {
      filter();
      window.scrollTo(0, 0);
      remember();
    };
  }
  function renderSummary() {
    if (get('pages').childElementCount) return;
    for (const p of data.pages) {
      if (!pageCounts.has(p.id)) continue;
      const row = el('p');
      row.append(el('b', p.view + ' · ' + p.body + ' lines · ' + pageCounts.get(p.id) + ' in queue. '), p.summary);
      if (p.watch) row.append(el('div', typeof p.watch === 'string' ? p.watch : JSON.stringify(p.watch)));
      get('pages').append(row);
    }
  }
  get('summary').ontoggle = () => {
    if (get('summary').open) renderSummary();
    remember();
  };
  get('summary').hidden = get('tools').hidden = false;
  count();
  resume();
  window.addEventListener('scroll', () => {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(remember, 150);
  }, {passive: true});
  window.addEventListener('pagehide', remember);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) remember();
  });
}

fetch('proposals.json')
  .then(response => response.json())
  .then(start)
  .catch(() => { get('scope').textContent = 'Could not load suggestions. Reload this page to try again.'; });
