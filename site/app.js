const state = { corpus: null, byLeaf: new Map(), currentPage: null, unit: 'page', edits: {}, suggestionDismissals: {}, submissions: {}, workspacesLoaded: new Set(), staleDraft: null, staleBaseline: null };
let reviewCursor = null; // A reading position, deliberately independent of DOM focus.
const REVIEW_VISITS_KEY = 'nippo-keyboard-review-visits-v1';
let reviewVisits = {};
try { reviewVisits = JSON.parse(sessionStorage.getItem(REVIEW_VISITS_KEY)) || {}; } catch (_) {}
function saveReviewVisits() {
  try { sessionStorage.setItem(REVIEW_VISITS_KEY, JSON.stringify(reviewVisits)); } catch (_) {}
}
function resetReviewVisits(page) {
  delete reviewVisits[page.page_id];
  saveReviewVisits();
}
function acknowledgeNoChangeReview(page) {
  if (!page?.processed || page.review_blocked || pageSubmission(page).status !== 'draft'
      || pageSubmission(page).reviewed_no_changes || Object.keys(pageEdits(page)).length) return;
  pageSubmission(page).reviewed_no_changes = true;
  persistSubmission(page, 'draft');
}
function recordReviewVisit(row) {
  const page = state.currentPage;
  if (!page || !row || page.review_blocked) return;
  const ids = page.zones.filter(zone => zone.kind === 'column').flatMap(zone => zone.lines.map(line => line.id));
  if (!ids.includes(row.dataset.line)) return;
  let record = reviewVisits[page.page_id];
  if (!record || record.version !== page.transcription_version) {
    record = reviewVisits[page.page_id] = {version: page.transcription_version, lines: []};
  }
  if (!record.lines.includes(row.dataset.line)) record.lines.push(row.dataset.line);
  saveReviewVisits();
  if (ids.length && ids.every(id => record.lines.includes(id))) acknowledgeNoChangeReview(page);
}
const OVERVIEW_POSITION_KEY = 'nippo-overview-position-v1';
const COLUMN_POSITIONS_KEY = 'nippo-column-positions-v1';
let overviewPosition = null;
let overviewDisplayed = false;
let columnPositions = {};
try { overviewPosition = JSON.parse(sessionStorage.getItem(OVERVIEW_POSITION_KEY)); } catch (_) { /* Storage may be unavailable. */ }
try {
  const saved = JSON.parse(sessionStorage.getItem(COLUMN_POSITIONS_KEY));
  if (saved && typeof saved === 'object' && !Array.isArray(saved)) columnPositions = saved;
} catch (_) { /* In-memory positions still work. */ }
if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
function pageKey(value) { return /^f?\d+$/.test(String(value)) ? Number(String(value).replace(/^f/, '')) : value; }
function adjacentPage(offset) {
  const index = state.corpus.pages.indexOf(state.currentPage);
  const page = state.corpus.pages[index + offset];
  if (page) showPage(page.leaf, state.unit);
}
const WORKSPACE_SCHEMA = 5;
let selectionMode = false;
const selectedLeaves = new Set();

function savedCorrectionCount(page) {
  const saved = state.edits[page.page_id] || storageJSON(editStorageKey(page))?.edits || {};
  return Object.keys(saved).length;
}

function savedReviewAcknowledgement(page) {
  const stored = storageJSON(submissionStorageKey(page));
  const submission = state.submissions[page.page_id] || stored;
  return Boolean(submission?.reviewed_no_changes && stored?.transcription_version === page.transcription_version);
}

function hasPendingSubmission(page) {
  return savedCorrectionCount(page) > 0 || savedReviewAcknowledgement(page);
}

function reconcileSavedWorkspaces(pages = state.corpus.pages) {
  const orphanedPages = [];
  for (const page of pages) {
    if (!page.processed) continue;
    const stored = storageJSON(editStorageKey(page));
    const submission = storageJSON(submissionStorageKey(page));
    if (submission?.reviewed_no_changes && submission.transcription_version !== page.transcription_version) {
      const updated = {...submission, transcription_version: page.transcription_version, status: 'draft', reviewed_no_changes: false};
      localStorage.setItem(submissionStorageKey(page), JSON.stringify(updated));
      if (state.submissions[page.page_id]) state.submissions[page.page_id] = {status: 'draft', reviewed_no_changes: false};
    }
    const saved = state.edits[page.page_id] || stored?.edits || stored;
    if (!saved || !Object.keys(saved).length) continue;
    const edits = structuredClone(saved);
    for (const edit of Object.values(edits)) {
      if (edit.message === undefined && edit.comment) edit.message = edit.comment;
      edit.note_before ??= '';
      edit.note_after ??= edit.note_before;
      edit.second_opinion = Boolean(edit.second_opinion || edit.second_opinion_manual);
      delete edit.comment;
      delete edit.second_opinion_manual;
    }
    const {reconciled, orphaned} = reconcileEdits(page, edits);
    // Keep the complete original workspace recoverable through the page dialog.
    if (Object.keys(orphaned).length) {
      orphanedPages.push(page);
      continue;
    }
    state.edits[page.page_id] = reconciled;
    state.suggestionDismissals[page.page_id] ??= new Set(stored?.dismissed_suggestions || []);
    state.submissions[page.page_id] ??= {status: submission?.status || 'draft', reviewed_no_changes: savedReviewAcknowledgement(page)};
    if (!Object.keys(reconciled).length || Object.values(reconciled).some(edit => edit.base_changed)) {
      state.submissions[page.page_id] = {status: 'draft'};
    }
    saveWorkspace(page);
    // Do not seed suggestions or load scans for pages merely traversed here.
  }
  for (const leaf of selectedLeaves) {
    const page = state.byLeaf.get(leaf);
    if (!page?.processed || page.review_blocked || !hasPendingSubmission(page)) selectedLeaves.delete(leaf);
  }
  return orphanedPages;
}

function renderBatchControls() {
  $('#selection-toggle').setAttribute('aria-pressed', String(selectionMode));
  $('#selection-toggle').textContent = selectionMode ? 'Cancel selection' : 'Select pages to submit';
  $('#selection-count').classList.toggle('hidden', !selectionMode);
  $('#selection-count').textContent = `${selectedLeaves.size} pages selected`;
  $('#submit-selected').classList.toggle('hidden', !selectionMode);
  $('#submit-selected').disabled = !selectedLeaves.size;
  $('#batch-confirmation').classList.add('hidden'); // Replaced by the persistent modal.
}
const previewImageCache = new Map();
const hdImageCache = new Map();
const hdFailures = new Map();
const PREVIEW_RETRY_DELAYS = [0, 1500, 4000];
const HD_DWELL_TIME = 1200;
const HD_MIN_START_INTERVAL = 0;
const HD_FAILURE_COOLDOWN = 5000;
let imageLoadGeneration = 0;
const hdManager = {candidate: null, inFlight: null, lastStartedAt: 0, timer: null};
const $ = selector => document.querySelector(selector);
const escapeHTML = value => String(value).replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));

function retainImage(cache, leaf, url, priority = 'low') {
  let entry = cache.get(leaf);
  if (entry) {
    if (priority === 'high') entry.image.fetchPriority = 'high';
    return entry;
  }
  const image = new Image();
  image.decoding = 'async';
  image.fetchPriority = priority;
  entry = {image, status: 'loading', ready: null};
  const ready = new Promise(resolve => {
    image.addEventListener('load', () => { entry.status = 'loaded'; resolve(true); }, {once: true});
    image.addEventListener('error', () => {
      entry.status = 'error';
      if (cache.get(leaf) === entry) cache.delete(leaf);
      resolve(false);
    }, {once: true});
  });
  entry.ready = ready;
  cache.set(leaf, entry);
  image.src = url;
  return entry;
}

function delay(milliseconds) {
  return new Promise(resolve => setTimeout(resolve, milliseconds));
}

function setScanStatus(message, retryAction = null) {
  document.querySelectorAll('.scan-status').forEach(node => { node.textContent = message; });
  document.querySelectorAll('.preview-retry').forEach(node => { node.classList.toggle('hidden', retryAction !== 'preview'); });
  document.querySelectorAll('.hd-retry').forEach(node => { node.classList.toggle('hidden', retryAction !== 'hd'); });
}

function displayPageImage(page, url) {
  if (state.currentPage?.leaf !== page.leaf) return;
  document.querySelectorAll('img[data-iiif-page]').forEach(image => {
    if (image.src !== url) image.src = url;
  });
}

function refreshPageImageUI(page) {
  if (state.currentPage?.leaf !== page.leaf) return;
  if (hdImageCache.get(page.leaf)?.status === 'loaded') {
    displayPageImage(page, page.iiif);
    setScanStatus('HD loaded from image mirror');
    return;
  }
  if (previewImageCache.get(page.leaf)?.status !== 'loaded') {
    setScanStatus('Loading preview from image mirror…');
    return;
  }
  displayPageImage(page, page.iiif_preview);
  if (hdManager.inFlight?.leaf === page.leaf) setScanStatus('Preview loaded · loading HD…');
  else if (hdManager.candidate?.page.leaf === page.leaf) setScanStatus('Preview loaded · HD queued');
  else if (hdFailures.has(page.leaf)) setScanStatus('Preview loaded · HD unavailable', 'hd');
  else setScanStatus('Preview loaded');
}

function clearHDCandidate() {
  hdManager.candidate = null;
  if (hdManager.timer !== null) clearTimeout(hdManager.timer);
  hdManager.timer = null;
}

function pumpHDManager() {
  if (hdManager.timer !== null) clearTimeout(hdManager.timer);
  hdManager.timer = null;
  const candidate = hdManager.candidate;
  if (!candidate) return;
  if (state.currentPage?.leaf !== candidate.page.leaf) {
    clearHDCandidate();
    return;
  }
  if (hdManager.inFlight) return;
  const failureUntil = hdFailures.get(candidate.page.leaf) || 0;
  const earliestStart = Math.max(candidate.earliestAt, hdManager.lastStartedAt + HD_MIN_START_INTERVAL, failureUntil);
  const wait = earliestStart - Date.now();
  if (wait > 0) {
    hdManager.timer = setTimeout(pumpHDManager, wait);
    refreshPageImageUI(candidate.page);
    return;
  }
  void startHDRequest(candidate.page);
}

async function startHDRequest(page) {
  if (state.currentPage?.leaf !== page.leaf || hdManager.inFlight) return;
  hdManager.candidate = null;
  hdManager.lastStartedAt = Date.now();
  const entry = retainImage(hdImageCache, page.leaf, page.iiif, 'high');
  hdManager.inFlight = {leaf: page.leaf, entry};
  refreshPageImageUI(page);
  const success = await entry.ready;
  hdManager.inFlight = null;
  if (success) hdFailures.delete(page.leaf);
  else hdFailures.set(page.leaf, Date.now() + HD_FAILURE_COOLDOWN);
  if (state.currentPage?.leaf === page.leaf) refreshPageImageUI(page);
  pumpHDManager();
}

function queueHD(page, dwell = true) {
  if (hdImageCache.get(page.leaf)?.status === 'loaded' || hdManager.inFlight?.leaf === page.leaf) {
    refreshPageImageUI(page);
    return;
  }
  if (hdManager.candidate?.page.leaf !== page.leaf) {
    clearHDCandidate();
    hdManager.candidate = {page, earliestAt: Date.now() + (dwell ? HD_DWELL_TIME : 0)};
  }
  refreshPageImageUI(page);
  pumpHDManager();
}

async function loadCurrentPreview(page, generation) {
  for (let attempt = 0; attempt < PREVIEW_RETRY_DELAYS.length; attempt++) {
    const retryDelay = PREVIEW_RETRY_DELAYS[attempt];
    if (retryDelay) {
      setScanStatus(`Retrying image preview (${attempt + 1}/${PREVIEW_RETRY_DELAYS.length})…`);
      await delay(retryDelay);
    }
    if (generation !== imageLoadGeneration || state.currentPage?.leaf !== page.leaf) return;
    const entry = retainImage(previewImageCache, page.leaf, page.iiif_preview, 'high');
    if (await entry.ready) {
      if (generation !== imageLoadGeneration || state.currentPage?.leaf !== page.leaf) return;
      refreshPageImageUI(page);
      queueHD(page);
      return;
    }
  }
  if (generation === imageLoadGeneration && state.currentPage?.leaf === page.leaf) {
    setScanStatus('Image preview unavailable', 'preview');
    toast('The image preview could not be loaded. Retry when ready.');
  }
}

function updatePageImages(leaf) {
  const generation = ++imageLoadGeneration;
  if (hdManager.candidate?.page.leaf !== leaf) clearHDCandidate();
  setScanStatus('Loading preview from image mirror…');
  void loadCurrentPreview(state.byLeaf.get(leaf), generation);
}

function toast(message) {
  const node = $('#toast');
  node.textContent = message;
  node.classList.remove('hidden');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => node.classList.add('hidden'), 1800);
}

