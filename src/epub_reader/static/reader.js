/* Leitor EPUB — SPA (sem CDN, sem epub.js).
 *
 * Renderização dos capítulos a partir dos blocos JSONB usando SOMENTE DOM API
 * (createElement / textContent). NUNCA innerHTML com conteúdo do livro.
 * Imagens chegam via /asset?href= buscadas como blob com o token JWT
 * (o <img> não carrega Authorization sozinho). Fallback: iframe sandbox com
 * o HTML sanitizado do endpoint /content/{n} (bleach + CSP no servidor).
 */
'use strict';

const $ = (id) => document.getElementById(id);
const TOKEN_KEY = 'leitor_epub_token';
const PREFS_GLOBAL = 'leitor_epub_prefs';
const COLUMN_GAP = 40;

const state = {
  token: localStorage.getItem(TOKEN_KEY),
  user: null,
  books: [],
  progressByBook: {},
  book: null,          // {book, toc, spine} do GET /api/books/{id}
  chapters: [],        // [{index, id, href, title}]
  annotations: [],
  chapterIndex: 0,
  pageIndex: 0,
  totalPages: 1,
  hasContent: true,
  prefs: null,
  objectUrls: [],
};

const DEFAULT_PREFS = {
  theme: 'light', font: 'serif', size: 18, lineHeight: 1.8,
  margin: 40, justify: false, mode: 'paginated',
};

/* ---------------- utilidades ---------------- */
function toast(msg) {
  const el = $('toast');
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { el.hidden = true; }, 3500);
}
function debounce(fn, ms) {
  let t;
  const wrapped = (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
  wrapped.flush = () => { clearTimeout(t); fn(); };
  return wrapped;
}
function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = text;
  return n;
}
function clearChildren(node) { while (node.firstChild) node.removeChild(node.firstChild); }
function revokeObjectUrls() {
  for (const u of state.objectUrls) URL.revokeObjectURL(u);
  state.objectUrls = [];
}

/* ---------------- API ---------------- */
async function api(path, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  if (state.token) headers.Authorization = 'Bearer ' + state.token;
  const res = await fetch(path, Object.assign({}, opts, { headers }));
  if (res.status === 401) { logoutLocal(); throw new Error('Sessão expirada. Entre novamente.'); }
  if (!res.ok) {
    let msg = res.status + ' ' + res.statusText;
    try { const j = await res.json(); if (j.detail) msg = j.detail; } catch (_) { /* texto */ }
    throw new Error(msg);
  }
  return res;
}
async function apiJSON(path, opts = {}) {
  const res = await api(path, opts);
  if (res.status === 204) return null;
  return res.json();
}
async function apiBlob(path) {
  const res = await api(path);
  return res.blob();
}

