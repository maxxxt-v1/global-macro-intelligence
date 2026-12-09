'use strict';
(() => {
  const CATEGORIES = ['文', '體', '藝', '醫', '科', '經', 'Fashion'];
  const LABELS = {'文':'文化觀察','體':'體育脈動','藝':'藝術現場','醫':'醫療健康','科':'科技前沿','經':'經濟動向','Fashion':'Fashion焦點'};
  const ENGLISH = {'文':'CULTURE','體':'SPORT','藝':'ART','醫':'HEALTH','科':'TECHNOLOGY','經':'ECONOMY','Fashion':'FASHION'};
  const SOURCE_TYPES = ['官方權威媒體', '社交媒體熱話'];
  const STATUS_LABELS = {demo:'示例（未連線）',live:'真實快照',ok:'正常',success:'成功',successful:'成功',completed:'已完成',ready:'已完成',partial:'部分成功',degraded:'部分來源異常',error:'失敗',failed:'失敗',failure:'失敗',disabled:'未啟用',unavailable:'不可用',fallback:'備援規則',not_configured:'未設定',skipped:'未執行',cached:'保留快照',verified:'已核實',unconfirmed:'未確認',unknown:'未知',rule_based:'規則評分',rules_only:'規則評分',enabled:'已設定',not_requested:'未要求使用',pending:'尚待處理'};
  Object.assign(STATUS_LABELS, {"needs_key": "需要金鑰", "no_candidates": "沒有合時候選", "retained": "保留上次快照", "stale": "資料陳舊", "ok": "正常", "partial": "部分成功", "degraded": "部分來源異常", "error": "失敗", "unavailable": "不可用", "skipped": "未執行", "demo": "介面示例", "lookup_error": "查詢失敗", "needs_review": "需要覆核", "not_applicable": "不適用"});
  const CHANNEL_LABELS = {"rss": "權威 RSS", "google_news": "Google News 聚合", "trends": "Google 趨勢樣本", "social_search": "Threads／Instagram 公開熱門搜尋樣本", "reddit": "Reddit 社群樣本", "hn": "Hacker News 社群樣本", "youtube": "YouTube 分類榜樣本"};
  const REGION_LABELS = {"global": "全球", "HK": "香港", "US": "美國", "GB": "英國", "JP": "日本", "TW": "台灣", "SG": "新加坡", "Asia/HK": "亞洲／香港"};
  const channelLabel = value => CHANNEL_LABELS[value] || value || "未分類";
  const regionLabel = value => REGION_LABELS[value] || value || "地區未提供";
  const $ = id => document.getElementById(id);
  const str = value => value == null ? '' : String(value);
  const object = value => value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  const array = value => Array.isArray(value) ? value : [];
  const statusLabel = value => STATUS_LABELS[str(value)] || str(value) || '未提供';
  const validDate = value => {
    if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
    const parsed = new Date(value + 'T00:00:00Z');
    return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
  };
  function safeURL(value) {
    if (typeof value !== 'string' || !/^https?:\/\//i.test(value.trim())) return null;
    try {
      const url = new URL(value.trim());
      return ['https:', 'http:'].includes(url.protocol) ? url.href : null;
    } catch (_) { return null; }
  }
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = str(text);
    return node;
  }
  function link(url, text, className = '') {
    const href = safeURL(url);
    const node = el(href ? 'a' : 'span', className, text);
    if (href) { node.href = href; node.target = '_blank'; node.rel = 'noopener noreferrer'; }
    return node;
  }
  function timestamp(value, full = false) {
    if (!value) return '尚無紀錄';
    const text = str(value);
    const date = new Date(text);
    if (!Number.isFinite(date.getTime())) return text;
    if (!full) return text.slice(0, 10);
    return new Intl.DateTimeFormat('zh-TW', {timeZone:'Asia/Hong_Kong',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(date).replace(/\//g, '.') + ' HKT';
  }
  function time(value, full = false) {
    const node = el('time', '', timestamp(value, full));
    if (value) node.dateTime = str(value);
    return node;
  }
  function setText(id, value) { const node = $(id); if (node) node.textContent = str(value); }
  function displayNotice(node, text, error = false) {
    node.textContent = str(text);
    node.classList.toggle('hidden', !text);
    node.classList.toggle('notice--error', error);
  }
  let raw;
  try { raw = JSON.parse($('snapshot-data').textContent); }
  catch (_) { displayNotice($('request-message'), '快照格式無法讀取。已保留頁面原有內容，請稍後重新讀取。', true); return; }
  function validateSnapshot(value) {
    if (!value || typeof value !== 'object' || Array.isArray(value) || !value.meta || typeof value.meta !== 'object' || !Array.isArray(value.cards)) throw new Error('快照格式不完整');
    if (!['live', 'demo'].includes(value.meta.mode)) throw new Error('快照模式不明');
    if (value.cards.some(card => !card || typeof card !== 'object' || Array.isArray(card))) throw new Error('情報格式不完整');
    return value;
  }
  try { validateSnapshot(raw); }
  catch (error) { displayNotice($('request-message'), error.message + '。已保留頁面原有內容。', true); return; }
  const state = {snapshot:raw, cards:[], category:'all', sources:new Set(SOURCE_TYPES), query:'', edition:'latest', history:[], busy:false, controller:null, request:0};
  function selectedCards(snapshot) {
    const counts = Object.fromEntries(CATEGORIES.map(category => [category, 0]));
    return snapshot.cards.filter(card => CATEGORIES.includes(card.category) && counts[card.category]++ < 2);
  }
  state.cards = selectedCards(raw);
  document.documentElement.classList.remove('no-js');
  document.documentElement.classList.add('js');

  function renderCard(card, demo) {
    const ownership = object(card.ownership);
    const intent = object(card.capital_intent);
    const evidence = array(ownership.evidence).map(object);
    const article = el('article', 'news-card' + (card.category === '文' ? ' news-card--lead' : ''));
    article.dataset.category = str(card.category);
    article.dataset.source = str(card.source_type);
    article.dataset.cardId = str(card.id);
    const top = el('div', 'card-topline');
    top.append(el('span', 'source-pill' + (card.source_type === '社交媒體熱話' ? ' source-pill--social' : ''), card.source_type || '來源未分類'));
    const score = el('span', 'score');
    const number = Number(card.score);
    const scoreText = Number.isFinite(number) && card.score != null ? String(Math.min(10, Math.max(0, number))) : '—';
    score.setAttribute('aria-label', `重要性 ${scoreText} 分，滿分 10 分`);
    score.append(el('strong', '', scoreText), el('span', '', '/10'));
    top.append(score);
    const title = el('h3'); title.append(link(card.url, card.title || '未提供標題', 'headline-link'));
    const byline = el('div', 'card-byline');
    const divider = el('span', 'byline-divider'); divider.setAttribute('aria-hidden','true');
    byline.append(el('span', '', regionLabel(card.region)), divider, card.published_at ? time(card.published_at) : el('span', '', '日期未提供'));
    if (demo) byline.append(el('span', 'demo-tag', '假設情境'));
    const why = el('div', 'why-block');
    why.append(el('span', 'small-label', '為何值得看 · AI 判斷'), el('p', '', card.why || '尚未提供入選理由。'));
    const ownershipBlock = el('div', 'context-block');
    const ownershipHeader = el('div', 'context-heading');
    const verified = ['verified', 'confirmed'].includes(ownership.status);
    ownershipHeader.append(el('h4', '', '背後勢力／母公司'), el('span', 'verification-label', demo || ownership.status === 'demo' ? '示例・未核實' : verified ? '已核實' : '未確認'));
    ownershipBlock.append(ownershipHeader, el('p', '', ownership.label || '未確認母公司或控制關係。'));
    if (array(ownership.chain).length) ownershipBlock.append(el('p', 'ownership-chain', ownership.chain.map(str).join(' → ')));
    const details = el('details', 'evidence-details');
    const summary = el('summary', '', '核實依據 '); summary.append(el('span', '', evidence.length));
    const body = el('div', 'evidence-body');
    if (!evidence.length) body.append(el('p', '', '尚無可追溯的持股證據。'));
    evidence.forEach(item => {
      body.append(el('blockquote', '', item.quote || '來源未附引文。'));
      const row = el('div', 'evidence-meta'); row.append(link(item.url, '查看依據 ↗'));
      if (item.as_of) row.append(time(item.as_of));
      body.append(row);
    });
    details.append(summary, body); ownershipBlock.append(details);
    const intentBlock = el('div', 'context-block intent-block');
    const intentHeader = el('div', 'context-heading');
    const unknownIntent = ['unavailable','unknown','unconfirmed'].includes(intent.status) || !intent.text;
    intentHeader.append(el('h4', '', '微動作資本意圖'), el('span', 'verification-label', demo || intent.status === 'demo' ? '示例推論' : unknownIntent ? '未確認' : '推論'));
    intentBlock.append(intentHeader, el('p', '', intent.text || '未確認；尚無足夠資料判斷資本意圖。'));
    const footer = el('div', 'card-footer');
    footer.append(el('span', 'source-name', card.source_name || '來源未提供'), link(card.url, demo ? '示例來源頁 ↗' : '閱讀原文 ↗', 'source-link'));
    article.append(top, title, byline, el('p', 'card-summary', card.summary || '尚未提供摘要。'), why, ownershipBlock, intentBlock, footer);
    return article;
  }
  function renderSections() {
    const fragment = document.createDocumentFragment();
    CATEGORIES.forEach((category, index) => {
      const section = el('section', 'news-section'); section.id = 'section-' + category; section.dataset.category = category;
      section.setAttribute('aria-labelledby', 'heading-' + category);
      const heading = el('div', 'section-heading'); const headingLeft = el('div');
      const h2 = el('h2', '', LABELS[category]); h2.id = 'heading-' + category;
      headingLeft.append(el('span', 'section-number', String(index + 1).padStart(2, '0')), h2, el('span', 'section-english', ENGLISH[category]));
      const sectionTotal = el('span', 'section-total'); const count = el('span', '', '0'); count.dataset.sectionCount = '';
      sectionTotal.append(count, document.createTextNode(' 則')); heading.append(headingLeft, sectionTotal);
      const cards = state.cards.filter(card => card.category === category);
      const container = el('div', 'section-cards' + (cards.length === 1 ? ' single-card' : ''));
      cards.forEach(card => container.append(renderCard(card, state.snapshot.meta.mode === 'demo')));
      const empty = el('div', 'section-empty');
      const rule = el('span', 'empty-rule'); rule.setAttribute('aria-hidden', 'true');
      empty.append(rule, el('p', '', LABELS[category] + '目前沒有可用卡片。'), el('span', '', '正常 7 分以上；沒有時使用 5–6 分備援資訊。'));
      section.append(heading, container, empty); fragment.append(section);
    });
    $('sections-container').replaceChildren(fragment);
  }
  function searchable(card) {
    const ownership = object(card.ownership), intent = object(card.capital_intent);
    return [card.title, card.summary, card.why, card.source_name, card.source_type, card.region, LABELS[card.category], ownership.label, ...array(ownership.chain), intent.text].map(str).join(' ').toLocaleLowerCase('zh-TW');
  }
  function matching(card) { return state.sources.has(card.source_type) && (!state.query || searchable(card).includes(state.query)); }
  function applyFilters() {
    const matches = state.cards.filter(matching);
    const visible = matches.filter(card => state.category === 'all' || card.category === state.category);
    document.querySelectorAll('.category-tab').forEach(button => {
      const active = button.dataset.category === state.category;
      button.classList.toggle('active', active); button.setAttribute('aria-pressed', String(active));
      const count = button.dataset.category === 'all' ? matches.length : matches.filter(card => card.category === button.dataset.category).length;
      button.querySelector('.tab-count').textContent = str(count);
    });
    document.querySelectorAll('.source-filter').forEach(button => {
      const active = state.sources.has(button.dataset.source);
      button.classList.toggle('active', active); button.setAttribute('aria-pressed', String(active));
    });
    document.querySelectorAll('.news-section').forEach(section => {
      const category = section.dataset.category;
      section.classList.toggle('hidden', state.category !== 'all' && state.category !== category);
      const categoryCards = state.cards.filter(card => card.category === category);
      const nodes = section.querySelectorAll('.news-card');
      nodes.forEach((node, index) => node.classList.toggle('hidden', !matching(categoryCards[index])));
      const count = matches.filter(card => card.category === category).length;
      section.querySelector('[data-section-count]').textContent = str(count);
      const empty = section.querySelector('.section-empty'); empty.classList.toggle('hidden', count > 0);
      empty.querySelector('p').textContent = categoryCards.length ? '目前篩選下沒有符合的' + LABELS[category] + '。' : LABELS[category] + '目前沒有可用卡片。';
      empty.querySelector('span:last-child').textContent = categoryCards.length ? '可調整來源或搜尋條件。' : '正常 7 分以上；沒有時使用 5–6 分備援資訊。';
      section.querySelector('.section-cards').classList.toggle('single-card', count <= 1);
    });
    const readingCount = $('reading-count');
    readingCount.replaceChildren(document.createTextNode('正在閱讀 '), el('strong', '', visible.length), document.createTextNode(' / ' + state.cards.length + ' 則入選情報'));
    const filtered = state.category !== 'all' || state.query || state.sources.size !== SOURCE_TYPES.length;
    $('all-empty').classList.toggle('hidden', visible.length > 0);
    setText('all-empty-copy', !state.cards.length ? '目前沒有可呈現的合規來源；下一次採集會繼續補齊各分類，不以虛構內容填充。' : '沒有符合目前條件的情報。試試其他領域、開啟來源，或清除搜尋文字。');
    $('clear-filters').classList.toggle('hidden', !filtered);
  }
  function renderSources() {
    const fragment = document.createDocumentFragment();
    const sources = array(state.snapshot.sources);
    if (!sources.length) fragment.append(el('p', 'panel-note', '此快照尚未提供來源診斷。'));
    sources.forEach(item => {
      const source = object(item), row = el('div', 'source-row'), left = el('div'), right = el('div', 'source-result');
      const name = el('strong'); name.append(link(source.url, source.name || '未命名來源'));
      left.append(name, el('span', '', channelLabel(source.channel) + ' · ' + regionLabel(source.region)));
      if (source.error) left.append(el('p', 'source-error', source.error));
      right.append(el('span', '', statusLabel(source.status)), el('span', '', str(source.count ?? 0) + ' 則'));
      row.append(left, right); fragment.append(row);
    });
    $('sources-list').replaceChildren(fragment);
  }
  function updateHistory(incoming = []) {
    const combined = [...array(incoming), ...state.history].map(object);
    const seen = new Set();
    state.history = combined.filter(item => validDate(item.date) && !seen.has(item.date) && seen.add(item.date)).sort((a,b) => b.date.localeCompare(a.date));
    const select = $('archive-select');
    const fragment = document.createDocumentFragment();
    const latest = el('option', '', '最新快照'); latest.value = 'latest'; fragment.append(latest);
    state.history.forEach(item => { const option = el('option', '', item.date + ' · ' + str(item.count ?? 0) + ' 則'); option.value = item.date; fragment.append(option); });
    if (validDate(state.edition) && !seen.has(state.edition)) { const option = el('option', '', state.edition); option.value = state.edition; fragment.append(option); }
    select.replaceChildren(fragment); select.value = state.edition;
  }
  function freshness() {
    const meta = state.snapshot.meta, demo = meta.mode === 'demo';
    const success = new Date(meta.last_successful_at || '');
    const hasSuccess = Number.isFinite(success.getTime());
    const stale = !demo && hasSuccess && Date.now() - success.getTime() > 36 * 60 * 60 * 1000;
    const label = $('freshness-label');
    label.textContent = demo ? '示例資料' : stale ? '資料可能過時' : hasSuccess ? '成功快照已儲存' : '尚無成功快照';
    label.classList.toggle('is-stale', stale || (!demo && !hasSuccess));
    displayNotice($('stale-warning'), stale ? '最近成功快照已超過 36 小時，資料可能過時。重新讀取只會載入已發布的最新 JSON，不會啟動新聞採集。' : !demo && !hasSuccess ? '尚無成功採集紀錄。下方如有內容，請先查看資料狀態與來源。' : '');
  }
  function renderMeta() {
    const meta = state.snapshot.meta, demo = meta.mode === 'demo';
    $('demo-banner').classList.toggle('hidden', !demo);
    setText('edition-date', validDate(meta.date) ? meta.date.replace(/-/g, '.') : meta.date || '日期待更新');
    $('edition-date').dateTime = str(meta.date);
    setText('mode-label', demo ? '介面示例' : state.edition === 'latest' ? '每日快照' : '歷史快照');
    setText('selected-count', state.cards.length);
    setText('snapshot-state', demo ? '假設情境・非即時新聞' : state.edition === 'latest' ? '已儲存的新聞快照' : '正在閱讀歷史快照');
    setText('last-success', meta.last_successful_at ? timestamp(meta.last_successful_at, true) : demo ? '示例沒有成功採集紀錄' : '尚無成功紀錄');
    $('last-success').dateTime = str(meta.last_successful_at);
    const attemptedAt = meta.attempted_at || meta.generated_at;
    setText('collection-attempt', timestamp(attemptedAt, true)); $('collection-attempt').dateTime = str(attemptedAt);
    setText('diagnostic-status', statusLabel(meta.status)); setText('ai-status', statusLabel(meta.ai_status));
    setText('ai-model', meta.ai_model || '未使用／未提供');
    setText('candidate-count', str(meta.candidate_count ?? 0) + ' / ' + str(meta.selected_count ?? state.cards.length));
    setText('demo-button', demo ? '返回真實快照' : '閱讀示例'); $('demo-button').setAttribute('aria-pressed', String(demo));
    displayNotice($('snapshot-notice'), meta.notice || '');
    document.querySelectorAll('[data-index-count]').forEach(node => { node.textContent = str(state.cards.filter(card => card.category === node.dataset.indexCount).length); });
    freshness();
  }
  function setBusy(busy) {
    state.busy = busy;
    ['reload-button','demo-button','archive-select'].forEach(id => { $(id).disabled = busy; });
    $('reading').setAttribute('aria-busy', String(busy));
    $('reload-button').querySelector('span').textContent = busy ? '讀取中…' : '重新讀取';
  }
  async function loadSnapshot(kind, edition = 'latest') {
    if (kind !== 'demo' && edition !== 'latest' && !validDate(edition)) {
      displayNotice($('request-message'), '日期格式不正確。已保留目前內容。', true); return;
    }
    const path = kind === 'demo' ? './demo.json' : './data/' + (edition === 'latest' ? 'latest' : edition) + '.json';
    const previousEdition = state.edition;
    if (state.controller) state.controller.abort();
    const controller = new AbortController(); state.controller = controller;
    const request = ++state.request;
    setBusy(true); displayNotice($('request-message'), kind === 'demo' ? '正在讀取獨立示例快照…' : '正在讀取已發布的' + (edition === 'latest' ? '最新' : edition + ' ') + '快照…');
    const timeout = window.setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch(path + '?v=' + Date.now(), {cache:'no-store',signal:controller.signal,credentials:'same-origin'});
      if (!response.ok) throw new Error(response.status === 404 ? '這份快照尚未發布' : '快照回應異常（' + response.status + '）');
      const snapshot = validateSnapshot(await response.json());
      if (kind === 'demo' && snapshot.meta.mode !== 'demo') throw new Error('示例檔案未標示示例模式');
      if (kind !== 'demo' && snapshot.meta.mode === 'demo') throw new Error('此路徑尚未提供真實快照；可使用「閱讀示例」');
      if (request !== state.request) return;
      state.snapshot = snapshot; state.cards = selectedCards(snapshot); state.edition = kind === 'demo' ? 'latest' : edition;
      renderSections(); renderMeta(); renderSources(); updateHistory(snapshot.history); applyFilters();
      displayNotice($('request-message'), kind === 'demo' ? '' : '已讀取' + (edition === 'latest' ? '最新' : edition + ' ') + '已發布快照。');
    } catch (error) {
      if (request !== state.request) return;
      $('archive-select').value = previousEdition;
      displayNotice($('request-message'), (error.name === 'AbortError' ? '讀取逾時或已取消' : error.message || '無法讀取快照') + '。已保留目前閱讀內容；請稍後再試。', true);
    } finally { window.clearTimeout(timeout); if (request === state.request) { setBusy(false); state.controller = null; } }
  }
  document.querySelectorAll('.category-tab').forEach(button => button.addEventListener('click', () => { state.category = button.dataset.category; applyFilters(); }));
  document.querySelectorAll('.source-filter').forEach(button => button.addEventListener('click', () => {
    const source = button.dataset.source; if (state.sources.has(source)) state.sources.delete(source); else state.sources.add(source); applyFilters();
  }));
  document.querySelectorAll('.section-index a').forEach(anchor => anchor.addEventListener('click', () => {
    const category = anchor.getAttribute('href').slice('#section-'.length);
    if (state.category !== 'all') { state.category = category; applyFilters(); }
  }));
  $('search-input').addEventListener('input', event => { state.query = event.target.value.trim().toLocaleLowerCase('zh-TW'); applyFilters(); });
  $('clear-filters').addEventListener('click', () => { state.category = 'all'; state.sources = new Set(SOURCE_TYPES); state.query = ''; $('search-input').value = ''; applyFilters(); });
  $('reload-button').addEventListener('click', () => loadSnapshot('live', 'latest'));
  $('demo-button').addEventListener('click', () => loadSnapshot(state.snapshot.meta.mode === 'demo' ? 'live' : 'demo', 'latest'));
  $('archive-select').addEventListener('change', event => loadSnapshot('live', event.target.value));
  $('export-button').addEventListener('click', () => {
    const blob = new Blob([JSON.stringify(state.snapshot, null, 2) + '\n'], {type:'application/json;charset=utf-8'});
    const url = URL.createObjectURL(blob), anchor = el('a');
    anchor.href = url; anchor.download = 'macroeye-' + (validDate(state.snapshot.meta.date) ? state.snapshot.meta.date : 'snapshot') + (state.snapshot.meta.mode === 'demo' ? '-demo' : '') + '.json';
    document.body.append(anchor); anchor.click(); anchor.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  // The first paint is Jinja-rendered; JavaScript enhances rather than supplies it.
  renderMeta(); renderSources(); updateHistory(raw.history); applyFilters();
  window.setInterval(freshness, 60000);
})();