function route() {
  const match = location.hash.match(/^#(f\d+|(?:bodleian|supp)-f\d{4}[rv])(?::(page|column-1|column-2|furniture))?$/);
  if (match && state.byLeaf.has(pageKey(match[1]))) {
    showPage(pageKey(match[1]), match[2] || 'page', false);
    restorePageReadingPosition();
  }
  else showOverview(false);
}

function overviewVisibleTop() {
  const topbar = document.querySelector('.topbar').getBoundingClientRect().bottom;
  const controls = document.querySelector('#overview .overview-controls').getBoundingClientRect().bottom;
  return Math.max(topbar, controls) + 8;
}

function saveOverviewPosition() {
  if ($('#overview').classList.contains('hidden')) return;
  const top = overviewVisibleTop();
  const anchor = [...document.querySelectorAll('#page-grid .page-card')]
    .find(card => { const rect = card.getBoundingClientRect(); return rect.bottom > top && rect.top < window.innerHeight; });
  overviewPosition = {
    leaf: anchor?.dataset.leaf || null,
    offset: anchor ? anchor.getBoundingClientRect().top - top : 0,
    scrollY: window.scrollY,
  };
  try { sessionStorage.setItem(OVERVIEW_POSITION_KEY, JSON.stringify(overviewPosition)); } catch (_) { /* In-memory restoration still works. */ }
}

function restoreOverviewPosition(targetLeaf = null) {
  const saved = targetLeaf === null ? overviewPosition : {leaf: String(targetLeaf), offset: 0, scrollY: 0};
  requestAnimationFrame(() => {
    if ($('#overview').classList.contains('hidden')) return;
    const target = targetLeaf !== null && [...document.querySelectorAll('#page-grid .page-card')]
      .find(card => card.dataset.leaf === saved.leaf);
    if (target) target.scrollIntoView({block: 'start', behavior: 'instant'});
    else window.scrollTo({top: saved?.scrollY || 0, behavior: 'instant'});
    requestAnimationFrame(() => {
      if ($('#overview').classList.contains('hidden')) return;
      const anchor = saved?.leaf && [...document.querySelectorAll('#page-grid .page-card')]
        .find(card => card.dataset.leaf === saved.leaf);
      if (anchor) {
        const destination = window.scrollY + anchor.getBoundingClientRect().top - overviewVisibleTop() - saved.offset;
        window.scrollTo({top: Math.max(0, destination), behavior: 'instant'});
        if (targetLeaf !== null) {
          anchor.classList.add('overview-target');
          setTimeout(() => anchor.classList.remove('overview-target'), 1800);
          saveOverviewPosition();
        }
      }
    });
  });
}

function revealOverviewPage(page) {
  const visible = [...document.querySelectorAll('#page-grid .page-card')]
    .some(card => card.dataset.leaf === String(page.leaf));
  if (!visible) {
    $('#filter').value = 'all';
    renderGrid();
  }
  restoreOverviewPosition(page.leaf);
}

function showsSubmitted(page, hasWork = hasPendingSubmission(page)) {
  const submission = state.submissions[page.page_id] || storageJSON(submissionStorageKey(page));
  return submission?.status === 'submitted' && (hasWork ||
    (Number.isInteger(submission.no_change_issue_count)
      && (page.corrections.issues_applied || 0) <= submission.no_change_issue_count));
}

function jumpToFirstUnreviewedPage() {
  const page = [...state.corpus.pages].sort((a, b) => a.reading_order - b.reading_order)
    .find(page => page.processed && (page.ai_checked || page.commentary_review)
      && !page.corrections.issues_applied && !page.review_blocked
      && !page.structural_review_required && !page.pending_questions?.length
      && !showsSubmitted(page));
  if (!page) return toast('No available AI-reviewed pages without submitted or applied Issues.');
  $('#sort').value = 'page';
  renderGrid();
  revealOverviewPage(page);
}

function showOverview(update = true) {
  const departedPage = state.currentPage;
  savePageReadingPosition();
  clearReviewCursor();
  window.NippoPageTimer?.select(null);
  imageLoadGeneration++;
  clearHDCandidate();
  state.currentPage = null;
  $('#overview').classList.remove('hidden');
  $('#page-view').classList.add('hidden');
  $('#page-nav').classList.add('hidden');
  $('#submit-bar').classList.add('hidden');
  if (update) history.pushState(null, '', '#overview');
  renderGrid();
  overviewDisplayed = true;
  if (departedPage) revealOverviewPage(departedPage);
  else restoreOverviewPosition();
}

function issueCountLabel(page) {
  const issues = page.corrections.issues_applied || 0;
  return issues ? `${issues} issue${issues === 1 ? '' : 's'} applied` : 'No issues applied';
}

function reviewStageLabel(page) {
  if (!page.processed) return 'Scan only';
  if (page.commentary_review) return 'AI reviewed with commentary';
  return page.ai_checked ? 'AI checked' : 'Machine draft';
}

function shortBaselineDate(page) {
  if (!page.baseline_updated_at) return '';
  return new Intl.DateTimeFormat(undefined, {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'}).format(new Date(page.baseline_updated_at));
}

function renderReviewStatus(page) {
  const stale = state.staleBaseline?.pageId === page.page_id;
  const summary = stale
    ? `${page.view} · Baseline changed`
    : [page.view, reviewStageLabel(page), shortBaselineDate(page), issueCountLabel(page)].filter(Boolean).join(' · ');
  const fullDate = page.baseline_updated_at ? new Date(page.baseline_updated_at).toLocaleString() : 'Not available';
  const commit = page.baseline_commit || state.corpus.commit;
  const commitLink = commit ? `https://github.com/${state.corpus.repository}/commit/${commit}` : null;
  const changedLines = page.corrections.distinct_lines || 0;
  $('#page-badges').innerHTML = `<details class="review-status ${stale ? 'stale' : ''}"><summary>${escapeHTML(summary)}</summary><div class="review-status-details"><dl><div><dt>Review stage</dt><dd>${escapeHTML(reviewStageLabel(page))}</dd></div><div><dt>Baseline updated</dt><dd>${escapeHTML(fullDate)}</dd></div><div><dt>Baseline commit</dt><dd>${commitLink ? `<a href="${commitLink}" target="_blank" rel="noreferrer"><code>${escapeHTML(commit.slice(0, 7))}</code></a>` : 'Not available'}</dd></div><div><dt>Human corrections</dt><dd>${escapeHTML(issueCountLabel(page))} · ${changedLines} corrected line${changedLines === 1 ? '' : 's'}</dd></div></dl>${stale ? '<p>A newer transcription for this page is available. Reload to rebase locally saved edits onto it.</p><button type="button" data-action="reload-baseline">Reload current baseline</button>' : ''}</div></details>`;
}

async function checkCorpusFreshness() {
  if (!state.corpus || !state.currentPage) return true;
  try {
    const response = await fetch(`corpus.json?fresh=${Date.now()}`, {cache: 'no-store'});
    if (!response.ok) return true;
    const latest = await response.json();
    if (latest.commit === state.corpus.commit) return true;
    const latestPage = latest.pages.find(page => page.page_id === state.currentPage.page_id);
    if (latestPage?.review_blocked) {
      state.currentPage.review_blocked = true;
      return false;
    }
    if (latestPage?.transcription_version !== state.currentPage.transcription_version) {
      state.staleBaseline = {pageId: state.currentPage.page_id, commit: latest.commit};
      renderReviewStatus(state.currentPage);
      return false;
    }
    state.currentPage.corrections = latestPage?.corrections || state.currentPage.corrections;
    state.staleBaseline = null;
    renderReviewStatus(state.currentPage);
    return true;
  } catch (_) {
    return true;
  }
}

function pageStateLabel(page) {
  if (page.review_blocked) return 'Review problem · read-only';
  if (page.data_state === 'machine_provisional') {
    return page.structural_review_required ? 'OCR provisional · structural review' : 'OCR provisional';
  }
  if (page.data_state === 'canonical_level1' || page.processed) return reviewStageLabel(page);
  return 'Unprocessed';
}

function pageStateClass(page) {
  if (page.review_blocked) return 'review-blocked';
  if (page.data_state === 'machine_provisional') return 'provisional';
  if (page.data_state === 'canonical_level1' || page.processed) return 'good';
  return '';
}

function renderGrid() {
  reconcileSavedWorkspaces();
  renderBatchControls();
  const filter = $('#filter').value;
  const sort = $('#sort').value;
  let pages = state.corpus.pages.filter(page => filter === 'all'
    || (filter === 'appendix' && page.appendix)
    || (filter === 'processed' && page.processed)
    || (filter === 'canonical' && page.data_state === 'canonical_level1')
    || (filter === 'provisional' && page.data_state === 'machine_provisional')
    || (filter === 'quarantine' && page.structural_review_required)
    || (filter === 'unprocessed' && !page.processed)
    || (filter === 'corrected' && page.corrections.issues_applied));
  if (sort === 'recent') pages.sort((a, b) => String(b.corrections.last_applied || '').localeCompare(String(a.corrections.last_applied || '')) || a.reading_order - b.reading_order);
  $('#page-grid').innerHTML = pages.map(page => `<button class="page-card ${pageStateClass(page)}" type="button" data-leaf="${page.leaf}"><img loading="lazy" src="${page.thumbnail}" alt="Thumbnail of ${page.view}"><span class="card-copy"><span class="card-title">${page.view}${page.corrections.issues_applied ? `<span class="mini-badge">${page.corrections.issues_applied} issue${page.corrections.issues_applied === 1 ? '' : 's'}</span>` : ''}</span><span class="card-state">${pageStateLabel(page)}${page.corrections.distinct_lines ? ` · ${page.corrections.distinct_lines} lines corrected` : ''}</span></span></button>`).join('');
  const first = sort === 'page' && pages.find(p => p.appendix);
  if (first) {
    const heading = document.createElement('h2');
    heading.textContent = 'Supplement · 1604';
    heading.style.gridColumn = '1 / -1';
    document.querySelector(`#page-grid [data-leaf="${first.leaf}"]`).before(heading);
  }
  decorateSelectionCards();
}

function decorateSelectionCards() {
  for (const card of document.querySelectorAll('#page-grid [data-leaf]')) {
    const page = state.byLeaf.get(pageKey(card.dataset.leaf));
    const count = savedCorrectionCount(page);
    const reviewed = savedReviewAcknowledgement(page);
    if (page.alignment_coverage) {
      const {usable, total} = page.alignment_coverage;
      card.querySelector('.card-copy').insertAdjacentHTML('beforeend', `<span class="mini-badge alignment-badge">Aligned text${usable < total ? ` · ${usable}/${total}` : ''}</span>`);
    }
    card.classList.toggle('has-local-changes', count > 0 || reviewed);
    if (selectionMode) {
      card.disabled = !page.processed || page.review_blocked || !hasPendingSubmission(page);
      card.setAttribute('aria-pressed', String(selectedLeaves.has(page.leaf)));
      card.classList.toggle('selected', selectedLeaves.has(page.leaf));
    }
    const submitted = showsSubmitted(page, count > 0 || reviewed);
    if (count || reviewed) {
      const label = count ? `${count} local change${count === 1 ? '' : 's'}` : 'Reviewed · no changes';
      card.querySelector('.card-copy').insertAdjacentHTML('beforeend', `<span class="card-state local-changes-label">● ${label}${submitted ? ' · Submitted' : ''}</span>`);
    } else if (submitted) {
      card.querySelector('.card-copy').insertAdjacentHTML('beforeend', '<span class="card-state">Submitted · no changes</span>');
    }
  }
}

function storageJSON(key) {
  try { return JSON.parse(localStorage.getItem(key)); }
  catch (_) { return null; }
}

function editStorageKey(page) { return `nippo-edits:${page.page_id}`; }
function submissionStorageKey(page) { return `nippo-submission:${page.page_id}`; }

function saveWorkspace(page) {
  for (const edit of Object.values(state.edits[page.page_id] || {})) normalizeSavedTildeMarkers(edit);
  localStorage.setItem(editStorageKey(page), JSON.stringify({schema: WORKSPACE_SCHEMA, transcription_version: page.transcription_version, edits: state.edits[page.page_id], dismissed_suggestions: [...(state.suggestionDismissals[page.page_id] || [])]}));
  localStorage.setItem(submissionStorageKey(page), JSON.stringify({schema: WORKSPACE_SCHEMA, transcription_version: page.transcription_version, ...state.submissions[page.page_id]}));
}

function suggestionDismissalKey(line, kind) {
  return `${line.id}:${kind}:${line.transcription_version}`;
}

function dismissMachineSuggestion(page, line, kind) {
  if (!kind) return;
  state.suggestionDismissals[page.page_id].add(suggestionDismissalKey(line, kind));
}

function seedMachineSuggestions(page) {
  const edits = state.edits[page.page_id];
  const dismissed = state.suggestionDismissals[page.page_id];
  for (const line of page.zones.flatMap(zone => zone.lines)) {
    if (edits[line.id]) continue;
    for (const kind of line.machine_suggestions || []) {
      if (dismissed.has(suggestionDismissalKey(line, kind))) continue;
      if (kind === 'ocr_terminal_hyphen' && line.text.endsWith('-')) {
        edits[line.id] = {
          before: line.text,
          after: line.text.slice(0, -1),
          note_before: line.note || '',
          note_after: line.note || '',
          message: '',
          base_line_version: line.transcription_version,
          machine_suggestion: kind,
        };
      }
    }
  }
}

function staleDraftPayload(stale) {
  const changes = Object.entries(stale.edits).map(([line, edit]) => ({line, before: edit.before, after: edit.after, note_before: edit.note_before || '', note_after: edit.note_after || '', ...(edit.second_opinion ? {second_opinion: true} : {}), ...(edit.message || edit.comment ? {message: edit.message || edit.comment} : {})}));
  return JSON.stringify({schema: 3, page: stale.page.view, base_transcription_version: stale.version, changes}, null, 2);
}

function showStaleDraftWarning() {
  if (!state.staleDraft || state.staleDraft.page !== state.currentPage) return;
  $('#stale-draft-page').textContent = state.staleDraft.page.view;
  const count = Object.keys(state.staleDraft.edits).length;
  $('#stale-draft-count').textContent = `${count} saved correction${count === 1 ? '' : 's'}`;
  const dialog = $('#stale-draft-dialog');
  if (!dialog.open) dialog.showModal();
}

function pageLineMap(page) {
  return new Map(page.zones.flatMap(zone => zone.lines).map(line => [line.id, line]));
}

function resolveTildeMarkers(value) {
  return value.replace(/\*([\p{L}\p{M}]+)|([\p{L}\p{M}]+)\*/gu, (match, prefix, suffix, offset, source) => {
    if (source[offset - 1] === '*' || source[offset + match.length] === '*') return match;
    const units = (prefix || suffix).normalize('NFD').match(/\p{L}\p{M}*/gu) || [];
    const carriers = units.map((unit, index) => unit.includes('\u0303') ? index : -1).filter(index => index >= 0);
    if (carriers.length !== 1) return match;
    const marked = carriers[0];
    const vowel = index => index >= 0 && index < units.length && /^[aeiou]/i.test(units[index]);
    if (!vowel(marked)) return match;
    let left = marked, right = marked + 1;
    while (vowel(left - 1)) left--;
    while (vowel(right)) right++;
    if (right - left !== 2) return match;
    const destination = marked === left ? left + 1 : left;
    units[marked] = units[marked].replace('\u0303', '');
    units[destination] += '\u0303';
    return units.join('').normalize('NFC');
  });
}

function normalizeSavedTildeMarkers(edit) {
  const resolved = resolveTildeMarkers(edit.after);
  if (resolved !== edit.after) {
    edit.after = resolved;
    delete edit.nasal_restorations; // Character offsets may have changed.
  }
}

function parseTypefaceNotation(value) {
  let text = '';
  let open = null;
  const romanRanges = [];
  const italicRanges = [];
  for (let index = 0; index < value.length; index++) {
    const character = value[index];
    if (character === '[' || character === '{') {
      if (open !== null) return {valid: false, error: 'Typeface spans cannot be nested or overlap.'};
      open = {delimiter: character, start: text.length};
    } else if (character === ']' || character === '}') {
      if (open === null) return {valid: false, error: 'A typeface span has an unmatched closing delimiter.'};
      if ((open.delimiter === '[' && character !== ']') || (open.delimiter === '{' && character !== '}')) {
        return {valid: false, error: 'A typeface span has mismatched delimiters.'};
      }
      if (open.start === text.length) return {valid: false, error: 'A typeface span cannot be empty.'};
      (open.delimiter === '[' ? romanRanges : italicRanges).push([open.start, text.length]);
      open = null;
    } else {
      text += character;
    }
  }
  if (open !== null) return {valid: false, error: 'A typeface span has no closing delimiter.'};
  return {valid: true, text, romanRanges, italicRanges};
}

function rangeContains(ranges, index) {
  return ranges.some(([start, end]) => start <= index && index < end);
}

function proposalMatchesLine(line, annotatedText) {
  const proposal = parseTypefaceNotation(annotatedText);
  if (!proposal.valid || proposal.text !== line.text) return false;
  const typefaces = line.runs.flatMap(run => Array(run.text.length).fill(run.typeface));
  const matches = (ranges, expected) => ranges.every(([start, end]) => {
    for (let index = start; index < end; index++) if (typefaces[index] !== expected) return false;
    return true;
  });
  return matches(proposal.romanRanges, 'roman') && matches(proposal.italicRanges, 'italic');
}

function reconcileEdits(page, edits) {
  const lines = pageLineMap(page);
  const reconciled = {};
  const orphaned = {};
  for (const [lineId, original] of Object.entries(edits)) {
    const edit = {...original};
    normalizeSavedTildeMarkers(edit);
    const line = lines.get(lineId);
    if (!line) {
      orphaned[lineId] = edit;
      continue;
    }
    const lineChanged = edit.base_line_version
      ? edit.base_line_version !== line.transcription_version
      : edit.before !== line.text;
    const currentNote = line.note || '';
    const pendingNote = edit.note_after !== undefined
      && edit.note_after !== (edit.note_before || '')
      && edit.note_after !== currentNote;
    const pendingAnnotation = pendingNote || edit.message || edit.comment || edit.second_opinion;
    // Also clean up records retained by an earlier reconciliation version.
    if (proposalMatchesLine(line, edit.after) && !pendingAnnotation) continue;
    if (!lineChanged) {
      reconciled[lineId] = {...edit, base_line_version: line.transcription_version};
      continue;
    }
    const rebasedEdit = {...edit};
    delete rebasedEdit.nasal_restorations;
    // Stored notes are also baseline snapshots, not necessarily local edits.
    rebasedEdit.note_before = currentNote;
    rebasedEdit.note_after = pendingNote ? edit.note_after : currentNote;
    delete rebasedEdit.comment_review_needed;
    const reviewFlags = {
      base_line_version: line.transcription_version,
      base_changed: true,
      ...(pendingAnnotation ? {comment_review_needed: true} : {}),
    };
    if (proposalMatchesLine(line, edit.after)) {
      if (pendingAnnotation) reconciled[lineId] = {...rebasedEdit, before: line.text, after: line.text, ...reviewFlags};
      continue;
    }
    const proposal = parseTypefaceNotation(edit.after);
    if (proposal.valid && edit.before === proposal.text && proposal.romanRanges.length === 0 && proposal.italicRanges.length === 0) {
      if (pendingAnnotation) reconciled[lineId] = {...rebasedEdit, before: line.text, after: line.text, ...reviewFlags};
      continue;
    }
    reconciled[lineId] = {...rebasedEdit, before: line.text, ...reviewFlags};
  }
  return {reconciled, orphaned};
}

function loadPageWorkspace(page) {
  if (state.workspacesLoaded.has(page.page_id)) return;
  const storedEdits = storageJSON(editStorageKey(page));
  const storedSubmission = storageJSON(submissionStorageKey(page));
  const isEnvelope = storedEdits?.schema >= 2 && storedEdits.edits && typeof storedEdits.edits === 'object';
  const edits = isEnvelope ? storedEdits.edits : (storedEdits && typeof storedEdits === 'object' ? storedEdits : {});
  const hadTildeMarkers = Object.values(edits).some(edit => edit.after.includes('*'));
  for (const edit of Object.values(edits)) {
    normalizeSavedTildeMarkers(edit);
    if (edit.message === undefined && edit.comment) edit.message = edit.comment;
    if (edit.note_before === undefined) edit.note_before = '';
    if (edit.note_after === undefined) edit.note_after = edit.note_before;
    delete edit.comment;
    edit.second_opinion = Boolean(edit.second_opinion || edit.second_opinion_manual);
    delete edit.second_opinion_manual;
  }
  const status = storedSubmission?.status || 'draft';
  const storedVersion = isEnvelope ? storedEdits.transcription_version : page.transcription_version;
  const versionChanged = Boolean(storedVersion && page.transcription_version && storedVersion !== page.transcription_version);
  state.edits[page.page_id] = edits;
  state.suggestionDismissals[page.page_id] = new Set(
    isEnvelope && Array.isArray(storedEdits.dismissed_suggestions)
      ? storedEdits.dismissed_suggestions
      : []
  );
  const reviewedNoChanges = Boolean(storedSubmission?.reviewed_no_changes && storedSubmission.transcription_version === page.transcription_version);
  state.submissions[page.page_id] = {
    status: storedSubmission?.reviewed_no_changes && !reviewedNoChanges ? 'draft' : status,
    reviewed_no_changes: reviewedNoChanges,
    no_change_issue_count: storedSubmission?.no_change_issue_count,
  };
  state.workspacesLoaded.add(page.page_id);
  const currentLines = pageLineMap(page);
  const hasIncorporatedText = Object.entries(edits).some(([id, edit]) => {
    const line = currentLines.get(id);
    return line && proposalMatchesLine(line, edit.after);
  });
  if (versionChanged || hasIncorporatedText || hadTildeMarkers) {
    const {reconciled, orphaned} = reconcileEdits(page, edits);
    state.edits[page.page_id] = reconciled;
    const hasRebasedEdits = Object.values(reconciled).some(edit => edit.base_changed);
    if (hasRebasedEdits || Object.keys(orphaned).length || Object.keys(reconciled).length === 0) {
      state.submissions[page.page_id] = {status: 'draft', reviewed_no_changes: false};
    }
    if (Object.keys(orphaned).length) {
      seedMachineSuggestions(page);
      state.staleDraft = {page, version: storedVersion, edits: orphaned};
      queueMicrotask(showStaleDraftWarning);
      return;
    }
    seedMachineSuggestions(page);
    saveWorkspace(page);
    return;
  }
  const lines = pageLineMap(page);
  for (const [lineId, edit] of Object.entries(edits)) {
    const line = lines.get(lineId);
    if (line && !edit.base_line_version && edit.before === line.text) edit.base_line_version = line.transcription_version;
  }
  seedMachineSuggestions(page);
  if (!isEnvelope || storedEdits.schema !== WORKSPACE_SCHEMA || storedSubmission?.schema !== WORKSPACE_SCHEMA || storedSubmission?.reviewed_no_changes !== reviewedNoChanges) saveWorkspace(page);
}

function pageEdits(page) {
  loadPageWorkspace(page);
  return state.edits[page.page_id];
}

function pageSubmission(page) {
  loadPageWorkspace(page);
  return state.submissions[page.page_id];
}

function persistSubmission(page, status, noChangeIssueCount = pageSubmission(page).no_change_issue_count) {
  if (status === 'submitted') {
    resetReviewVisits(page);
    window.NippoPageTimer?.reset(page.page_id);
    const key = `nippo-submission-messages:${page.page_id}`;
    clearSubmittedMessages(pageEdits(page), storageJSON(key) || {});
    localStorage.removeItem(key);
    const {reconciled, orphaned} = reconcileEdits(page, pageEdits(page));
    state.edits[page.page_id] = {...reconciled, ...orphaned};
  }
  state.submissions[page.page_id] = {
    status,
    reviewed_no_changes: status === 'submitted' ? false : Boolean(pageSubmission(page).reviewed_no_changes),
    no_change_issue_count: status === 'draft' ? undefined : noChangeIssueCount,
  };
  saveWorkspace(page);
  updateSubmitBar();
}

function persistEdits(page, preserveSubmission = false) {
  if (!preserveSubmission && pageSubmission(page).status !== 'draft') persistSubmission(page, 'draft');
  saveWorkspace(page);
  updateSubmitBar();
}

function updateSubmitBar() {
  if (!state.currentPage) return;
  const count = Object.keys(pageEdits(state.currentPage)).length;
  const status = pageSubmission(state.currentPage).status;
  const reviewed = pageSubmission(state.currentPage).reviewed_no_changes;
  $('#undo-review').classList.toggle('hidden', count !== 0 || !reviewed || status !== 'draft');
  $('#discard-all').classList.toggle('hidden', count === 0);
  $('#submit-bar').classList.toggle('hidden', count === 0 && !reviewed && status === 'draft');
  $('#submit-no-changes').classList.toggle('hidden', count !== 0 || reviewed || status !== 'draft' || !state.currentPage.processed || state.currentPage.review_blocked);
  $('#change-count').textContent = count ? `${count} proposed line correction${count === 1 ? '' : 's'}` : 'Reviewed · no changes proposed';
  $('#discard-all').textContent = count ? 'Discard changes' : 'Clear review mark';
  if (!count && status !== 'draft') $('#submit-bar').classList.remove('hidden');
  if (status !== 'draft') $('#submit-no-changes').classList.add('hidden');
  $('#submit-question').classList.add('hidden');
  $('#submitted-label').classList.toggle('hidden', status !== 'submitted');
  $('#submit-not-yet').classList.add('hidden');
  $('#mark-submitted').classList.add('hidden');
  $('#submit-again').classList.toggle('hidden', status !== 'submitted');
  $('#submit').classList.toggle('hidden', status !== 'draft' || (count === 0 && !reviewed));
  $('#submit').textContent = count ? 'Submit page corrections' : 'Submit reviewed page';
  updateRebaseNotice();
}

function updateRebaseNotice() {
  if (!state.currentPage) return;
  const edits = Object.values(pageEdits(state.currentPage));
  const changed = edits.filter(edit => edit.base_changed).length;
  const comments = edits.filter(edit => edit.comment_review_needed).length;
  $('#rebase-notice').classList.toggle('hidden', changed === 0);
  if (!changed) return;
  let message = `The source data changed for ${changed} edited line${changed === 1 ? '' : 's'}. The saved corrections now use the current transcription as their base.`;
  if (comments) message += ` ${comments} attached comment${comments === 1 ? '' : 's'} may refer to the earlier transcription.`;
  $('#rebase-notice-text').textContent = message;
}

function showPage(leaf, unit = 'page', update = true) {
  const page = state.byLeaf.get(leaf);
  if (!page) return;
  if (page.appendix && unit === 'column-2' && !zonesFor(page, unit).length) unit = 'column-1';
  if (state.currentPage && (state.currentPage !== page || state.unit !== unit)) savePageReadingPosition();
  if (overviewDisplayed && !state.currentPage) saveOverviewPosition();
  overviewDisplayed = false;
  if (reviewCursor && (reviewCursor.pageId !== page.page_id || reviewCursor.unit !== unit)) clearReviewCursor();
  window.NippoPageTimer?.select(page.page_id);
  loadPageWorkspace(page);
  state.currentPage = page;
  state.unit = page.processed ? unit : 'page';
  updatePageImages(leaf);
  $('#overview').classList.add('hidden');
  $('#page-view').classList.remove('hidden');
  $('#page-nav').classList.remove('hidden');
  $('#leaf-input').value = page.view;
  $('#previous').disabled = page === state.corpus.pages[0];
  $('#next').disabled = page === state.corpus.pages.at(-1);
  $('#page-kicker').textContent = page.printed_page ? `Printed page ${page.printed_page}` : 'Gallica leaf';
  $('#page-title').textContent = `${page.view} · ${({'page':'Full page','column-1':'Column 1','column-2':'Column 2','furniture':'Page furniture'})[state.unit]}`;
  $('#page-meta').textContent = page.data_state === 'machine_provisional'
    ? `${page.page_id} · machine-provisional OCR · physical lineation not yet checked`
    : page.processed ? `${page.page_id} · Level 1 ${page.status.replaceAll('_', ' ')}` : `${page.page_id} · transcription not yet processed`;
  if (page.supplemental) $('#page-meta').textContent += ` · Supplement for missing Paris leaves · ${page.source_credit}`;
  if (page.appendix) {
    $('#page-kicker').textContent = `Supplement · 1604 · ${page.canvas_label}`;
    $('#page-meta').textContent += ` · ${page.source_credit}`;
  }
  renderReviewStatus(page);
  document.querySelector('#pending-review-notice')?.remove();
  if (page.pending_questions?.length) {
    const warning = document.createElement('section');
    warning.id = 'pending-review-notice';
    warning.className = 'pending-review-notice';
    const title = document.createElement('strong');
    title.textContent = page.review_blocked ? 'Review problem — read-only until resolved' : 'Pending second opinions (submitted text applied)';
    warning.append(title);
    for (const question of page.pending_questions) {
      const detail = document.createElement('details');
      const summary = document.createElement('summary');
      summary.textContent = question.id;
      const content = document.createElement('pre');
      content.textContent = JSON.stringify(question.request || question.reports, null, 2);
      detail.append(summary, content); warning.append(detail);
    }
    $('#page-meta').after(warning);
  }
  const notice = $('#provisional-notice');
  const unreviewedSupplement = (page.supplemental || page.appendix) && !page.ai_checked;
  notice.classList.toggle('hidden', page.data_state !== 'machine_provisional' && !unreviewedSupplement);
  if (unreviewedSupplement) {
    notice.textContent = 'Bodleian supplement · OCR only. AI review has not been performed. Text, typefaces, line crops and furniture classification are provisional; normal corrections can be submitted.';
  }
  if (page.data_state === 'machine_provisional') {
    const detail = page.structural_review_required
      ? ` This page is structurally quarantined: ${(page.provisional_reasons || []).map(reason => escapeHTML(reason)).join('; ') || 'its line structure needs direct review'}.`
      : ' Its rows, crops, typefaces, and text still require direct comparison with the scan.';
    notice.innerHTML = `<strong>Machine-provisional candidate.</strong> This is editable review material, not canonical Level 1 data.${detail}`;
  }
  [...document.querySelectorAll('#view-tabs button')].forEach(button => { button.classList.toggle('active', button.dataset.unit === state.unit); button.disabled = !page.processed && button.dataset.unit !== 'page'; });
  renderPageContent();
  updateSubmitBar();
  showStaleDraftWarning();
  if (update) history.pushState(null, '', `#${page.view}:${state.unit}`);
}

const displacedGapHTML = '<span aria-hidden="true" style="display:inline-block;width:.35em"></span>';

function displacedGapBefore(run, previous) {
  return previous && run.placement === 'far-right'
    && (previous.placement !== 'far-right' || previous.text.endsWith('.'))
    && !/\s$/.test(previous.text) && !/^\s/.test(run.text);
}

function renderRuns(runs) {
  return runs.map((run, index) => {
    const text = escapeHTML(run.text);
    const gap = displacedGapBefore(run, runs[index - 1]) ? displacedGapHTML : '';
    if (run.typeface === 'italic') return `${gap}<em>${text}</em>`;
    if (run.typeface === 'display') return `${gap}<strong>${text}</strong>`;
    return gap + text;
  }).join('');
}

function kanaGuideHTML(line) {
  if (line.reading_hint_status === 'not_applicable') return '';
  const hint = line.reading_hint || 'Automatic reading unavailable';
  return `<div class="kana-guide ${line.reading_hint ? '' : 'unavailable'}" aria-label="Automatic kana guide"><span>Automatic reading</span>${escapeHTML(hint)}</div>`;
}

function zonesFor(page, unit) {
  if (unit === 'page') return page.zones;
  if (unit === 'column-1' || unit === 'column-2') {
    return page.zones.filter(zone => zone.id.includes(unit));
  }
  return page.zones.filter(zone => zone.kind !== 'column');
}

function columnSequence() {
  return state.corpus.pages.flatMap(page => ['column-1', 'column-2']
    .filter(unit => page.processed && zonesFor(page, unit).some(zone => zone.kind === 'column' && zone.lines.length))
    .map(unit => ({leaf: page.leaf, unit})));
}

function columnNavigationHTML(extraClass = '') {
  const sequence = columnSequence();
  const index = sequence.findIndex(item => item.leaf === state.currentPage.leaf && item.unit === state.unit);
  if (index < 0) return '';
  const previous = sequence[index - 1];
  const next = sequence[index + 1];
  const target = item => item ? `data-column-leaf="${item.leaf}" data-column-unit="${item.unit}"` : 'disabled';
  return `<nav class="column-nav ${extraClass}" aria-label="Column review navigation"><button type="button" ${target(previous)}>← Previous column</button><span>Column ${index + 1} of ${sequence.length}</span><button type="button" ${target(next)}>Next column →</button></nav>`;
}

function updateColumnNavigation() {
  const top = $('#column-nav-top');
  const visible = state.currentPage?.processed && ['column-1', 'column-2'].includes(state.unit);
  top.classList.toggle('hidden', !visible);
  top.innerHTML = visible ? columnNavigationHTML('column-nav-inline').replace(/^<nav[^>]*>|<\/nav>$/g, '') : '';
}

function entryPlainText(page, startId, edits = {}) {
  const lines = page.zones.filter(zone => zone.kind === 'column').flatMap(zone => zone.lines);
  const start = lines.findIndex(line => line.id === startId);
  if (start < 0 || lines[start].indent) return '';
  const textFor = line => {
    const after = edits[line.id]?.after;
    return typeof after === 'string' ? NippoQuickEdit.parse(after).text ?? line.text : line.text;
  };
  const entry = [textFor(lines[start])];
  for (let index = start + 1; index < lines.length && lines[index].indent; index++) {
    entry.push(textFor(lines[index]));
  }
  return entry.join('\n');
}

function copyEntryButton(line) {
  return line.indent ? '' : `<button class="copy-entry" type="button" data-copy-entry="${escapeHTML(line.id)}">Copy entry</button>`;
}

function continuousHTML(page, unit) {
  if (!page.processed) return '<div class="empty"><div><strong>Not yet processed</strong><p>The source scan is available now; transcription will appear here when produced.</p></div></div>';
  return zonesFor(page, unit).map(zone => `<section><h3>${escapeHTML(zone.label)}</h3>${zone.lines.map(line => `<div class="continuous-line indent-${line.indent}"><span class="line-reference"><code class="line-id">${escapeHTML(line.id)}</code><button class="copy-line-reference" type="button" data-copy-line-reference="${escapeHTML(`${page.view}/${line.id}`)}" title="Copy ${escapeHTML(`${page.view}/${line.id}`)}" aria-label="Copy full line reference">⧉</button>${zone.kind === 'column' ? copyEntryButton(line) : ''}</span><span>${renderRuns(line.runs)}</span></div>`).join('')}</section>`).join('');
}

function scanPane(page) {
  return `<section class="scan-pane"><div class="pane-toolbar"><strong>Source scan</strong><span class="push scan-status">Loading preview…</span><button class="preview-retry hidden" type="button" data-action="retry-preview">Retry preview</button><button class="hd-retry hidden" type="button" data-action="retry-hd">Retry HD</button><span><span>${escapeHTML(page.source_credit || "Source gallica.bnf.fr / BnF")}</span></span><a href="${page.gallica}" target="_blank" rel="noreferrer">Open original</a></div><div class="scan-frame"><img data-iiif-page alt=""></div></section>`;
}

function lineImageStatus(page) {
  return `<div class="line-image-status"><span class="scan-status">Loading preview from image mirror…</span><button class="preview-retry hidden" type="button" data-action="retry-preview">Retry preview</button><button class="hd-retry hidden" type="button" data-action="retry-hd">Retry HD</button><span class="push"><span>${escapeHTML(page.source_credit || "Source gallica.bnf.fr / BnF")}</span></span><a href="${page.gallica}" target="_blank" rel="noreferrer">Open original</a></div>`;
}

function renderPageContent() {
  const page = state.currentPage;
  if (page.processed && ['column-1', 'column-2'].includes(state.unit)) {
    const lines = zonesFor(page, state.unit).filter(item => item.kind === 'column').flatMap(item => item.lines);
    $('#page-content').innerHTML = `<div class="line-list">${lineImageStatus(page)}${lines.map(line => lineHTML(page, line)).join('')}${columnNavigationHTML('column-nav-bottom')}</div>`;
  } else {
    $('#page-content').innerHTML = `<div class="page-comparison">${scanPane(page)}<section class="text-pane"><div class="pane-toolbar"><strong>${pageStateLabel(page)}</strong>${page.source ? `<a class="push" href="${page.source}" target="_blank" rel="noreferrer">${escapeHTML(page.source_label || 'Source data')}</a>` : ''}</div><div class="continuous-text">${continuousHTML(page, state.unit)}</div></section></div>`;
  }
  updateColumnNavigation();
  refreshPageImageUI(page);
  highlightReviewCursor();
}

function reviewRows() {
  return [...document.querySelectorAll('#page-content .line-row')];
}

function clearReviewCursor() {
  reviewCursor = null;
  document.querySelectorAll('.line-list').forEach(list => list.style.removeProperty('--review-extra-space'));
  document.querySelectorAll('.line-row.review-current').forEach(row => {
    row.classList.remove('review-current');
    row.removeAttribute('aria-current');
  });
}

function highlightReviewCursor() {
  document.querySelectorAll('.line-row.review-current').forEach(row => {
    row.classList.remove('review-current');
    row.removeAttribute('aria-current');
  });
  if (!reviewCursor || state.currentPage?.page_id !== reviewCursor.pageId || state.unit !== reviewCursor.unit) return;
  const row = reviewRows().find(item => item.dataset.line === reviewCursor.lineId);
  if (row) {
    row.classList.add('review-current');
    row.setAttribute('aria-current', 'true');
  } else reviewCursor = null;
}

function reviewViewportTop() {
  const topbar = document.querySelector('.topbar').getBoundingClientRect().bottom;
  const timer = $('#page-timer');
  return Math.max(topbar, timer.hidden ? 0 : timer.getBoundingClientRect().bottom) + 12;
}

function setReviewCursor(row, align = false) {
  if (!row || !state.currentPage || !['column-1', 'column-2'].includes(state.unit)) return;
  reviewCursor = {pageId: state.currentPage.page_id, unit: state.unit, lineId: row.dataset.line};
  highlightReviewCursor();
  if (align) {
    const crop = row.querySelector('.line-crop') || row;
    const destination = Math.max(0, window.scrollY + crop.getBoundingClientRect().top - reviewViewportTop());
    const list = row.closest('.line-list');
    const maximum = document.documentElement.scrollHeight - window.innerHeight;
    if (list && destination > maximum) {
      const previous = parseFloat(list.style.getPropertyValue('--review-extra-space')) || 0;
      list.style.setProperty('--review-extra-space', `${previous + destination - maximum + 2}px`);
    }
    window.scrollTo({top: destination, behavior: 'instant'});
  }
}

function topVisibleReviewRow(rows) {
  const top = reviewViewportTop();
  return rows.find(row => row.getBoundingClientRect().bottom > top) || rows.at(-1);
}

function columnPositionKey(page, unit) {
  return `${page.page_id}:${unit}`;
}

function savePageReadingPosition() {
  if (!state.currentPage || $('#page-view').classList.contains('hidden')) return;
  if (['column-1', 'column-2'].includes(state.unit)) return saveColumnPosition();
  columnPositions[columnPositionKey(state.currentPage, state.unit)] = {
    scrollY: window.scrollY,
    textTop: $('.continuous-text')?.scrollTop,
    scanTop: $('.scan-frame')?.scrollTop,
  };
  persistReadingPositions();
}

function restorePageReadingPosition() {
  const page = state.currentPage;
  const unit = state.unit;
  const saved = columnPositions[columnPositionKey(page, unit)];
  if (!saved || !Number.isFinite(saved.scrollY)) return;
  if (['column-1', 'column-2'].includes(unit)
      && reviewRows().some(row => row.dataset.line === saved.lineId)) {
    return restoreColumnPosition(page, unit);
  }
  window.scrollTo({top: saved.scrollY, behavior: 'instant'});
  const text = $('.continuous-text');
  if (text && Number.isFinite(saved.textTop)) text.scrollTop = saved.textTop;
  const scan = $('.scan-frame');
  if (scan && saved.scanTop > 0) {
    scan.scrollTop = saved.scanTop;
    if (scan.scrollTop < saved.scanTop) scan.querySelector('img')?.addEventListener('load', () => {
      if (scan.isConnected && !scan.scrollTop) scan.scrollTop = saved.scanTop;
    }, {once: true});
  }
}

function persistReadingPositions() {
  try { sessionStorage.setItem(COLUMN_POSITIONS_KEY, JSON.stringify(columnPositions)); } catch (_) { /* In-memory positions still work. */ }
}

function saveColumnPosition() {
  if (!state.currentPage?.processed || !['column-1', 'column-2'].includes(state.unit)
      || $('#page-view').classList.contains('hidden')) return;
  const rows = reviewRows();
  if (!rows.length) return;
  const top = reviewViewportTop();
  const cursorRow = rows.find(row => row.dataset.line === reviewCursor?.lineId);
  const cursorRect = cursorRow?.getBoundingClientRect();
  const row = cursorRect && cursorRect.bottom > top && cursorRect.top < window.innerHeight
    ? cursorRow : topVisibleReviewRow(rows);
  const crop = row.querySelector('.line-crop') || row;
  columnPositions[columnPositionKey(state.currentPage, state.unit)] = {
    lineId: row.dataset.line,
    offset: crop.getBoundingClientRect().top - top,
    scrollY: window.scrollY,
    extraSpace: parseFloat(row.closest('.line-list')?.style.getPropertyValue('--review-extra-space')) || 0,
  };
  persistReadingPositions();
}

function restoreColumnPosition(page, unit) {
  const saved = columnPositions[columnPositionKey(page, unit)];
  const rows = reviewRows();
  const row = saved && rows.find(item => item.dataset.line === saved.lineId);
  if (!row) {
    if (rows[0]) setReviewCursor(rows[0], true);
    else window.scrollTo({top: 0, behavior: 'instant'});
  } else {
    const list = row.closest('.line-list');
    if (list && saved.extraSpace > 0) list.style.setProperty('--review-extra-space', `${saved.extraSpace}px`);
    setReviewCursor(row);
    window.scrollTo({top: saved.scrollY, behavior: 'instant'});
  }
  const lineId = (row || rows[0])?.dataset.line;
  requestAnimationFrame(() => requestAnimationFrame(() => {
    if (state.currentPage !== page || state.unit !== unit || reviewCursor?.lineId !== lineId) return;
    const current = reviewRows().find(item => item.dataset.line === lineId);
    if (!current) return;
    if (!row) {
      setReviewCursor(current, true);
      return;
    }
    const crop = current.querySelector('.line-crop') || current;
    const destination = window.scrollY + crop.getBoundingClientRect().top - reviewViewportTop() - saved.offset;
    window.scrollTo({top: Math.max(0, destination), behavior: 'instant'});
  }));
}

function moveReviewCursor(key) {
  if (!state.currentPage?.processed || !['column-1', 'column-2'].includes(state.unit)) return false;
  const rows = reviewRows();
  if (!rows.length) return false;
  if (key === 'ArrowUp' || key === 'ArrowDown') {
    const current = reviewCursor?.pageId === state.currentPage.page_id && reviewCursor.unit === state.unit
      ? rows.findIndex(row => row.dataset.line === reviewCursor.lineId) : -1;
    if (current < 0) {
      setReviewCursor(topVisibleReviewRow(rows), true);
      recordReviewVisit(reviewRows().find(row => row.dataset.line === reviewCursor?.lineId));
      return true;
    }
    recordReviewVisit(rows[current]);
    const next = Math.max(0, Math.min(rows.length - 1, current + (key === 'ArrowDown' ? 1 : -1)));
    setReviewCursor(rows[next], true);
    recordReviewVisit(rows[next]);
    return true;
  }
  const sequence = columnSequence();
  const index = sequence.findIndex(item => item.leaf === state.currentPage.leaf && item.unit === state.unit);
  const target = sequence[index + (key === 'ArrowLeft' ? -1 : 1)];
  if (index < 0 || !target) return true;
  showPage(target.leaf, target.unit);
  restoreColumnPosition(state.currentPage, target.unit);
  recordReviewVisit(reviewRows().find(row => row.dataset.line === reviewCursor?.lineId));
  return true;
}

function cropStyle(page, crop) {
  const [x, y, width, height] = crop;
  return `--ratio:${width}/${height};--image-width:${page.width / width * 100}%;--move-x:${-x / page.width * 100}%;--move-y:${-y / page.height * 100}%`;
}

function renderStyledSlice(runs, sourceOffset, text, mark = false, fixedTypeface = null) {
  if (!text) return '';
  const typefaces = runs.flatMap(run => Array(run.text.length).fill(run.typeface));
  const pieces = [];
  for (let index = 0; index < text.length; index++) {
    const sourceIndex = Math.max(0, Math.min(typefaces.length - 1, sourceOffset + index));
    const typeface = fixedTypeface || typefaces[sourceIndex] || 'roman';
    const previous = pieces[pieces.length - 1];
    if (previous?.typeface === typeface) previous.text += text[index];
    else pieces.push({typeface, text: text[index]});
  }
  return pieces.map(piece => {
    let output = escapeHTML(piece.text);
    if (mark) output = `<mark class="diff-added">${output}</mark>`;
    if (piece.typeface === 'italic') return `<em>${output}</em>`;
    if (piece.typeface === 'display') return `<strong>${output}</strong>`;
    return output;
  }).join('');
}

function styledVisualDiff(line, after) {
  const proposal = parseTypefaceNotation(after);
  if (!proposal.valid) return escapeHTML(after);
  if (proposal.romanRanges.length || proposal.italicRanges.length) return styledTypefaceDiff(line, proposal);
  after = proposal.text;
  const before = line.text;
  if (before === after) return renderRuns(line.runs);
  let start = 0;
  while (start < before.length && start < after.length && before[start] === after[start]) start++;
  let end = 0;
  while (end < before.length - start && end < after.length - start && before[before.length - 1 - end] === after[after.length - 1 - end]) end++;
  const changed = after.slice(start, after.length - end || undefined);
  const typefaces = line.runs.flatMap(run => Array(run.text.length).fill(run.typeface));
  const changedTypeface = typefaces[Math.min(start, typefaces.length - 1)] || 'roman';
  return renderStyledSlice(line.runs, 0, after.slice(0, start))
    + renderStyledSlice(line.runs, start, changed || '∅', true, changedTypeface)
    + renderStyledSlice(line.runs, before.length - end, end ? after.slice(after.length - end) : '');
}

function styledTypefaceDiff(line, proposal) {
  const before = line.text;
  const after = proposal.text;
  let start = 0;
  while (start < before.length && start < after.length && before[start] === after[start]) start++;
  let end = 0;
  while (end < before.length - start && end < after.length - start && before[before.length - 1 - end] === after[after.length - 1 - end]) end++;
  const changedEnd = after.length - end;
  const typefaces = line.runs.flatMap(run => Array(run.text.length).fill(run.typeface));
  const pieces = [];
  for (let index = 0; index < after.length; index++) {
    let sourceIndex;
    if (index < start) sourceIndex = index;
    else if (index >= changedEnd) sourceIndex = before.length - (after.length - index);
    else sourceIndex = Math.min(start, Math.max(0, typefaces.length - 1));
    const originalTypeface = typefaces[sourceIndex] || 'roman';
    const forcedRoman = rangeContains(proposal.romanRanges, index);
    const forcedItalic = rangeContains(proposal.italicRanges, index);
    const typeface = forcedRoman ? 'roman' : (forcedItalic ? 'italic' : originalTypeface);
    const marked = (start <= index && index < changedEnd)
      || (forcedRoman && originalTypeface !== 'roman')
      || (forcedItalic && originalTypeface !== 'italic');
    const previous = pieces[pieces.length - 1];
    if (previous?.typeface === typeface && previous.marked === marked) previous.text += after[index];
    else pieces.push({typeface, marked, text: after[index]});
  }
  return pieces.map(piece => {
    let output = escapeHTML(piece.text);
    if (piece.marked) output = `<mark class="diff-added">${output}</mark>`;
    if (piece.typeface === 'italic') return `<em>${output}</em>`;
    if (piece.typeface === 'display') return `<strong>${output}</strong>`;
    return output;
  }).join('');
}

function lineById(lineId) {
  return state.currentPage.zones.filter(item => item.kind === 'column').flatMap(item => item.lines).find(item => item.id === lineId);
}

function originalTypefaces(line) {
  return line.runs.flatMap(run => Array.from(run.text).map(() => run.typeface));
}

function alignedOriginalTypefaces(line, alignment) {
  const typefaces = originalTypefaces(line);
  return alignment.currentToBase.map((baseIndex, proposalIndex) => {
    if (baseIndex !== null) return typefaces[baseIndex] || 'roman';
    const previousBase = alignment.currentToBase[proposalIndex - 1];
    const nextBase = alignment.currentToBase.slice(proposalIndex + 1).find(candidate => candidate !== null);
    return typefaces[previousBase ?? nextBase] || 'roman';
  });
}

function quickCharacterHTML(character, index, baseIndex, changed, line, proposal, typefaces, nasalRestoration) {
  const original = baseIndex === null ? character : line.text[baseIndex];
  const originalTypeface = typefaces[index] || 'roman';
  const explicitTypeface = proposal.characters[index].style;
  const typeface = explicitTypeface || originalTypeface;
  let action = '';
  let title = '';
  let extraAttributes = '';
  const typefaceToken = NippoQuickEdit.citationTypefaceTokenRange(proposal.text, index) || NippoQuickEdit.typefaceTokenRange(proposal.text, index, original);
  const initialCapital = NippoQuickEdit.initialCapitalTypefaceRange(proposal.characters, index, typefaces, original);
  const postTcedilla = NippoQuickEdit.postTcedillaTypefaceRange(proposal.characters, index);
  if (nasalRestoration) {
    action = 'nasal-restore';
    title = `Restore ${nasalRestoration.vowel}${nasalRestoration.consonant}`;
  } else if (character === 'ß' || (character === 'ſ' && proposal.characters[index + 1]?.character === 'ſ' && proposal.characters[index + 1]?.style === explicitTypeface)) {
    action = 'double-s';
    title = character === 'ß' ? 'Expand ligature to ſſ' : 'Join ſſ into ß (click the second ſ for its single-letter controls)';
  } else if (postTcedilla) {
    action = 'typeface-token';
    title = 'Toggle only this ç between Roman and italic type';
    extraAttributes = ` data-token-start="${postTcedilla.start}" data-token-end="${postTcedilla.end}"`;
  } else if (typefaceToken) {
    action = 'typeface-token';
    title = 'Toggle this token between Roman and italic type';
    extraAttributes = ` data-token-start="${typefaceToken.start}" data-token-end="${typefaceToken.end}"`;
  } else if (initialCapital) {
    action = 'typeface-token';
    title = 'Toggle only this initial capital between Roman and italic type';
    extraAttributes = ` data-token-start="${initialCapital.start}" data-token-end="${initialCapital.end}"`;
  } else if (/[sſf]/u.test(character) && /[sſf]/u.test(original)) {
    action = 's-form';
    title = 'Cycle s, long s, and f readings';
  } else if (/[gq]/iu.test(character) && /[gq]/iu.test(original)) {
    action = 'gq-form';
    title = 'Toggle g and q readings';
  } else if (/[nm]/u.test(character) && /[nm]/u.test(original)) {
    action = 'nm-form';
    const previous = proposal.characters[index - 1]?.character || '';
    const next = proposal.characters[index + 1]?.character || '';
    title = NippoQuickEdit.nextPostvocalicNasal(character, original, previous, next).kind === 'contract'
      ? 'Replace the preceding vowel and this consonant with a nasalized vowel'
      : 'Cycle lowercase n, m, and a contextual nasal abbreviation';
  } else if (/[cç]/u.test(character) && /[cç]/u.test(original)) {
    action = 'cedilla-form';
    title = 'Toggle lowercase c and ç readings';
  } else if (/[uv]/u.test(original) && ['u', 'v', 'ũ', 'ù', 'ú', 'û', 'ǔ'].includes(character)) {
    action = 'uv-form';
    title = 'Cycle lowercase u, v, and accented u readings';
  } else if (/[ij]/u.test(original) && ['i', 'j', 'ĩ', 'ì', 'í', 'î'].includes(character)) {
    action = 'ij-form';
    title = 'Cycle lowercase i, j, and accented i readings';
  } else if (NippoQuickEdit.VOWEL_CYCLES.some(cycle => cycle.includes(character.toLocaleLowerCase('und')))) {
    action = 'vowel';
    title = 'Cycle accent and tilde forms';
  } else if (NippoQuickEdit.DELETABLE.has(character)) {
    action = 'delete';
    title = character === ' ' ? 'Remove this space' : `Remove ${character}`;
  }
  const classes = ['quick-character'];
  if (action) classes.push('quick-action');
  if (changed || (explicitTypeface && explicitTypeface !== originalTypeface)) classes.push('quick-changed');
  else if (line.reading_choices && baseIndex !== null) {
    // Quick edits use UTF-16 offsets; scan positions use code points.
    const point = Array.from(line.text.slice(0, baseIndex)).length;
    if (line.reading_choices.some(item => item.indices.includes(point))) classes.push('reading-choice');
  }
  const restorationAttributes = nasalRestoration ? ` data-nasal-vowel="${escapeHTML(nasalRestoration.vowel)}" data-nasal-consonant="${escapeHTML(nasalRestoration.consonant)}"` : '';
  const attributes = action ? ` role="button" tabindex="0" data-quick-action="${action}" data-index="${index}" data-original="${escapeHTML(original)}"${restorationAttributes}${extraAttributes} title="${escapeHTML(title)}"` : '';
  let output = escapeHTML(character);
  if (character === ' ') output = '<span class="quick-space"> </span>';
  if (typeface === 'italic') output = `<em>${output}</em>`;
  else if (typeface === 'display') output = `<strong>${output}</strong>`;
  return `<span class="${classes.join(' ')}"${attributes}>${output}</span>`;
}

function quickDeletedHTML(deletion, machineSuggestion, line) {
  if (!NippoQuickEdit.DELETABLE.has(deletion.character)) return '<span class="quick-omission" aria-label="Deleted text">∅</span>';
  const label = deletion.character === ' ' ? '␠' : deletion.character;
  const name = deletion.character === ' ' ? 'space' : deletion.character;
  const suggested = machineSuggestion === 'ocr_terminal_hyphen'
    && deletion.character === '-'
    && deletion.beforeIndex === line.text.length - 1;
  const classes = `quick-deleted${suggested ? ' quick-suggested' : ''}`;
  const title = suggested ? 'Restore hyphen · OCR suggested that no mark is printed' : `Restore ${name}`;
  return `<span class="${classes}" role="button" tabindex="0" data-quick-action="restore" data-index="${deletion.currentIndex}" data-character="${escapeHTML(deletion.character)}" title="${escapeHTML(title)}" aria-label="Restore deleted ${escapeHTML(name)}">${escapeHTML(label)}</span>`;
}

function interactiveLineHTML(line, annotatedText, nasalRestorations = [], machineSuggestion = null) {
  const proposal = NippoQuickEdit.parse(annotatedText);
  if (!proposal.valid) return styledVisualDiff(line, annotatedText);
  const alignment = NippoQuickEdit.align(line.text, proposal.text);
  const typefaces = alignedOriginalTypefaces(line, alignment);
  const gaps = new Set();
  let offset = 0;
  line.runs.forEach((run, index) => {
    if (displacedGapBefore(run, line.runs[index - 1])) gaps.add(offset);
    offset += run.text.length;
  });
  const restorations = new Map(nasalRestorations.map(item => [item.index, item]));
  const deletions = new Map();
  for (const deletion of alignment.deletions) {
    if (!deletions.has(deletion.currentIndex)) deletions.set(deletion.currentIndex, []);
    deletions.get(deletion.currentIndex).push(deletion);
  }
  let output = '';
  for (let index = 0; index <= proposal.characters.length; index++) {
    output += (deletions.get(index) || []).map(deletion => quickDeletedHTML(deletion, machineSuggestion, line)).join('');
    if (index < proposal.characters.length) {
      if (index && gaps.has(alignment.currentToBase[index])
          && !/\s/.test(proposal.characters[index - 1].character)
          && !/\s/.test(proposal.characters[index].character)) output += displacedGapHTML;
      output += quickCharacterHTML(proposal.characters[index].character, index, alignment.currentToBase[index], alignment.changed[index], line, proposal, typefaces, restorations.get(index));
    }
  }
  return output;
}

function lineHTML(page, line) {
  const edit = pageEdits(page)[line.id];
  const current = edit ? edit.after : line.text;
  const note = edit?.note_after ?? line.note ?? '';
  const message = edit?.message || '';
  const tildeWarning = current.includes('*') ? '<span class="review-marker comment-marker">Unresolved tilde marker: edit spelling explicitly</span>' : '';
  const markers = `${tildeWarning}${edit?.machine_suggestion === 'ocr_terminal_hyphen' ? '<span class="review-marker suggestion-marker">OCR: no hyphen</span>' : ''}${edit?.base_changed ? '<span class="review-marker">Base updated</span>' : ''}${edit?.comment_review_needed ? '<span class="review-marker comment-marker">Note needs review</span>' : ''}${edit?.second_opinion ? '<span class="review-marker opinion-marker">Second opinion requested</span>' : ''}${message ? '<span class="review-marker opinion-marker">Message to AI</span>' : ''}`;
  const reference = `${page.view}/${line.id}`;
  const choices = (line.reading_choices || []).map(({match, alternative}) =>
    `<div class="reading-comparison">Check print: <b>${escapeHTML(match)}</b> or <b>${escapeHTML(alternative || 'omitted')}</b>?</div>`).join('');
  const annotations = `${choices}${note ? `<button class="annotation-preview comment-preview" type="button" data-action="edit" title="${escapeHTML(note)}"><span>Comment</span>${escapeHTML(note)}</button>` : ''}${message ? `<button class="annotation-preview message-preview" type="button" data-action="edit" title="${escapeHTML(message)}"><span>Message to AI</span>${escapeHTML(message)}</button>` : ''}`;
  return `<article class="line-row ${edit ? 'changed' : ''} ${edit?.machine_suggestion ? 'suggested' : ''} ${edit?.base_changed ? 'rebased' : ''}" data-line="${line.id}"><div class="line-head"><code>${line.id}</code><button class="copy-line-reference" type="button" data-copy-line-reference="${escapeHTML(reference)}" title="Copy ${escapeHTML(reference)}" aria-label="Copy full line reference">⧉</button>${copyEntryButton(line)}${markers}<button class="context-toggle" type="button" aria-expanded="false">Show context</button></div><button class="line-crop" type="button" style="aspect-ratio:${line.crop[2]}/${line.crop[3]}" data-crop='${JSON.stringify(line.crop)}' data-context='${JSON.stringify(line.context_crop)}' aria-label="Show context for ${line.id}"><img loading="lazy" data-iiif-page alt="" style="width:${page.width / line.crop[2] * 100}%;transform:translate(${-line.crop[0] / page.width * 100}% ,${-line.crop[1] / page.height * 100}%)"></button><div class="line-text-row" title="Click beside the text for the full editor"><div class="line-transcription"><div class="line-text indent-${line.indent}">${interactiveLineHTML(line, current, edit?.nasal_restorations, edit?.machine_suggestion)}</div>${kanaGuideHTML(line)}</div>${annotations ? `<div class="line-annotations">${annotations}</div>` : ''}</div></article>`;
}

function setCrop(row, expanded) {
  const cropNode = row.querySelector('.line-crop');
  const crop = JSON.parse(expanded ? cropNode.dataset.context : cropNode.dataset.crop);
  const page = state.currentPage;
  cropNode.style.aspectRatio = `${crop[2]}/${crop[3]}`;
  const image = cropNode.querySelector('img');
  image.style.width = `${page.width / crop[2] * 100}%`;
  image.style.transform = `translate(${-crop[0] / page.width * 100}% ,${-crop[1] / page.height * 100}%)`;
}

const TRANSCRIPTION_KEYS = {
  '0': {label: 'ß', insert: 'ß'},
  '1': {label: 'ſ', insert: 'ſ'},
  '2': {label: 'ç', insert: 'ç'},
  '3': {label: '◌̃', mark: '\u0303', name: 'tilde'},
  '4': {label: '◌̀', mark: '\u0300', name: 'grave accent'},
  '5': {label: '◌́', mark: '\u0301', name: 'acute accent'},
  '6': {label: 'ǒ', insert: 'ǒ'},
  '7': {label: 'ǔ', insert: 'ǔ'},
  '8': {label: 'ô', insert: 'ô'},
  '9': {label: 'û', insert: 'û'},
};

function paletteHTML() {
  const buttons = Object.entries(TRANSCRIPTION_KEYS).map(([key, item]) =>
    `<button type="button" class="character-key" data-character-key="${key}" aria-label="${item.name || `Insert ${item.label}`}"><span>${item.label}</span><kbd>${key}</kbd></button>`
  ).join('');
  return `<div class="character-palette" aria-label="Transcription characters"><div class="character-buttons">${buttons}<button type="button" class="typeface-span-key" data-action="typeface-span" data-typeface="roman" aria-label="Mark selected text as Roman type"><span>Roman</span><kbd>[ ]</kbd></button><button type="button" class="typeface-span-key" data-action="typeface-span" data-typeface="italic" aria-label="Mark selected text as italic type"><span>Italic</span><kbd>{ }</kbd></button></div><label class="literal-digits"><input type="checkbox" name="literal-digits"> Literal digits</label></div>`;
}

function replaceSelection(area, replacement, start = area.selectionStart, end = area.selectionEnd) {
  area.setRangeText(replacement, start, end, 'end');
  area.dispatchEvent(new Event('input', {bubbles: true}));
  area.focus();
}

function applyDecoration(area, mark) {
  let start = area.selectionStart;
  let end = area.selectionEnd;
  if (start === end) {
    while (start > 0 && /[\u0300-\u036f]/u.test(area.value[start - 1])) start--;
    if (start > 0) start--;
  }
  const target = area.value.slice(start, end);
  const decomposed = target.normalize('NFD');
  const base = decomposed.match(/[A-Za-z]/u)?.[0];
  if (!base || decomposed.replace(/[\u0300-\u036f]/gu, '') !== base) {
    toast('Select a single letter, or place the cursor after one.');
    area.focus();
    return;
  }
  replaceSelection(area, (base + mark).normalize('NFC'), start, end);
}

function applyTypefaceSpan(area, typeface) {
  const start = area.selectionStart;
  const end = area.selectionEnd;
  if (start === end) {
    toast(`Select the text to mark as ${typeface} type.`);
    area.focus();
    return;
  }
  const target = area.value.slice(start, end);
  if (['[', ']', '{', '}'].some(character => target.includes(character))) {
    toast('Select text that is not already marked with a typeface annotation.');
    area.focus();
    return;
  }
  const [open, close] = typeface === 'italic' ? ['{', '}'] : ['[', ']'];
  replaceSelection(area, `${open}${target}${close}`, start, end);
  area.setSelectionRange(start + 1, end + 1);
}

function useTranscriptionKey(form, key) {
  const item = TRANSCRIPTION_KEYS[key];
  const area = form.elements.transcription;
  if (!item || !area) return;
  if (item.mark) applyDecoration(area, item.mark);
  else replaceSelection(area, item.insert);
}

function saveEditor(form) {
  if (state.currentPage.review_blocked) return false;
  const row = form.closest('.line-row');
  const line = lineById(row.dataset.line);
  const after = resolveTildeMarkers(form.elements.transcription.value);
  const noteAfter = form.elements.note.value.trim();
  const message = form.elements.message.value.trim();
  const secondOpinion = form.elements['second-opinion'].checked;
  const proposal = parseTypefaceNotation(after);
  if (!proposal.valid) {
    toast(proposal.error);
    form.elements.transcription.focus();
    return false;
  }
  const existing = pageEdits(state.currentPage)[line.id];
  const nasalRestorations = existing?.after === after ? existing.nasal_restorations : undefined;
  const matchesLine = proposalMatchesLine(line, after);
  if (matchesLine) dismissMachineSuggestion(state.currentPage, line, existing?.machine_suggestion);
  const noteBefore = line.note || '';
  if (matchesLine && noteAfter === noteBefore && !message && !secondOpinion) delete pageEdits(state.currentPage)[line.id];
  else pageEdits(state.currentPage)[line.id] = {before: line.text, after, note_before: noteBefore, note_after: noteAfter, message, second_opinion: secondOpinion, base_line_version: line.transcription_version, ...(!matchesLine && existing?.machine_suggestion ? {machine_suggestion: existing.machine_suggestion} : {}), ...(nasalRestorations?.length ? {nasal_restorations: nasalRestorations} : {})};
  persistEdits(state.currentPage);
  return true;
}

const editorReadingTops = new WeakMap();

function openEditor(row) {
  if (state.currentPage.review_blocked) return toast('Resolve the external-review problem before editing this page.');
  const lineId = row.dataset.line;
  const activeForm = document.querySelector('.edit-form');
  if (activeForm) {
    if (activeForm.closest('.line-row') === row) return;
    if (!saveEditor(activeForm)) return;
    replaceRenderedLine(activeForm.closest('.line-row'), lineById(activeForm.closest('.line-row').dataset.line), row);
  }
  const readingTop = row.getBoundingClientRect().top;
  const line = lineById(lineId);
  const edit = pageEdits(state.currentPage)[lineId];
  row.insertAdjacentHTML('beforeend', `<form class="edit-form"><div class="transcription-editor"><textarea name="transcription" aria-label="Revised transcription">${escapeHTML(edit?.after || line.text)}</textarea>${paletteHTML()}</div><div class="comment-editor"><textarea name="note" aria-label="Durable note" placeholder="Durable line note">${escapeHTML(edit?.note_after ?? line.note ?? '')}</textarea><textarea name="message" aria-label="Message to AI" placeholder="Message to AI (always reviewed)">${escapeHTML(edit?.message || '')}</textarea><label class="second-opinion-toggle"><input type="checkbox" name="second-opinion" ${edit?.second_opinion ? 'checked' : ''}>Request a second opinion (message optional)</label></div><div class="edit-actions"><button type="button" data-action="cancel">Cancel</button>${edit ? '<button type="button" data-action="revert">Revert</button>' : ''}<button class="primary" type="submit">OK</button></div></form>`);
  const form = row.querySelector('.edit-form');
  editorReadingTops.set(form, readingTop);
  row.querySelector('[name="transcription"]').focus();
}

function restoreLineTop(row, top) {
  window.scrollBy({top: row.getBoundingClientRect().top - top, behavior: 'instant'});
}

function closeEditor(form, line) {
  const row = form.closest('.line-row');
  const top = editorReadingTops.get(form) ?? row.getBoundingClientRect().top;
  if (line) replaceRenderedLine(row, line, row, top);
  else {
    form.remove();
    restoreLineTop(row, top);
  }
}

function replaceRenderedLine(row, line, anchor = row, top = anchor.getBoundingClientRect().top) {
  const template = document.createElement('template');
  template.innerHTML = lineHTML(state.currentPage, line);
  const replacement = template.content.firstElementChild;
  // Keep the scan, expanded context, and overlay (including reserved spacing).
  // Only the transcription/editor portion needs refreshing after a local edit.
  const crop = row.querySelector('.line-crop');
  const panel = row.querySelector('.aligned-panel');
  const toggle = row.querySelector('.context-toggle');
  if (crop) replacement.querySelector('.line-crop').replaceWith(crop);
  if (panel) crop.after(panel);
  if (toggle) replacement.querySelector('.context-toggle').replaceWith(toggle);
  replacement.classList.toggle('aligned-active', row.classList.contains('aligned-active'));
  replacement.classList.toggle('review-current', row.classList.contains('review-current'));
  if (row.hasAttribute('aria-current')) replacement.setAttribute('aria-current', row.getAttribute('aria-current'));
  const unavailable = row.querySelector('.alignment-unavailable');
  if (unavailable) replacement.append(unavailable);
  row.replaceWith(replacement);
  const retainedAnchor = anchor === row ? replacement : anchor;
  restoreLineTop(retainedAnchor, top);
}

function applyQuickEdit(row, control) {
  if (state.currentPage.review_blocked) return toast('This page is read-only pending review.');
  const selection = window.getSelection?.();
  if (selection && !selection.isCollapsed) return;
  const lineId = row.dataset.line;
  const activeForm = document.querySelector('.edit-form');
  if (activeForm) {
    if (!saveEditor(activeForm)) return;
    const activeRow = activeForm.closest('.line-row');
    replaceRenderedLine(activeRow, lineById(activeRow.dataset.line), row);
    if (activeRow === row) row = [...document.querySelectorAll('.line-row')].find(candidate => candidate.dataset.line === lineId);
  }
  const line = lineById(lineId);
  const existing = pageEdits(state.currentPage)[lineId];
  const current = existing?.after || line.text;
  const index = Number(control.dataset.index);
  const action = control.dataset.quickAction;
  let after = current;
  let nasalRestorations = (existing?.nasal_restorations || []).map(item => ({...item}));
  const shiftNasalRestorations = (start, removed, inserted) => {
    const end = start + removed;
    const delta = inserted - removed;
    nasalRestorations = nasalRestorations.flatMap(item => {
      if (start <= item.index && item.index < end) return [];
      return [{...item, index: item.index >= end ? item.index + delta : item.index}];
    });
  };
  if (action === 'double-s') {
    const chars = NippoQuickEdit.parse(current).characters;
    const expand = chars[index]?.character === 'ß';
    if (!expand && !(chars[index]?.character === 'ſ' && chars[index + 1]?.character === 'ſ')) return;
    after = NippoQuickEdit.replace(current, index, index + (expand ? 1 : 2), expand ? 'ſſ' : 'ß');
    shiftNasalRestorations(index, expand ? 1 : 2, expand ? 2 : 1);
  } else if (action === 's-form') {
    const parsed = NippoQuickEdit.parse(current);
    const character = parsed.characters[index]?.character;
    after = NippoQuickEdit.replace(current, index, index + 1, NippoQuickEdit.nextSForm(character, control.dataset.original));
  } else if (action === 'gq-form') {
    const parsed = NippoQuickEdit.parse(current);
    const character = parsed.characters[index]?.character;
    after = NippoQuickEdit.replace(current, index, index + 1, NippoQuickEdit.nextGQ(character));
  } else if (action === 'nm-form') {
    const parsed = NippoQuickEdit.parse(current);
    const character = parsed.characters[index]?.character;
    const previous = parsed.characters[index - 1]?.character || '';
    const next = parsed.characters[index + 1]?.character || '';
    const result = NippoQuickEdit.nextPostvocalicNasal(character, control.dataset.original, previous, next);
    if (result.kind === 'contract') {
      after = NippoQuickEdit.replace(current, index - 1, index + 1, result.value);
      shiftNasalRestorations(index - 1, 2, 1);
      nasalRestorations.push({index: index - 1, vowel: previous, consonant: control.dataset.original});
    } else {
      after = NippoQuickEdit.replace(current, index, index + 1, result.value);
    }
  } else if (action === 'cedilla-form') {
    const parsed = NippoQuickEdit.parse(current);
    const character = parsed.characters[index]?.character;
    after = NippoQuickEdit.replace(current, index, index + 1, NippoQuickEdit.nextCedilla(character));
  } else if (action === 'uv-form') {
    const parsed = NippoQuickEdit.parse(current);
    const character = parsed.characters[index]?.character;
    after = NippoQuickEdit.replace(current, index, index + 1, NippoQuickEdit.nextUV(character, control.dataset.original));
  } else if (action === 'ij-form') {
    const parsed = NippoQuickEdit.parse(current);
    const character = parsed.characters[index]?.character;
    after = NippoQuickEdit.replace(current, index, index + 1, NippoQuickEdit.nextIJ(character, control.dataset.original));
  } else if (action === 'vowel') {
    const parsed = NippoQuickEdit.parse(current);
    const character = parsed.characters[index]?.character;
    after = NippoQuickEdit.replace(current, index, index + 1, NippoQuickEdit.nextVowel(character, control.dataset.original));
  } else if (action === 'typeface-token') {
    const parsed = NippoQuickEdit.parse(current);
    const alignment = NippoQuickEdit.align(line.text, parsed.text);
    const proposalTypefaces = alignedOriginalTypefaces(line, alignment);
    after = NippoQuickEdit.toggleTypefaceRange(current, Number(control.dataset.tokenStart), Number(control.dataset.tokenEnd), proposalTypefaces);
  } else if (action === 'delete') {
    after = NippoQuickEdit.replace(current, index, index + 1, '');
    shiftNasalRestorations(index, 1, 0);
  } else if (action === 'restore') {
    after = NippoQuickEdit.replace(current, index, index, control.dataset.character, null);
    shiftNasalRestorations(index, 0, 1);
  } else if (action === 'nasal-restore') {
    after = NippoQuickEdit.replace(current, index, index + 1, control.dataset.nasalVowel + control.dataset.nasalConsonant);
    shiftNasalRestorations(index, 1, 2);
  }
  if (after === current) return;
  const noteBefore = line.note || '';
  const noteAfter = existing?.note_after ?? noteBefore;
  const message = existing?.message || '';
  if (proposalMatchesLine(line, after) && noteAfter === noteBefore && !message && !existing?.second_opinion) {
    dismissMachineSuggestion(state.currentPage, line, existing?.machine_suggestion);
    delete pageEdits(state.currentPage)[lineId];
  } else {
    pageEdits(state.currentPage)[lineId] = {
      ...existing,
      before: line.text,
      after,
      note_before: noteBefore,
      note_after: noteAfter,
      message,
      base_line_version: line.transcription_version,
      nasal_restorations: nasalRestorations.length ? nasalRestorations : undefined,
    };
  }
  persistEdits(state.currentPage);
  replaceRenderedLine(row, line);
}

async function copyText(text) {
  if (navigator.clipboard?.writeText) try { await navigator.clipboard.writeText(text); return true; } catch (_) {}
  const area = document.createElement('textarea'); area.value = text; area.style.position = 'fixed'; area.style.opacity = '0'; document.body.appendChild(area); area.select(); const ok = document.execCommand('copy'); area.remove(); return ok;
}

async function copyLineReference(control) {
  const reference = control.dataset.copyLineReference;
  if (await copyText(reference)) toast(`Copied ${reference}`);
  else prompt('Copy this line reference:', reference);
}

async function copyEntry(control) {
  const page = state.currentPage;
  const entry = entryPlainText(page, control.dataset.copyEntry, pageEdits(page));
  if (!entry) return;
  if (await copyText(entry)) toast('Copied entry');
  else prompt('Copy this entry:', entry);
}

function clearSubmittedMessages(edits, messages) {
  for (const [id, message] of Object.entries(messages)) {
    if (message && edits[id]?.message === message) {
      delete edits[id].message;
      delete edits[id].comment;
    }
  }
}

function markSubmissionOpened(pages, batch, payload) {
  const data = JSON.parse(payload);
  const records = data.schema === 4 ? data.pages : [data];
  for (const page of pages) {
    const record = records.find(record => record.page === page.view);
    const messages = Object.fromEntries((record?.changes || []).filter(change => change.message).map(change => [change.line, change.message]));
    localStorage.setItem(`nippo-submission-messages:${page.page_id}`, JSON.stringify(messages));
    persistSubmission(page, 'awaiting', record?.reviewed_no_changes ? (page.corrections.issues_applied || 0) : null);
  }
  const confirmations = storageJSON('nippo-submission-confirmations-v1') || [];
  confirmations.push({pageIds: pages.map(page => page.page_id), views: pages.map(page => page.view), batch});
  localStorage.setItem('nippo-submission-confirmations-v1', JSON.stringify(confirmations));
  if (batch) {
    localStorage.setItem('nippo-batch-awaiting', JSON.stringify(pages.map(page => page.leaf)));
    selectionMode = false;
    selectedLeaves.clear();
    renderGrid();
  }
  showSubmissionConfirmation();
}

function restoreSubmissionConfirmations() {
  if (storageJSON('nippo-submission-confirmations-v1')?.length) return;
  const batch = storageJSON('nippo-batch-awaiting') || [];
  const batchPages = batch.map(leaf => state.byLeaf.get(leaf)).filter(Boolean);
  const records = batchPages.length ? [{pageIds: batchPages.map(p => p.page_id), views: batchPages.map(p => p.view), batch: true}] : [];
  for (const page of state.corpus.pages) {
    if (!batchPages.includes(page) && storageJSON(submissionStorageKey(page))?.status === 'awaiting') {
      records.push({pageIds: [page.page_id], views: [page.view], batch: false});
    }
  }
  localStorage.setItem('nippo-submission-confirmations-v1', JSON.stringify(records));
}

function showSubmissionConfirmation() {
  if (!state.corpus || document.visibilityState !== 'visible') return;
  const record = storageJSON('nippo-submission-confirmations-v1')?.[0];
  const dialog = $('#submission-confirmation-dialog');
  if (!record || dialog.open) return;
  // Replace the fallback copy dialog when the user returns from GitHub.
  $('#submission-dialog').close();
  if (document.querySelector('dialog[open]')) return;
  $('#submission-confirmation-pages').textContent = record.views.join(', ');
  dialog.showModal();
}

function resolveSubmissionConfirmation(submitted) {
  const records = storageJSON('nippo-submission-confirmations-v1') || [];
  const record = records[0];
  if (!record) return;
  for (const id of record.pageIds) {
    const page = state.corpus.pages.find(page => page.page_id === id);
    if (page) persistSubmission(page, submitted ? 'submitted' : 'draft');
  }
  records.shift();
  localStorage.setItem('nippo-submission-confirmations-v1', JSON.stringify(records));
  if (record.batch) localStorage.removeItem('nippo-batch-awaiting');
  $('#submission-confirmation-dialog').close();
  renderGrid();
  if (state.currentPage) updateSubmitBar();
  showSubmissionConfirmation();
}

async function openCorrectionSubmission(pages, payload, url, batch = false) {
  // Both callers finish their baseline checks before opening a tab or copying.
  const issueWindow = window.open('about:blank', '_blank');
  const copied = await copyText(payload);
  if (copied && issueWindow) {
    issueWindow.location = url;
    markSubmissionOpened(pages, batch, payload);
    toast('Correction JSON copied. Paste it into the Issue.');
    return;
  }
  if (issueWindow) issueWindow.close();
  prepareSubmission(pages, payload, url, batch);
  $('#submission-copy-status').textContent = copied
    ? 'JSON copied, but the browser blocked the new tab. Use Open Issue below.'
    : 'Automatic copy failed. Use Copy JSON below, or copy the visible JSON manually.';
}

function prepareSubmission(pages, payload, url, batch = false) {
  const dialog = $('#submission-dialog');
  const area = $('#submission-json');
  area.value = payload;
  $('#submission-summary').textContent = `${pages.map(page => page.view).join(', ')} — ${pages.length} page(s)`;
  $('#submission-copy-status').textContent = 'Ready to copy.';
  // Copy gets its own user gesture, after the asynchronous baseline check.
  // Keep the complete payload visible for manual copying if permission fails.
  $('#submission-copy').onclick = async () => {
    area.focus(); area.select(); area.setSelectionRange(0, area.value.length);
    const copied = await copyText(payload);
    $('#submission-copy-status').textContent = copied
      ? 'Copied. Open the Issue and paste the JSON; check that its pages match the list above.'
      : 'Automatic copy failed. Select and copy the JSON above manually before opening the Issue.';
    if (!copied) { area.focus(); area.select(); area.setSelectionRange(0, area.value.length); }
  };
  $('#submission-open').onclick = () => {
    if (!window.open(url, '_blank')) {
      $('#submission-copy-status').textContent = 'The browser blocked the Issue tab. Allow pop-ups for this site and try again.';
      return;
    }
    markSubmissionOpened(pages, batch, payload);
    // Leave the JSON available when returning from GitHub.
  };
  $('#submission-cancel').onclick = () => dialog.close();
  if (!dialog.open) dialog.showModal();
}

function correctionChange(line, edit) {
  const beforeNote = edit.note_before ?? '';
  const afterNote = edit.note_after ?? beforeNote;
  return {
    line, before: edit.before, after: edit.after,
    ...(afterNote !== beforeNote ? {note_before: beforeNote, note_after: afterNote} : {}),
    ...(edit.message ? {message: edit.message} : {}),
    ...(edit.second_opinion ? {second_opinion: true} : {}),
  };
}

function correctionPayload(page) {
  const changes = Object.entries(pageEdits(page)).map(([line, edit]) => correctionChange(line, edit));
  return {schema: 3, page: page.view, base_commit: state.corpus.commit, base_transcription_version: page.transcription_version, changes, ...(!changes.length ? {reviewed_no_changes: true} : {})};
}

async function submitSelectedPages() {
  reconcileSavedWorkspaces();
  renderGrid();
  let pages = [...selectedLeaves].map(leaf => state.byLeaf.get(leaf)).sort((a, b) => a.reading_order - b.reading_order);
  if (!pages.length) return;
  if (pages.some(page => page.review_blocked)) return toast('A selected page has an unresolved review problem and is read-only.');
  try {
    const response = await fetch(`corpus.json?fresh=${Date.now()}`, {cache: 'no-store'});
    if (!response.ok) throw new Error('Could not check the current baseline. Please try again.');
    const latest = await response.json();
    if (pages.some(page => latest.pages.find(p => p.page_id === page.page_id)?.review_blocked)) throw new Error('A selected page is now read-only pending review. Reload before proceeding.');
    const stale = pages.filter(page => latest.pages.find(p => p.page_id === page.page_id)?.transcription_version !== page.transcription_version);
    if (stale.length) throw new Error(`Newer data for ${stale.map(p => p.view).join(', ')}. Reload and review those pages before submitting.`);
    const orphaned = reconcileSavedWorkspaces(pages);
    renderGrid();
    if (orphaned.length) throw new Error(`Open ${orphaned.map(p => p.view).join(', ')} to review saved corrections whose line IDs are no longer present.`);
    pages = pages.filter(page => selectedLeaves.has(page.leaf));
    if (!pages.length) return;
    const records = pages.map(correctionPayload);
    const payload = JSON.stringify({schema: 4, pages: records}, null, 2);
    const title = pages.length <= 8 ? `[${pages.map(p => p.view).join(', ')}] Transcription corrections` : `[${pages[0].view}–${pages.at(-1).view}, ${pages.length} pages] Transcription corrections`;
    const url = `https://github.com/${state.corpus.repository}/issues/new?template=transcription-correction.md&title=${encodeURIComponent(title)}`;
    await openCorrectionSubmission(pages, payload, url, true);
  } catch (error) {
    alert(error.message);
  }
}

async function submitCorrections() {
  if (state.currentPage.review_blocked) return toast('This page is read-only pending review.');
  const page = state.currentPage;
  if (!Object.keys(pageEdits(page)).length && !pageSubmission(page).reviewed_no_changes) return toast('Mark this page as reviewed first.');
  if (!await checkCorpusFreshness()) {
    toast('This page has a newer baseline. Reload it before submitting.');
    return;
  }
  const payload = JSON.stringify(correctionPayload(page), null, 2);
  const issueURL = `https://github.com/${state.corpus.repository}/issues/new?template=transcription-correction.md&title=${encodeURIComponent(`[${page.view}] Transcription corrections`)}`;
  await openCorrectionSubmission([page], payload, issueURL);
}

document.addEventListener('click', event => {
  const reviewRow = event.target.closest('.line-row');
  if (reviewRow && !$('#page-view').classList.contains('hidden')) setReviewCursor(reviewRow);
  else if (reviewCursor && !event.target.closest('button,a,input,select,textarea,label,summary,details,[role="button"],[contenteditable]')) clearReviewCursor();
  if (event.target.closest('[data-action="reload-baseline"]')) return window.location.reload();
  if (event.target.closest('[data-action="retry-preview"]')) return updatePageImages(state.currentPage.leaf);
  if (event.target.closest('[data-action="retry-hd"]')) return queueHD(state.currentPage, false);
  const card = event.target.closest('.page-card');
  if (card) {
    const leaf = pageKey(card.dataset.leaf);
    if (!selectionMode) return showPage(leaf);
    if (selectedLeaves.has(leaf)) selectedLeaves.delete(leaf);
    else selectedLeaves.add(leaf);
    renderGrid();
    return;
  }
  const tab = event.target.closest('#view-tabs button[data-unit]'); if (tab) return showPage(state.currentPage.leaf, tab.dataset.unit);
  const columnButton = event.target.closest('[data-column-leaf][data-column-unit]');
  if (columnButton) { showPage(pageKey(columnButton.dataset.columnLeaf), columnButton.dataset.columnUnit); window.scrollTo(0, 0); return; }
  const referenceButton = event.target.closest('[data-copy-line-reference]');
  if (referenceButton) { void copyLineReference(referenceButton); return; }
  const entryButton = event.target.closest('[data-copy-entry]');
  if (entryButton) { void copyEntry(entryButton); return; }
  const row = event.target.closest('.line-row');
  if (row) {
    const characterButton = event.target.closest('[data-character-key]');
    if (characterButton) return useTranscriptionKey(row.querySelector('.edit-form'), characterButton.dataset.characterKey);
    const typefaceButton = event.target.closest('[data-action="typeface-span"]');
    if (typefaceButton) return applyTypefaceSpan(row.querySelector('textarea[name="transcription"]'), typefaceButton.dataset.typeface);
    if (event.target.closest('.context-toggle,.line-crop')) { const button = row.querySelector('.context-toggle'); const expanded = button.getAttribute('aria-expanded') !== 'true'; button.setAttribute('aria-expanded', String(expanded)); button.textContent = expanded ? 'Hide context' : 'Show context'; setCrop(row, expanded); return; }
    const quickControl = event.target.closest('[data-quick-action]');
    if (quickControl) return applyQuickEdit(row, quickControl);
    if (event.target.closest('[data-action="edit"]')) return openEditor(row);
    if (event.target.closest('.line-text-row') && !event.target.closest('.line-text > *')) return openEditor(row);
    if (event.target.closest('[data-action="cancel"]')) { closeEditor(row.querySelector('.edit-form')); return; }
    if (event.target.closest('[data-action="revert"]')) { const line = lineById(row.dataset.line); const edit = pageEdits(state.currentPage)[row.dataset.line]; dismissMachineSuggestion(state.currentPage, line, edit?.machine_suggestion); delete pageEdits(state.currentPage)[row.dataset.line]; persistEdits(state.currentPage); closeEditor(row.querySelector('.edit-form'), line); return; }
  }
});

document.addEventListener('keydown', event => {
  if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(event.key)
      && !event.defaultPrevented && !event.isComposing
      && !event.ctrlKey && !event.metaKey && !event.altKey && !event.shiftKey
      && !event.target.closest('input,textarea,select,[contenteditable],[role="textbox"],[role="slider"],[role="combobox"],[role="spinbutton"],[role="listbox"],[role="radio"],[role="menu"],[role="tree"],details')
      && !document.querySelector('dialog[open]') && !$('#reference-panel').classList.contains('open')
      && moveReviewCursor(event.key)) {
    event.preventDefault();
    return;
  }
  const quickControl = event.target.closest('[data-quick-action]');
  if (quickControl && (event.key === 'Enter' || event.key === ' ')) {
    event.preventDefault();
    return applyQuickEdit(quickControl.closest('.line-row'), quickControl);
  }
  const area = event.target.closest('.edit-form textarea[name="transcription"]');
  if (!area || event.isComposing || event.ctrlKey || event.metaKey || event.altKey) return;
  if (event.key === 'Enter') {
    event.preventDefault();
    if (saveEditor(area.form)) closeEditor(area.form, lineById(area.closest('.line-row').dataset.line));
    return;
  }
  if (!TRANSCRIPTION_KEYS[event.key] || area.form.elements['literal-digits'].checked) return;
  event.preventDefault();
  useTranscriptionKey(area.form, event.key);
});

document.addEventListener('submit', event => {
  const form = event.target.closest('.edit-form'); if (!form) return;
  event.preventDefault();
  if (saveEditor(form)) closeEditor(form, lineById(form.closest('.line-row').dataset.line));
});

$('#home').addEventListener('click', () => showOverview());
$('#back-to-overview').addEventListener('click', () => showOverview());
$('#filter').addEventListener('change', renderGrid); $('#sort').addEventListener('change', renderGrid);
$('#jump-first-unreviewed').addEventListener('click', jumpToFirstUnreviewedPage);
$('#previous').addEventListener('click', () => adjacentPage(-1));
$('#next').addEventListener('click', () => adjacentPage(1));
function go() { const leaf = pageKey($('#leaf-input').value.trim()); if (state.byLeaf.has(leaf)) showPage(leaf, state.unit); }
$('#go').addEventListener('click', go); $('#leaf-input').addEventListener('keydown', event => { if (event.key === 'Enter') go(); });
$('#discard-all').addEventListener('click', () => { if (!confirm('Discard all pending work for this page?')) return; for (const [lineId, edit] of Object.entries(pageEdits(state.currentPage))) dismissMachineSuggestion(state.currentPage, lineById(lineId), edit.machine_suggestion); state.edits[state.currentPage.page_id] = {}; pageSubmission(state.currentPage).reviewed_no_changes = false; persistSubmission(state.currentPage, 'draft'); persistEdits(state.currentPage, true); renderPageContent(); });
$('#submit').addEventListener('click', submitCorrections);
$('#submit-no-changes').addEventListener('click', () => {
  acknowledgeNoChangeReview(state.currentPage);
});
$('#undo-review').addEventListener('click', () => {
  const page = state.currentPage;
  if (!page || Object.keys(pageEdits(page)).length || pageSubmission(page).status !== 'draft') return;
  pageSubmission(page).reviewed_no_changes = false;
  resetReviewVisits(page);
  persistSubmission(page, 'draft');
});
$('#selection-toggle').addEventListener('click', () => {
  selectionMode = !selectionMode;
  selectedLeaves.clear();
  if (selectionMode) reconcileSavedWorkspaces();
  renderGrid();
});
$('#submit-selected').addEventListener('click', submitSelectedPages);
for (const [id, status] of [['batch-submitted', 'submitted'], ['batch-not-yet', 'draft']]) {
  $(`#${id}`).addEventListener('click', () => {
    for (const leaf of storageJSON('nippo-batch-awaiting') || []) {
      const page = state.byLeaf.get(leaf);
      if (page && (pageSubmission(page).status === 'awaiting' || storageJSON(`nippo-submission-messages:${page.page_id}`))) persistSubmission(page, status);
    }
    localStorage.removeItem('nippo-batch-awaiting');
    renderGrid();
  });
}
$('#submit-not-yet').addEventListener('click', () => persistSubmission(state.currentPage, 'draft'));
$('#mark-submitted').addEventListener('click', () => {
  const form = document.querySelector('.edit-form');
  if (form && !saveEditor(form)) return;
  persistSubmission(state.currentPage, 'submitted');
  renderPageContent();
});
$('#submit-again').addEventListener('click', () => { const page = state.currentPage; persistSubmission(page, 'draft'); if (!Object.keys(pageEdits(page)).length) pageSubmission(page).reviewed_no_changes = true; saveWorkspace(page); void submitCorrections(); });
$('#copy-stale-draft').addEventListener('click', async () => {
  if (!state.staleDraft) return;
  const payload = staleDraftPayload(state.staleDraft);
  if (await copyText(payload)) toast('Orphaned corrections copied.');
  else prompt('Copy these orphaned corrections:', payload);
});
$('#discard-stale-draft').addEventListener('click', () => {
  if (!state.staleDraft) return;
  const page = state.staleDraft.page;
  state.staleDraft = null;
  saveWorkspace(page);
  $('#stale-draft-dialog').close();
  renderPageContent();
  updateSubmitBar();
});
$('#stale-draft-dialog').addEventListener('cancel', event => event.preventDefault());

function setReference(open) { $('#reference-panel').classList.toggle('open', open); $('#reference-panel').setAttribute('aria-hidden', String(!open)); $('#reference-toggle').setAttribute('aria-expanded', String(open)); }
$('#reference-toggle').addEventListener('click', () => setReference(!$('#reference-panel').classList.contains('open'))); $('#reference-close').addEventListener('click', () => setReference(false));
document.querySelectorAll('[data-reference]').forEach(button => button.addEventListener('click', () => { document.querySelectorAll('[data-reference]').forEach(item => item.classList.toggle('active', item === button)); $('#reference-frame').src = `reference/${button.dataset.reference}.html`; }));
// The navigation wraps on tablets and changes height when a page is opened.
// Keep the floating baseline timestamp below it, including after rotation.
function updateTopbarHeight() {
  const height = document.querySelector('.topbar').getBoundingClientRect().height;
  document.documentElement.style.setProperty('--topbar-height', `${height}px`);
}
updateTopbarHeight();
if ('ResizeObserver' in window) {
  new ResizeObserver(updateTopbarHeight).observe(document.querySelector('.topbar'));
}
window.addEventListener('resize', updateTopbarHeight);
window.addEventListener('popstate', route);
window.addEventListener('pagehide', savePageReadingPosition);
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden') savePageReadingPosition();
  if (document.visibilityState === 'visible') showSubmissionConfirmation();
  if (document.visibilityState === 'visible' && state.currentPage) void checkCorpusFreshness();
});
window.addEventListener('focus', showSubmissionConfirmation);
$('#submission-confirmation-dialog').addEventListener('cancel', event => event.preventDefault());
$('#submission-confirmation-yes').addEventListener('click', () => resolveSubmissionConfirmation(true));
$('#submission-confirmation-no').addEventListener('click', () => resolveSubmissionConfirmation(false));
$('#stale-draft-dialog').addEventListener('close', showSubmissionConfirmation);

