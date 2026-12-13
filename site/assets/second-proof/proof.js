const get = id => document.getElementById(id);
const decisions = ['Accept', 'Keep', 'Revisit'];
const batch = 16;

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
  const keys = new Set(data.proposals.map(q => q.key));
  const choices = new Map();
  const filters = ['search', 'category', 'confidence', 'filter'].map(get);
  let visible;

  try {
    const saved = JSON.parse(localStorage.getItem(storeKey) || '{}');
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
      localStorage.setItem(storeKey, JSON.stringify(Object.fromEntries(choices)));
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
  function filter() {
    const [term, type, confidence, decision] = filters.map(n => n.value.trim());
    const search = term.toLowerCase();
    const pageOnly = /^f\d+$/.test(search);
    visible = data.proposals.filter(q =>
      (!type || q.category === type) &&
      (!confidence || q.confidence === confidence) &&
      (!decision || (choices.get(q.key) || 'Unmarked') === decision) &&
      (pageOnly ? q.view === search :
        !search || [q.view + '/' + q.line, q.before, q.after, q.reason].join(' ').toLowerCase().includes(search)));
    show(0);
  }

  function show(offset) {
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
        window.scrollTo(0, document.querySelector('.pager').offsetTop - get('tools').offsetHeight);
      }
      prev.onclick = () => go(offset - batch);
      next.onclick = () => go(end);
      pager.replaceChildren(prev, el('span', (visible.length ? offset + 1 : 0) + '–' + end + ' of ' + visible.length), next);
      pager.hidden = visible.length <= batch;
    }
  }

  get('export').onclick = () => {
    const records = data.proposals.filter(q => choices.has(q.key)).map(q => ({...q, decision: choices.get(q.key)}));
    const blob = new Blob([JSON.stringify({baseline: data.baseline, records}, null, 2)], {type: 'application/json'});
    const a = el('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'nippo-proof-' + data.baseline.slice(0, 8) + '.json';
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
        if (!keys.has(key) || incoming.has(key) || !decisions.includes(decision)) throw Error();
        incoming.set(key, decision);
      }
    } catch {
      get('notice').textContent = 'Not a valid decisions file for this proof. No changes made.';
      return;
    }
    const conflicts = [...incoming].filter(([k, v]) => choices.has(k) && choices.get(k) !== v).length;
    if (conflicts && !confirm('Replace ' + conflicts + ' different local decisions with those in the file?')) return;
    for (const [k, v] of incoming) choices.set(k, v);
    save();
    filter();
    get('notice').textContent = 'Imported ' + incoming.size + ' decisions. Other local choices were kept.';
  };

  get('scope').textContent = data.pages.length + ' pages rechecked · ' + data.body.toLocaleString('en') +
    ' body lines · ' + keys.size.toLocaleString('en') + ' suggestions · baseline ' + data.baseline.slice(0, 8);
  for (const category of [...new Set(data.proposals.map(q => q.category))].sort()) {
    const n = data.proposals.filter(q => q.category === category).length;
    get('category').add(new Option(category + ' · ' + n, category));
  }
  for (const control of filters) {
    control.oninput = () => {
      filter();
      window.scrollTo(0, 0);
    };
  }
  get('summary').ontoggle = () => {
    if (get('pages').childElementCount) return;
    for (const p of data.pages) {
      const row = el('p');
      row.append(el('b', p.view + ' · ' + p.body + ' lines · ' + p.proposals + ' suggestions. '), p.summary);
      if (p.watch) row.append(el('div', typeof p.watch === 'string' ? p.watch : JSON.stringify(p.watch)));
      get('pages').append(row);
    }
  };
  get('summary').hidden = get('tools').hidden = false;
  filter();
  count();
}

fetch('proposals.json')
  .then(response => response.json())
  .then(start)
  .catch(() => { get('scope').textContent = 'Could not load suggestions. Reload this page to try again.'; });