/* ---------------- auth ---------------- */
let authMode = 'login';
function setAuthMode(mode) {
  authMode = mode;
  $('tab-login').classList.toggle('active', mode === 'login');
  $('tab-register').classList.toggle('active', mode === 'register');
  $('auth-submit').textContent = mode === 'login' ? 'Entrar' : 'Criar conta';
}
async function handleAuth(ev) {
  ev.preventDefault();
  const email = $('email').value.trim();
  const password = $('password').value;
  const err = $('auth-error');
  err.hidden = true;
  try {
    if (authMode === 'register') {
      await apiJSON('/api/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      });
    }
    const data = await apiJSON('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    });
    state.token = data.access_token;
    localStorage.setItem(TOKEN_KEY, state.token);
    await enterApp();
  } catch (e) {
    err.textContent = e.message;
    err.hidden = false;
  }
}
function logoutLocal() {
  state.token = null;
  state.user = null;
  localStorage.removeItem(TOKEN_KEY);
  showView('auth');
  $('header-user').hidden = true;
}
async function logout() {
  try { await api('/api/auth/logout', { method: 'POST' }); } catch (_) { /* token já inválido */ }
  logoutLocal();
  toast('Você saiu.');
}
async function enterApp() {
  try {
    state.user = await apiJSON('/api/auth/me');
  } catch (e) { logoutLocal(); return; }
  $('user-label').textContent = state.user.email + ' (' + state.user.role + ')';
  $('header-user').hidden = false;
  $('upload-zone').hidden = state.user.role !== 'admin';
  showView('library');
  await loadBooks();
}

/* ---------------- views ---------------- */
function showView(name) {
  $('view-auth').hidden = name !== 'auth';
  $('view-library').hidden = name !== 'library';
  $('view-reader').hidden = name !== 'reader';
}

/* ---------------- biblioteca ---------------- */
function bookProgress(b) {
  const p = state.progressByBook[b.id];
  if (!p || !b.spine_count) return 0;
  const frac = (p.spine_index + (p.page_index > 0 ? 0.5 : 0)) / b.spine_count;
  const done = p.spine_index >= b.spine_count - 1 && (p.scroll_position > 0.95 || p.page_index > 0);
  return done ? 100 : Math.min(99, Math.round(frac * 100));
}
function coverHue(title) {
  let h = 0;
  for (const ch of (title || '')) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return h;
}
function initials(title) {
  const words = (title || 'Sem título').split(/\s+/).filter(Boolean);
  return (words.slice(0, 2).map((w) => w[0]).join('') || '?').toUpperCase();
}
async function loadCoverInto(imgSlot, book) {
  // <img> não envia Authorization: baixa a capa como blob com o token.
  try {
    const blob = await apiBlob('/api/books/' + book.id + '/cover');
    const url = URL.createObjectURL(blob);
    state.objectUrls.push(url);
    const img = el('img', 'book-cover');
    img.src = url;
    img.alt = 'Capa de ' + (book.title || 'livro sem título');
    imgSlot.replaceWith(img);
  } catch (_) {
    const fb = el('div', 'book-cover-fallback', initials(book.title));
    fb.style.background = 'linear-gradient(135deg, hsl(' + coverHue(book.title) +
      ', 55%, 45%), hsl(' + ((coverHue(book.title) + 40) % 360) + ', 55%, 30%))';
    imgSlot.replaceWith(fb);
  }
}
function renderBooks() {
  const q = ($('search').value || '').trim().toLowerCase();
  const sort = $('sort').value;
  let list = state.books.filter((b) => {
    if (!q) return true;
    return (b.title || '').toLowerCase().includes(q) ||
      (b.creator || '').toLowerCase().includes(q);
  });
  const byTitle = (a, b) => (a.title || '').localeCompare(b.title || '', 'pt-BR');
  const byAuthor = (a, b) => (a.creator || '').localeCompare(b.creator || '', 'pt-BR');
  if (sort === 'title') list.sort(byTitle);
  else if (sort === 'author') list.sort(byAuthor);
  else if (sort === 'recent') list.sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
  else if (sort === 'progress') list.sort((a, b) => bookProgress(b) - bookProgress(a));

  const grid = $('book-grid');
  clearChildren(grid);
  $('library-empty').hidden = list.length > 0;
  for (const b of list) {
    const card = el('button', 'book-card');
    card.type = 'button';
    const slot = el('div', 'book-cover');
    card.appendChild(slot);
    loadCoverInto(slot, b);
    const meta = el('div', 'book-meta');
    meta.appendChild(el('h3', null, b.title || 'Sem título'));
    meta.appendChild(el('span', 'author', b.creator || 'Autor desconhecido'));
    if (b.language) meta.appendChild(el('span', 'author', b.language));
    const pct = bookProgress(b);
    const bar = el('div', 'book-progress');
    const fill = el('div');
    fill.style.width = pct + '%';
    bar.appendChild(fill);
    meta.appendChild(bar);
    meta.appendChild(el('span', 'book-progress-text',
      pct >= 100 ? 'Concluído' : pct > 0 ? pct + '% lido' : 'Não iniciado'));
    card.appendChild(meta);
    card.addEventListener('click', () => openBook(b.id));
    grid.appendChild(card);
  }
  const total = state.books.length;
  const reading = state.books.filter((b) => { const p = bookProgress(b); return p > 0 && p < 100; }).length;
  const done = state.books.filter((b) => bookProgress(b) >= 100).length;
  $('stat-total').textContent = String(total);
  $('stat-reading').textContent = String(reading);
  $('stat-done').textContent = String(done);
}
async function loadBooks() {
  try {
    state.books = await apiJSON('/api/books');
    // Progresso por livro (para % e estatísticas).
    const results = await Promise.allSettled(
      state.books.map((b) => apiJSON('/api/books/' + b.id + '/progress')));
    state.progressByBook = {};
    results.forEach((r, i) => {
      if (r.status === 'fulfilled' && r.value) state.progressByBook[state.books[i].id] = r.value;
    });
    renderBooks();
  } catch (e) { toast('Falha ao carregar a biblioteca: ' + e.message); }
}
async function uploadFile(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith('.epub')) { toast('Só arquivos .epub.'); return; }
  $('upload-status').textContent = 'Enviando ' + file.name + '…';
  const form = new FormData();
  form.append('file', file);
  try {
    const created = await apiJSON('/api/books', { method: 'POST', body: form });
    $('upload-status').textContent = '✓ ' + (created.title || created.file_hash.slice(0, 12)) + ' adicionado.';
    $('epub-file').value = '';
    await loadBooks();
  } catch (e) {
    $('upload-status').textContent = 'Falha no upload: ' + e.message;
  }
}

/* ---------------- preferências de leitura ---------------- */
function loadPrefs(bookId) {
  let prefs = Object.assign({}, DEFAULT_PREFS);
  try {
    const g = JSON.parse(localStorage.getItem(PREFS_GLOBAL) || '{}');
    prefs = Object.assign(prefs, g);
    const per = JSON.parse(localStorage.getItem('leitor_epub_prefs_' + bookId) || '{}');
    prefs = Object.assign(prefs, per);
  } catch (_) { /* prefs corrompidas: usa o padrão */ }
  return prefs;
}
function savePrefs() {
  if (!state.book) return;
  try {
    localStorage.setItem(PREFS_GLOBAL, JSON.stringify(state.prefs));
    localStorage.setItem('leitor_epub_prefs_' + state.book.book.id, JSON.stringify(state.prefs));
  } catch (_) { /* armazenamento indisponível */ }
}
function applyPrefs() {
  const p = state.prefs;
  document.documentElement.dataset.theme = p.theme;
  const content = $('page-content');
  const fonts = { serif: "Georgia, 'Times New Roman', serif", sans: 'system-ui, sans-serif', mono: 'ui-monospace, Consolas, monospace' };
  content.style.setProperty('--reader-font', fonts[p.font] || fonts.serif);
  content.style.setProperty('--reader-size', p.size + 'px');
  content.style.setProperty('--reader-lh', String(p.lineHeight));
  content.style.setProperty('--reader-margin', p.margin + 'px');
  content.classList.toggle('justify', !!p.justify);
  content.classList.toggle('paginated', p.mode === 'paginated');
  $('reading-container').classList.toggle('scroll-mode', p.mode === 'scroll');
  $('font-size').value = String(p.size);
  $('font-size-value').textContent = p.size + 'px';
  $('line-height').value = String(p.lineHeight);
  $('line-height-value').textContent = String(p.lineHeight);
  $('margin').value = String(p.margin);
  $('margin-value').textContent = p.margin + 'px';
  $('font-family').value = p.font;
  $('justify').checked = !!p.justify;
  document.querySelectorAll('#theme-seg button').forEach((b) =>
    b.classList.toggle('active', b.dataset.theme === p.theme));
  document.querySelectorAll('#mode-seg button').forEach((b) =>
    b.classList.toggle('active', b.dataset.mode === p.mode));
}

/* ---------------- renderização de blocos JSONB (DOM API) ---------------- */
function renderRuns(parent, runs) {
  for (const run of runs || []) {
    const text = run.text || '';
    if (!text) continue;
    let node = document.createTextNode(text);
    const styles = (run.style || '').split(',').filter(Boolean);
    for (const s of styles) {
      let wrap = null;
      if (s === 'bold') wrap = document.createElement('strong');
      else if (s === 'italic') wrap = document.createElement('em');
      else if (s === 'code') wrap = document.createElement('code');
      else if (s === 'underline') wrap = document.createElement('u');
      else if (s === 'strike') wrap = document.createElement('s');
      if (wrap) { wrap.appendChild(node); node = wrap; }
    }
    if (run.href && run.href.startsWith('#')) {
      const a = document.createElement('a');
      a.href = run.href;
      a.appendChild(node);
      a.addEventListener('click', (ev) => {
        ev.preventDefault();
        const target = document.getElementById(run.href.slice(1));
        if (target) target.scrollIntoView({ behavior: 'smooth' });
      });
      node = a;
    }
    parent.appendChild(node);
  }
}
async function loadChapterImage(img, href) {
  try {
    const blob = await apiBlob('/api/books/' + state.book.book.id + '/asset?href=' + encodeURIComponent(href));
    const url = URL.createObjectURL(blob);
    state.objectUrls.push(url);
    img.src = url;
    img.addEventListener('load', () => { if (state.prefs.mode === 'paginated') computePagination(); });
  } catch (_) {
    img.alt = img.alt || '[imagem indisponível]';
  }
}
function renderBlock(block, parent) {
  switch (block.type) {
    case 'heading': {
      const level = Math.min(6, Math.max(1, block.level || 2));
      const h = document.createElement('h' + level);
      renderRuns(h, block.runs);
      parent.appendChild(h);
      break;
    }
    case 'paragraph': {
      const p = document.createElement('p');
      renderRuns(p, block.runs);
      parent.appendChild(p);
      break;
    }
    case 'list': {
      const list = document.createElement(block.ordered ? 'ol' : 'ul');
      for (const itemRuns of block.items || []) {
        const li = document.createElement('li');
        renderRuns(li, itemRuns);
        list.appendChild(li);
      }
      parent.appendChild(list);
      break;
    }
    case 'blockquote': {
      const q = document.createElement('blockquote');
      for (const inner of block.blocks || []) renderBlock(inner, q);
      parent.appendChild(q);
      break;
    }
    case 'pre': {
      const pre = document.createElement('pre');
      pre.textContent = block.text || '';
      parent.appendChild(pre);
      break;
    }
    case 'image': {
      const img = document.createElement('img');
      img.alt = block.alt || '';
      if (block.title) img.title = block.title;
      parent.appendChild(img);
      if (block.href) loadChapterImage(img, block.href);
      break;
    }
    case 'hr':
      parent.appendChild(document.createElement('hr'));
      break;
    default:
      if (block.runs) {
        const p = document.createElement('p');
        renderRuns(p, block.runs);
        parent.appendChild(p);
      }
  }
}
function renderBlocks(blocks) {
  const content = $('page-content');
  clearChildren(content);
  for (const b of blocks || []) renderBlock(b, content);
}

/* ---------------- fallback HTML sanitizado (iframe sandbox) ---------------- */
async function loadChapterFallback(index) {
  const frame = $('fallback-frame');
  const content = $('page-content');
  content.hidden = true;
  frame.hidden = false;
  try {
    const res = await api('/api/books/' + state.book.book.id + '/content/' + index);
    let html = await res.text();
    // Reescreve os src de asset para blob URLs com auth (o iframe não
    // envia Authorization sozinho). O HTML já vem sanitizado (bleach).
    const hrefs = [...new Set([...html.matchAll(/\/api\/books\/[^"']+\/asset\?href=([^"']+)/g)].map((m) => m[1]))];
    for (const enc of hrefs) {
      try {
        const blob = await apiBlob('/api/books/' + state.book.book.id + '/asset?href=' + enc);
        const url = URL.createObjectURL(blob);
        state.objectUrls.push(url);
        html = html.split('/api/books/' + state.book.book.id + '/asset?href=' + enc).join(url);
      } catch (_) { /* imagem fica quebrada; o texto continua legível */ }
    }
    frame.srcdoc = html;
  } catch (e) {
    frame.srcdoc = '<p>Não foi possível carregar este capítulo.</p>';
  }
  state.totalPages = 1;
  state.pageIndex = 0;
  updateChrome();
}

/* ---------------- paginação por colunas ---------------- */
function pageWidth() {
  const content = $('page-content');
  const style = getComputedStyle(content);
  const col = content.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
  return Math.max(1, col + COLUMN_GAP);
}
function computePagination() {
  if (state.prefs.mode !== 'paginated' || !state.hasContent) { state.totalPages = 1; updateChrome(); return; }
  const content = $('page-content');
  content.style.setProperty('--page-width', (pageWidth() - COLUMN_GAP) + 'px');
  state.totalPages = Math.max(1, Math.ceil(content.scrollWidth / pageWidth()));
  state.pageIndex = Math.min(state.pageIndex, state.totalPages - 1);
  content.style.transform = 'translateX(' + (-state.pageIndex * pageWidth()) + 'px)';
  updateChrome();
}
function goToPage(page, save = true) {
  if (state.prefs.mode !== 'paginated') return false;
  const target = Math.max(0, Math.min(page, state.totalPages - 1));
  if (target === state.pageIndex && page !== 0) return false;
  state.pageIndex = target;
  $('page-content').style.transform = 'translateX(' + (-target * pageWidth()) + 'px)';
  updateChrome();
  if (save) scheduleSaveProgress();
  return true;
}
function nextPage() {
  if (state.prefs.mode === 'scroll') { $('reading-container').scrollBy({ top: window.innerHeight * 0.8, behavior: 'smooth' }); return; }
  if (!goToPage(state.pageIndex + 1)) nextChapter();
}
function prevPage() {
  if (state.prefs.mode === 'scroll') { $('reading-container').scrollBy({ top: -window.innerHeight * 0.8, behavior: 'smooth' }); return; }
  if (!goToPage(state.pageIndex - 1)) prevChapter();
}

/* ---------------- capítulos / progresso ---------------- */
function chapterTitle(index) {
  const c = state.chapters[index];
  if (c && c.title) return c.title;
  return 'Capítulo ' + (index + 1);
}
function updateChrome() {
  const count = state.chapters.length || state.book.spine.length;
  $('chapter-title').textContent = chapterTitle(state.chapterIndex);
  $('chapter-counter').textContent = state.prefs.mode === 'paginated'
    ? 'Cap. ' + (state.chapterIndex + 1) + ' / ' + count + ' · pág. ' + (state.pageIndex + 1) + ' / ' + state.totalPages
    : 'Cap. ' + (state.chapterIndex + 1) + ' / ' + count;
  $('prev-chapter').disabled = state.chapterIndex === 0 && state.pageIndex === 0;
  $('next-chapter').disabled = state.chapterIndex >= count - 1;
  const frac = state.prefs.mode === 'paginated'
    ? (state.pageIndex + 1) / Math.max(1, state.totalPages)
    : scrollFraction();
  const pct = count ? Math.round(((state.chapterIndex + frac) / count) * 100) : 0;
  $('progress-fill').style.width = Math.min(100, pct) + '%';
  $('progress-text').textContent = Math.min(100, pct) + '%';
  document.querySelectorAll('#toc-list a').forEach((a) => {
    a.classList.toggle('active', Number(a.dataset.spineIndex) === state.chapterIndex);
  });
  renderAnnotations();
}
function scrollFraction() {
  const c = $('reading-container');
  const max = c.scrollHeight - c.clientHeight;
  return max > 0 ? c.scrollTop / max : 0;
}
async function loadChapter(index, opts = {}) {
  const count = state.chapters.length || state.book.spine.length;
  if (index < 0 || index >= count) return;
  revokeObjectUrls();
  state.chapterIndex = index;
  state.pageIndex = opts.pageIndex || 0;
  $('fallback-frame').hidden = true;
  $('page-content').hidden = false;
  $('page-content').style.transform = '';
  if (state.hasContent) {
    try {
      const data = await apiJSON('/api/books/' + state.book.book.id + '/chapter/' + index);
      renderBlocks(data.blocks);
      requestAnimationFrame(() => {
        computePagination();
        if (opts.pageIndex) goToPage(opts.pageIndex, false);
        else if (opts.scrollPosition && state.prefs.mode === 'scroll') {
          const c = $('reading-container');
          c.scrollTop = opts.scrollPosition * (c.scrollHeight - c.clientHeight);
        }
        updateChrome();
      });
    } catch (e) {
      toast('Falha ao carregar o capítulo: ' + e.message);
      // Sem JSONB legível, tenta o fallback HTML sanitizado.
      await loadChapterFallback(index);
    }
  } else {
    await loadChapterFallback(index);
  }
  updateChrome();
  scheduleSaveProgress();
}
function nextChapter() { if (state.chapterIndex < (state.chapters.length || 1) - 1) loadChapter(state.chapterIndex + 1); }
function prevChapter() { if (state.chapterIndex > 0) loadChapter(state.chapterIndex - 1); }

const scheduleSaveProgress = debounce(() => {
  if (!state.book) return;
  const body = {
    spine_index: state.chapterIndex,
    page_index: state.prefs.mode === 'paginated' ? state.pageIndex : 0,
    scroll_position: state.prefs.mode === 'scroll' ? scrollFraction() : 0,
  };
  apiJSON('/api/books/' + state.book.book.id + '/progress', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then((p) => { state.progressByBook[state.book.book.id] = p; })
    .catch(() => { /* progresso é best-effort; não interrompe a leitura */ });
}, 800);

async function openBook(bookId) {
  try {
    const data = await apiJSON('/api/books/' + bookId);
    state.book = data;
    state.hasContent = !!data.book.has_content;
    state.prefs = loadPrefs(bookId);
    applyPrefs();
    $('reader-title').textContent = data.book.title || 'Sem título';
    $('reader-author').textContent = data.book.creator || '';
    try {
      const ch = await apiJSON('/api/books/' + bookId + '/chapters');
      state.chapters = ch.chapters || [];
    } catch (_) { state.chapters = []; }
    if (!state.chapters.length) {
      state.chapters = (data.spine || []).map((s, i) => ({ index: i, id: '', href: s.href, title: '' }));
    }
    try {
      state.annotations = await apiJSON('/api/books/' + bookId + '/annotations');
    } catch (_) { state.annotations = []; }
    renderToc(data.toc || []);
    showView('reader');
    let progress = null;
    try { progress = await apiJSON('/api/books/' + bookId + '/progress'); } catch (_) { /* sem progresso */ }
    const start = progress ? progress.spine_index : 0;
    await loadChapter(Math.min(start, state.chapters.length - 1), {
      pageIndex: progress ? progress.page_index : 0,
      scrollPosition: progress ? progress.scroll_position : 0,
    });
    if (window.innerWidth > 900) $('toc-sidebar').classList.add('open');
  } catch (e) { toast('Falha ao abrir o livro: ' + e.message); }
}
function closeReader() {
  scheduleSaveProgress.flush ? scheduleSaveProgress.flush() : null;
  state.book = null;
  revokeObjectUrls();
  showView('library');
  renderBooks();
}

/* ---------------- sumário ---------------- */
function spineIndexForHref(href) {
  if (!href) return -1;
  const clean = href.split('#')[0];
  return state.chapters.findIndex((c) => (c.href || '').split('#')[0] === clean);
}
function renderToc(entries) {
  const nav = $('toc-list');
  clearChildren(nav);
  const build = (items, parent) => {
    const ul = document.createElement('ul');
    for (const e of items) {
      const li = document.createElement('li');
      const a = document.createElement('a');
      a.href = '#';
      a.textContent = e.label || e.href || 'Sem título';
      const idx = spineIndexForHref(e.href);
      a.dataset.spineIndex = String(idx);
      a.addEventListener('click', (ev) => {
        ev.preventDefault();
        if (idx >= 0) loadChapter(idx);
        if (window.innerWidth <= 900) $('toc-sidebar').classList.remove('open');
      });
      li.appendChild(a);
      if (e.children && e.children.length) build(e.children, li);
      ul.appendChild(li);
    }
    parent.appendChild(ul);
  };
  build(entries, nav);
}

/* ---------------- anotações ---------------- */
function renderAnnotations() {
  const list = $('annotation-list');
  clearChildren(list);
  const mine = (state.annotations || []).filter((a) => a.spine_index === state.chapterIndex);
  $('annotation-empty').hidden = mine.length > 0;
  for (const a of mine) {
    const li = document.createElement('li');
    if (a.text_excerpt) li.appendChild(el('blockquote', null, '“' + a.text_excerpt + '”'));
    if (a.note) li.appendChild(el('p', 'ann-note', a.note));
    const del = el('button', 'btn btn-ghost btn-small ann-del', 'Excluir');
    del.type = 'button';
    del.addEventListener('click', async () => {
      try {
        await api('/api/annotations/' + a.id, { method: 'DELETE' });
        state.annotations = state.annotations.filter((x) => x.id !== a.id);
        renderAnnotations();
      } catch (e) { toast('Falha ao excluir: ' + e.message); }
    });
    li.appendChild(del);
    list.appendChild(li);
  }
}
async function createAnnotation(excerpt, note) {
  try {
    const created = await apiJSON('/api/books/' + state.book.book.id + '/annotations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ spine_index: state.chapterIndex, text_excerpt: excerpt, note: note || null, color: 'yellow' }),
    });
    state.annotations.push(created);
    renderAnnotations();
    toast('Anotação salva.');
  } catch (e) { toast('Falha ao salvar anotação: ' + e.message); }
}

/* ---------------- eventos ---------------- */
function wireEvents() {
  $('tab-login').addEventListener('click', () => setAuthMode('login'));
  $('tab-register').addEventListener('click', () => setAuthMode('register'));
  $('auth-form').addEventListener('submit', handleAuth);
  $('logout-btn').addEventListener('click', logout);
  $('back-btn').addEventListener('click', closeReader);
  $('search').addEventListener('input', debounce(renderBooks, 200));
  $('sort').addEventListener('change', renderBooks);
  $('epub-file').addEventListener('change', (ev) => uploadFile(ev.target.files[0]));
  const zone = $('upload-zone');
  zone.addEventListener('dragover', (ev) => { ev.preventDefault(); zone.classList.add('drag'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('drag'));
  zone.addEventListener('drop', (ev) => {
    ev.preventDefault();
    zone.classList.remove('drag');
    uploadFile(ev.dataTransfer.files[0]);
  });

  $('prev-chapter').addEventListener('click', () => { prevChapter(); });
  $('next-chapter').addEventListener('click', () => { nextChapter(); });
  $('toc-btn').addEventListener('click', () => {
    $('toc-sidebar').classList.toggle('open');
    $('settings-panel').classList.remove('open');
  });
  $('toc-close').addEventListener('click', () => $('toc-sidebar').classList.remove('open'));
  $('settings-btn').addEventListener('click', () => {
    const p = $('settings-panel');
    p.hidden = !p.hidden;
    p.classList.toggle('open', !p.hidden);
  });
  $('settings-close').addEventListener('click', () => {
    $('settings-panel').hidden = true;
    $('settings-panel').classList.remove('open');
  });
  $('bookmark-btn').addEventListener('click', () => {
    createAnnotation(chapterTitle(state.chapterIndex),
      'Marcador — ' + (state.prefs.mode === 'paginated'
        ? 'página ' + (state.pageIndex + 1) + ' de ' + state.totalPages
        : 'posição ' + Math.round(scrollFraction() * 100) + '%'));
  });

  // Configurações
  document.querySelectorAll('#theme-seg button').forEach((b) =>
    b.addEventListener('click', () => { state.prefs.theme = b.dataset.theme; applyPrefs(); savePrefs(); }));
  document.querySelectorAll('#mode-seg button').forEach((b) =>
    b.addEventListener('click', () => {
      state.prefs.mode = b.dataset.mode;
      applyPrefs(); savePrefs();
      $('page-content').style.transform = '';
      computePagination();
      scheduleSaveProgress();
    }));
  $('font-family').addEventListener('change', (ev) => { state.prefs.font = ev.target.value; applyPrefs(); savePrefs(); computePagination(); });
  $('font-size').addEventListener('input', (ev) => { state.prefs.size = Number(ev.target.value); applyPrefs(); savePrefs(); computePagination(); });
  $('line-height').addEventListener('input', (ev) => { state.prefs.lineHeight = Number(ev.target.value); applyPrefs(); savePrefs(); computePagination(); });
  $('margin').addEventListener('input', (ev) => { state.prefs.margin = Number(ev.target.value); applyPrefs(); savePrefs(); computePagination(); });
  $('justify').addEventListener('change', (ev) => { state.prefs.justify = ev.target.checked; applyPrefs(); savePrefs(); });

  // Teclado
  document.addEventListener('keydown', (ev) => {
    if ($('view-reader').hidden) return;
    const tag = (ev.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'select' || tag === 'textarea') return;
    if (ev.key === 'ArrowRight') { ev.preventDefault(); nextPage(); }
    else if (ev.key === 'ArrowLeft') { ev.preventDefault(); prevPage(); }
  });

  // Swipe (mobile)
  let touchX = null;
  const container = $('reading-container');
  container.addEventListener('touchstart', (ev) => { touchX = ev.touches[0].clientX; }, { passive: true });
  container.addEventListener('touchend', (ev) => {
    if (touchX === null) return;
    const dx = ev.changedTouches[0].clientX - touchX;
    touchX = null;
    if (Math.abs(dx) > 50) { if (dx < 0) nextPage(); else prevPage(); }
  }, { passive: true });

  // Rolagem (modo scroll): salva progresso + esconde barra de seleção
  container.addEventListener('scroll', debounce(() => {
    if (state.prefs && state.prefs.mode === 'scroll') { updateChrome(); scheduleSaveProgress(); }
  }, 300));

  // Seleção de texto -> botão "Anotar seleção"
  document.addEventListener('selectionchange', debounce(() => {
    const bar = $('selection-bar');
    const sel = window.getSelection();
    if ($('view-reader').hidden || !sel || sel.isCollapsed || sel.toString().trim().length < 2) {
      bar.hidden = true;
      return;
    }
    const range = sel.getRangeAt(0);
    const content = $('page-content');
    if (!content.contains(range.commonAncestorContainer)) { bar.hidden = true; return; }
    const rect = range.getBoundingClientRect();
    bar.style.left = Math.min(window.innerWidth - 170, Math.max(8, rect.left)) + 'px';
    bar.style.top = Math.max(60, rect.top - 44) + 'px';
    bar.hidden = false;
  }, 150));
  $('annotate-selection-btn').addEventListener('click', () => {
    const sel = window.getSelection();
    const excerpt = sel ? sel.toString().trim().slice(0, 500) : '';
    if (!excerpt) return;
    const note = window.prompt('Nota para este trecho (opcional):', '');
    if (note === null) return; // cancelou
    createAnnotation(excerpt, note);
    sel.removeAllRanges();
    $('selection-bar').hidden = true;
  });

  // Recomputa a paginação ao redimensionar (mantém a página atual)
  window.addEventListener('resize', debounce(() => {
    if (!$('view-reader').hidden && state.prefs && state.prefs.mode === 'paginated') computePagination();
  }, 200));
}

/* ---------------- boot ---------------- */
wireEvents();
if (state.token) enterApp();
else showView('auth');