fetch(`corpus.json?fresh=${Date.now()}`, {cache: 'no-store'}).then(response => { if (!response.ok) throw new Error('Could not load corpus'); return response.json(); }).then(corpus => {
  state.corpus = corpus; state.byLeaf = new Map(corpus.pages.map(page => [page.leaf, page]));
  restoreSubmissionConfirmations();
  const canonical = corpus.pages.filter(page => page.data_state === 'canonical_level1').length;
  const provisional = corpus.pages.filter(page => page.data_state === 'machine_provisional').length;
  const scanOnly = corpus.pages.filter(page => !page.processed).length;
  const corrected = corpus.pages.filter(page => page.corrections.issues_applied).length;
  $('#summary').innerHTML = `<div><strong>${canonical}</strong><span>canonical Level 1</span></div><div><strong>${provisional}</strong><span>OCR provisional</span></div><div><strong>${scanOnly}</strong><span>scan only</span></div><div><strong>${corrected}</strong><span>with applied Issues</span></div>`;
  $('#repository-link').href = `https://github.com/${corpus.repository}`; $('#reference-version').textContent = `Reference ${corpus.reference_version}`; $('#reference-frame').src = 'reference/cheat-sheet.html'; route(); showSubmissionConfirmation();
}).catch(error => { $('#page-grid').innerHTML = `<p>${escapeHTML(error.message)}</p>`; });
