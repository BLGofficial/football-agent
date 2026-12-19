/* D3VIG Football Analyzer • SKILL.MD & API-Football — PWA Клиентско приложение (100% Български • Евро €) */

const CURRENCY = "€";
// The server gives the model only the last 8 messages (groq_agent.py, messages_history[-8:]);
// uploading the rest only made every chat request bigger. Change both together.
const CHAT_CONTEXT_MESSAGES = 8;

const state = {
  activeView: "dashboard",
  activeAnalysis: null,
  isAnalyzing: false,
  liveMatches: [],
  inspectedFixture: null,
  chatHistory: [],
  historyItems: [],
  skillMarkdown: "",
  timerInterval: null,
  startTimeMs: 0,
  deferredPwaPrompt: null,
  filterRaf: null,
};

const VIEW_TITLES = {
  dashboard: {
    title: "Табло за Количествен Анализ на Футболни Пазари (+EV)",
    short: "Табло",
    sub: "Работен процес SKILL.MD • Данни и емблеми в реално време от API-Football • Валута: Евро (€)",
  },
  live: {
    title: "Мачове на Живо в Реално Време (API-Football.com)",
    short: "На Живо",
    sub: "Официални емблеми, текущи резултати, статистика на живо, стартови 11 и In-Play +EV анализ",
  },
  chat: {
    title: "Агентен Чат Бокс (Groq ИИ + SKILL.MD)",
    short: "Чат ИИ",
    sub: "Интерактивен количествен консултант и изследовател на футболни мачове в Евро (€)",
  },
  calculator: {
    title: "Квантов Калкулатор (+EV, Модел на Шин, Дъчинг & Диксън–Коулс)",
    short: "Калкулатор",
    sub: "Директни математически симулации по формулите от Стъпка 2 на SKILL.MD в Евро (€)",
  },
  skill: {
    title: "Вграден Skill Файл (SKILL.MD Спецификация)",
    short: "Skill файл",
    sub: "Пълната интегрирана методология от Football Betting Market Analysis Skill.pdf",
  },
  history: {
    title: "Архив на Генерираните Анализи и Доклади",
    short: "Архив",
    sub: "Запазени проучвания на мачове с официални емблеми и +EV разчети в Евро (€)",
  },
  settings: {
    title: "Настройки на Системата и API Ключове (Groq & API-Football)",
    short: "Настройки",
    sub: "Управление на интегрираните ключове, квоти в реално време и банка в Евро (€)",
  },
};

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/* === Motion & navigation helpers ======================================== */
const VIEW_ORDER = ["dashboard", "live", "chat", "calculator", "skill", "history", "settings"];
// Server-rendered tab titles (seo.py), so client navigation matches crawled pages.
const VIEW_DOC_TITLES = (() => {
  try {
    return JSON.parse(document.getElementById("viewTitles")?.textContent || "{}");
  } catch (_) {
    return {};
  }
})();
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

function viewUrl(viewName) {
  return viewName === "dashboard" ? "/" : `/?view=${encodeURIComponent(viewName)}`;
}

function viewFromLocation() {
  const v = new URLSearchParams(window.location.search).get("view");
  return v && VIEW_TITLES[v] ? v : "dashboard";
}

let displayTransitionSupport;
/** Firefox parses allow-discrete but cannot transition `display`; probe the real behaviour. */
function canTransitionDisplay() {
  if (displayTransitionSupport !== undefined) return displayTransitionSupport;
  if (!window.CSS?.supports?.("transition-behavior", "allow-discrete") || !document.body) return false;
  const probe = document.createElement("div");
  probe.style.cssText = "transition: display 1s allow-discrete !important; display: block;";
  document.body.appendChild(probe);
  getComputedStyle(probe).display;
  probe.style.display = "none";
  displayTransitionSupport = getComputedStyle(probe).display === "block";
  probe.remove();
  return displayTransitionSupport;
}

function isShown(el) {
  return Boolean(el) && !el.classList.contains("hidden") && !el.hasAttribute("data-closing");
}

/** Reveal an overlay; CSS @starting-style animates the entry. */
function showEl(el) {
  if (!el) return;
  el.removeAttribute("data-closing");
  el.classList.remove("hidden");
}

/** Hide an overlay after its exit transition (with a manual path where display can't transition). */
async function hideEl(el) {
  if (!el || el.classList.contains("hidden")) return;
  if (canTransitionDisplay()) {
    el.classList.add("hidden");
    return;
  }
  el.setAttribute("data-closing", "");
  const anims = el.getAnimations({ subtree: true });
  if (anims.length > 0) {
    await Promise.race([Promise.allSettled(anims.map((a) => a.finished)), new Promise((r) => setTimeout(r, 600))]);
  }
  // Skipped when showEl() re-opened the element mid-exit.
  if (el.hasAttribute("data-closing")) {
    el.removeAttribute("data-closing");
    el.classList.add("hidden");
  }
}

function setDrawerOpen(open) {
  const drawer = document.getElementById("quickChatDrawer");
  if (open) showEl(drawer);
  else hideEl(drawer);
  document.getElementById("quickChatDrawerBtn")?.setAttribute("aria-expanded", String(open));
}

/**
 * Animate a container's fresh children in sequence, once per content identity,
 * so re-renders of the same data (bankroll edits, the final stream event) stay still.
 */
function staggerIn(container, key) {
  if (!container) return;
  const play = container.dataset.staggerKey !== String(key);
  container.dataset.staggerKey = String(key);
  container.classList.toggle("stagger-in", play);
  if (play) Array.from(container.children).forEach((c, i) => c.style.setProperty("--i", i));
}

/** Remove an element after a short fade so list deletions don't jump. */
async function fadeOutAndRemove(el) {
  el.classList.add("is-removing");
  const anims = el.getAnimations();
  if (anims.length > 0) {
    await Promise.race([Promise.allSettled(anims.map((a) => a.finished)), new Promise((r) => setTimeout(r, 400))]);
  }
  el.remove();
}

/** Place a blinking caret at the end of the last text block of streamed markdown. */
function appendStreamCaret(root) {
  let tail = root;
  while (tail.lastElementChild && /^(UL|OL|LI|BLOCKQUOTE|DIV|TABLE|TBODY|TR|TD|P|H[1-6])$/.test(tail.lastElementChild.tagName)) {
    tail = tail.lastElementChild;
  }
  const caret = document.createElement("span");
  caret.className = "stream-caret";
  caret.setAttribute("aria-hidden", "true");
  tail.appendChild(caret);
}

/* Writing on every SSE chunk re-parsed the whole text and forced a layout per chunk
   (≈14 s of layout for one long chat answer at 4x CPU throttle); ~11 writes/s still reads as live typing. */
const STREAM_RENDER_MS = 90;

/**
 * Coalesce streamed markdown chunks into at most one render per STREAM_RENDER_MS.
 * @param {HTMLElement[]} targets Elements that all show the same streamed text.
 * @param {() => (void | (() => void))} [beforeWrite] Runs before each write; a returned
 *   function runs after it, so scroll state can be read before the content grows.
 * @returns {{ push: (chunk: string) => void, finish: (finalText?: string) => void, abort: () => void, readonly text: string }}
 */
function createStreamRenderer(targets, beforeWrite) {
  let text = "";
  let scheduled = false;
  let lastRender = 0;
  let done = false;
  const render = (withCaret) => {
    const html = renderMarkdown(text);
    const afterWrite = beforeWrite ? beforeWrite() : null;
    targets.forEach((el) => {
      el.innerHTML = html;
      if (withCaret) appendStreamCaret(el);
    });
    lastRender = performance.now();
    if (typeof afterWrite === "function") afterWrite();
  };
  return {
    push(chunk) {
      text += chunk;
      if (scheduled || done) return;
      scheduled = true;
      const wait = Math.max(0, STREAM_RENDER_MS - (performance.now() - lastRender));
      setTimeout(() => requestAnimationFrame(() => {
        scheduled = false;
        if (!done) render(true);
      }), wait);
    },
    finish(finalText) {
      if (done) return;
      done = true;
      if (typeof finalText === "string") text = finalText;
      render(false);
    },
    /** Stop rendering (error shown in place); a pending frame must not overwrite it. */
    abort() {
      done = true;
    },
    get text() {
      return text;
    },
  };
}

function getTeamMonogram(name) {
  const clean = String(name || "ФК").trim();
  const parts = clean.split(/[\s-]+/).filter(Boolean);
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
  return clean.slice(0, 2).toUpperCase();
}

function buildCrestProxyUrl(logoUrl, teamName) {
  if (logoUrl && String(logoUrl).startsWith("https://")) {
    return `/api/logo-proxy?url=${encodeURIComponent(logoUrl)}`;
  }
  if (teamName) {
    return `/api/logo-proxy?team=${encodeURIComponent(teamName)}`;
  }
  return "";
}

/* ESPN serves 500px PNGs (~120 KB each) for crests shown at 22–68px. Its resizer is on the
   same allow-listed host, so asking for the display size cuts each crest to ~10–15 KB. */
const CREST_PX = { "crest-xs": 64, "crest-sm": 64, "crest-md": 96, "crest-lg": 160 };

/**
 * Rewrites an ESPN team-logo URL to a resized variant; other hosts pass through unchanged.
 * @param {string} logoUrl
 * @param {number} px
 * @returns {string}
 */
function sizedCrestUrl(logoUrl, px) {
  const m = /^https:\/\/a\.espncdn\.com(\/i\/teamlogos\/[^?#]+\.png)$/i.exec(String(logoUrl || ""));
  return m ? `https://a.espncdn.com/combiner/i?img=${m[1]}&w=${px}&h=${px}` : logoUrl;
}

function teamCrestHtml(logoUrl, teamName, sizeClass = "crest-md") {
  const mono = escapeHtml(getTeamMonogram(teamName));
  const px = CREST_PX[sizeClass] || 128;
  const src = buildCrestProxyUrl(sizedCrestUrl(logoUrl, px), teamName);
  if (!src) {
    return `<span class="team-crest ${sizeClass}" title="${escapeHtml(teamName)}"><span class="crest-monogram">${mono}</span></span>`;
  }
  return `<span class="team-crest ${sizeClass}" title="${escapeHtml(teamName)}"><img src="${escapeHtml(src)}" alt="${escapeHtml(teamName)}" width="${px}" height="${px}" loading="lazy" decoding="async" onerror="this.hidden=true;this.nextElementSibling.hidden=false;" /><span class="crest-monogram" hidden>${mono}</span></span>`;
}

function formatInlineMarkdown(text) {
  let raw = String(text ?? "")
    .replace(/\\\[|\\\]|\\\(|\\\)/g, " ")
    .replace(/\\text\{([^}]*)\}/g, "$1")
    .replace(/\\times/g, "×")
    .replace(/\\approx/g, "≈")
    .replace(/\\le/g, "≤")
    .replace(/\\ge/g, "≥");
  let out = escapeHtml(raw);
  out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
  out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/(^|[\s(])\*([^*]+)\*(?=[\s).,!?:;]|$)/g, "$1<em>$2</em>");
  out = out.replace(/(\+\d+[.,]\d+%)/g, '<span class="ev-pos-pill">$1</span>');
  out = out.replace(/(-\d+[.,]\d+%)/g, '<span class="ev-neg-pill">$1</span>');
  return out;
}

function renderMarkdown(mdText) {
  if (!mdText) return "";
  let cleaned = mdText.replace(/^---[\s\S]*?---\n/, "");
  const lines = cleaned.split(/\r?\n/);
  let html = "";
  let inList = false;
  let listTag = "ul";
  let inCodeBlock = false;
  let tableBuffer = [];

  function flushList() {
    if (inList) {
      html += `</${listTag}>`;
      inList = false;
    }
  }

  function flushTable() {
    if (tableBuffer.length === 0) return;
    if (tableBuffer.length < 2) {
      tableBuffer.forEach((r) => {
        html += `<p>${formatInlineMarkdown(r)}</p>`;
      });
      tableBuffer = [];
      return;
    }
    const parseRow = (rowStr) =>
      rowStr
        .trim()
        .replace(/^\|/, "")
        .replace(/\|$/, "")
        .split("|")
        .map((c) => c.trim());

    const headers = parseRow(tableBuffer[0]);
    const isSep = /^[\s|:-]+$/.test(tableBuffer[1]);
    const dataStart = isSep ? 2 : 1;

    html += '<div class="md-table-wrap"><table class="md-table"><thead><tr>';
    headers.forEach((h) => {
      html += `<th>${formatInlineMarkdown(h)}</th>`;
    });
    html += "</tr></thead><tbody>";

    for (let i = dataStart; i < tableBuffer.length; i++) {
      const cols = parseRow(tableBuffer[i]);
      if (cols.length === 1 && cols[0] === "") continue;
      html += "<tr>";
      headers.forEach((_, cIdx) => {
        html += `<td>${formatInlineMarkdown(cols[cIdx] ?? "")}</td>`;
      });
      html += "</tr>";
    }
    html += "</tbody></table></div>";
    tableBuffer = [];
  }

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const trimmed = line.trim();

    if (trimmed.startsWith("```")) {
      flushTable();
      flushList();
      if (!inCodeBlock) {
        inCodeBlock = true;
        html += '<pre class="md-pre"><code>';
      } else {
        inCodeBlock = false;
        html += "</code></pre>";
      }
      continue;
    }

    if (inCodeBlock) {
      html += escapeHtml(line) + "\n";
      continue;
    }

    if (trimmed.startsWith("|") && trimmed.includes("|", 1)) {
      flushList();
      tableBuffer.push(trimmed);
      continue;
    } else if (tableBuffer.length > 0) {
      flushTable();
    }

    if (!trimmed) {
      flushList();
      continue;
    }

    if (/^---+$/.test(trimmed)) {
      flushList();
      html += '<hr class="md-hr" />';
      continue;
    }

    const hMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (hMatch) {
      flushList();
      const level = Math.min(4, hMatch[1].length);
      html += `<h${level}>${formatInlineMarkdown(hMatch[2])}</h${level}>`;
      continue;
    }

    const ulMatch = trimmed.match(/^[-*•]\s+(.+)$/);
    if (ulMatch) {
      if (!inList || listTag !== "ul") {
        flushList();
        inList = true;
        listTag = "ul";
        html += "<ul>";
      }
      html += `<li>${formatInlineMarkdown(ulMatch[1])}</li>`;
      continue;
    }

    const olMatch = trimmed.match(/^\d+\.\s+(.+)$/);
    if (olMatch) {
      if (!inList || listTag !== "ol") {
        flushList();
        inList = true;
        listTag = "ol";
        html += "<ol>";
      }
      html += `<li>${formatInlineMarkdown(olMatch[1])}</li>`;
      continue;
    }

    flushList();
    html += `<p>${formatInlineMarkdown(trimmed)}</p>`;
  }

  flushTable();
  flushList();
  if (inCodeBlock) html += "</code></pre>";
  return html;
}

/* Управление на Мобилното Меню и Изгледите */
function closeMobileSidebar() {
  document.getElementById("sidebar").classList.remove("open");
  hideEl(document.getElementById("sidebarBackdrop"));
}

function openMobileSidebar() {
  document.getElementById("sidebar").classList.add("open");
  showEl(document.getElementById("sidebarBackdrop"));
}

function applyView(viewName) {
  state.activeView = viewName;

  document.querySelectorAll(".nav-btn").forEach((b) => {
    const on = b.dataset.view === viewName;
    b.classList.toggle("active", on);
    if (on) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  document.querySelectorAll(".mob-nav-item[data-mob-view]").forEach((b) => {
    const on = b.dataset.mobView === viewName;
    b.classList.toggle("active", on);
    if (on) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  document.querySelectorAll(".view-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `view-${viewName}`);
  });

  const meta = VIEW_TITLES[viewName];
  document.getElementById("topbarTitle").textContent = meta.title;
  const shortTitle = document.getElementById("topbarTitleShort");
  if (shortTitle) shortTitle.textContent = meta.short;
  document.getElementById("topbarSubtitle").textContent = meta.sub;
  const docTitle = VIEW_DOC_TITLES[viewName];
  if (docTitle) document.title = window.I18n ? window.I18n.t(docTitle) : docTitle;
  closeMobileSidebar();
}

/**
 * Switch the visible view with a View Transition when available.
 * @param {string} viewName Key of VIEW_TITLES.
 * @param {{push?: boolean, animate?: boolean}} [opts] push: add a history entry; animate: allow motion.
 */
function switchView(viewName, { push = true, animate = true } = {}) {
  if (!VIEW_TITLES[viewName]) viewName = "dashboard";
  const prev = state.activeView;
  const changed = prev !== viewName;
  if (push && changed) history.pushState({ view: viewName }, "", viewUrl(viewName));
  // An overlay inspector belongs to the view it was opened from (e.g. Back while it is open).
  if (changed && document.getElementById("liveMatchInspector")?.classList.contains("is-overlay")) {
    closeLiveMatchInspector({ restoreFocus: false });
  }

  const panel = document.getElementById(`view-${viewName}`);
  const update = () => {
    applyView(viewName);
    if (changed) window.scrollTo(0, 0);
  };
  const focusPanel = () => {
    // Keyboard and screen-reader users land in the new view, not on a hidden button.
    if (changed && animate) panel?.focus({ preventScroll: true });
  };

  if (!changed || !animate || reducedMotion.matches || document.hidden) {
    update();
    focusPanel();
  } else if (document.startViewTransition) {
    const forward = VIEW_ORDER.indexOf(viewName) >= VIEW_ORDER.indexOf(prev);
    document.documentElement.dataset.navDir = forward ? "forward" : "back";
    const vt = document.startViewTransition(update);
    vt.finished.finally(() => {
      delete document.documentElement.dataset.navDir;
      focusPanel();
    });
  } else {
    update();
    panel?.classList.remove("is-entering");
    void panel?.offsetWidth;
    panel?.classList.add("is-entering");
    panel?.addEventListener("animationend", () => panel.classList.remove("is-entering"), { once: true });
    focusPanel();
  }

  if (viewName === "live") loadLiveMatches(false);
  if (viewName === "history") loadHistoryList();
  if (viewName === "skill" && !state.skillMarkdown) loadSkillSpec();
}

function updateAfQuotaBadges(quota, maskedKey) {
  if (!quota) return;
  const rem = quota.remaining_day;
  const lim = quota.limit_day || 100;
  if (rem !== null && rem !== undefined) {
    document.getElementById("liveQuotaBadge").textContent = `Оставащи заявки днес: ${rem} / ${lim}`;
    document.getElementById("sidebarAfQuotaText").textContent = `Квота днес: ${rem}/${lim} заявки`;
  }
  if (maskedKey) {
    document.getElementById("settingsAfKeyStatus").textContent =
      `Интегриран ключ: ${maskedKey} • План: ${quota.plan || "Free"} (${rem !== null && rem !== undefined ? rem + "/" + lim : "Активен"})`;
  }
}

/* Регистрация на PWA Service Worker & Инсталация на Начален Екран */
function initPwaSupport() {
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
    });
  }

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    state.deferredPwaPrompt = e;
    const nativeBtn = document.getElementById("nativePwaPromptBtn");
    if (nativeBtn) nativeBtn.classList.remove("hidden");
  });

  window.addEventListener("appinstalled", () => {
    state.deferredPwaPrompt = null;
    hideEl(document.getElementById("pwaModalBackdrop"));
  });
}

async function handleInstallPwaClick() {
  if (state.deferredPwaPrompt) {
    state.deferredPwaPrompt.prompt();
    const choice = await state.deferredPwaPrompt.userChoice;
    if (choice && choice.outcome === "accepted") {
      state.deferredPwaPrompt = null;
      return;
    }
  }
  showEl(document.getElementById("pwaModalBackdrop"));
}

/* Инициализация */
async function initApp() {
  initPwaSupport();
  bindEvents();
  initMatchCarousel();

  // Поддръжка за PWA стартови преки пътища и споделими адреси (?view=live | ?view=chat ...)
  const startView = viewFromLocation();
  history.replaceState({ view: startView }, "", viewUrl(startView));
  switchView(startView, { push: false, animate: false });
  window.addEventListener("popstate", (e) => {
    switchView(e.state?.view || viewFromLocation(), { push: false });
  });


  try {
    const hResp = await fetch("/api/health");
    const hData = await hResp.json();
    if (hData.ok) {
      const groqOn = hData.groq_configured !== false;
      const afOn = hData.apifootball_configured !== false;
      // Only an explicit true locks: an older server without the flag keeps the form usable.
      const locked = hData.settings_locked === true;
      setStatus("sidebarStatusDot", "sidebarStatusText", groqOn, groqOn ? "Groq API: Активен" : "Groq API: Не е конфигуриран");
      setStatus("sidebarAfStatusDot", "sidebarAfStatusText", afOn, afOn ? "API-Football: Активен" : "API-Football: Не е конфигуриран");
      document.getElementById("sidebarModelText").textContent = `Модел: ${hData.model}`;
      document.getElementById("settingsKeyStatus").textContent = groqOn
        ? `Интегриран ключ: ${hData.masked_key} • Модел: ${hData.model} • Активен`
        : locked
          ? "Groq ключът не е конфигуриран. Добавете GROQ_API_KEY на сървъра."
          : "Groq ключът не е конфигуриран. Добавете GROQ_API_KEY или въведете ключ по-долу.";
      document.getElementById("liveQuotaBadge").textContent = afOn ? "API квота: Активна" : "API квота: Няма ключ";
      if (!afOn) {
        document.getElementById("settingsAfKeyStatus").textContent = locked
          ? "API-Football ключът не е конфигуриран. Добавете APIFOOTBALL_KEY на сървъра."
          : "API-Football ключът не е конфигуриран. Добавете APIFOOTBALL_KEY или въведете ключ по-долу.";
      } else if (hData.apifootball_masked_key) {
        updateAfQuotaBadges(hData.apifootball_quota || {}, hData.apifootball_masked_key);
      }
      const defBankroll = hData.default_bankroll || 1000;
      document.getElementById("globalBankrollInput").value = defBankroll;
      document.getElementById("settingsBankrollInput").value = defBankroll;
      if (locked) lockSettingsForm();
    }
  } catch (_) {}

  loadLiveMatches(false);
  loadUpcomingFixtures();
  loadHistoryList();
  runCalculator();
}

/**
 * Headers for /api/config: the server only accepts changes with the ADMIN_TOKEN as a Bearer token.
 * Read from the field on each call and never persisted, so a page script can't find it in storage later.
 */
function adminHeaders() {
  const token = document.getElementById("settingsAdminTokenInput")?.value.trim();
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

/**
 * Read-only Settings: without ADMIN_TOKEN the server refuses every /api/config call, so each
 * control would only fail after the fact. One-way: nothing unlocks it until the next page load.
 */
function lockSettingsForm() {
  document.getElementById("settingsLockNote").hidden = false;
  const form = document.getElementById("settingsForm");
  form.classList.add("is-locked");
  form.querySelectorAll("input, button").forEach((el) => {
    el.disabled = true;
  });
}

function setStatus(dotId, textId, online, text) {
  const dot = document.getElementById(dotId);
  if (dot) {
    dot.classList.toggle("online", online);
    dot.classList.toggle("offline", !online);
  }
  const label = document.getElementById(textId);
  if (label) label.textContent = text;
}

function emptyStateHtml(message, actionLabel, actionView) {
  const action = actionLabel
    ? `<button type="button" class="btn-utility accent" data-goto-view="${escapeHtml(actionView)}">${escapeHtml(actionLabel)}</button>`
    : "";
  return `<div class="empty-state" role="status"><span>${escapeHtml(message)}</span>${action}</div>`;
}

function decorateStaticUpcomingChips() {
  document.querySelectorAll("#upcomingFixturesChips .fixture-chip").forEach((chip) => {
    const m = chip.dataset.match || chip.textContent || "";
    const parts = m.split(/\s*[–—-]\s*/);
    if (parts.length === 2) {
      chip.innerHTML = `
        ${teamCrestHtml("", parts[0], "crest-xs")}
        <span>${escapeHtml(parts[0])} – ${escapeHtml(parts[1])}</span>
        ${teamCrestHtml("", parts[1], "crest-xs")}
      `;
    }
  });
}

/* === МАЧОВЕ НА ЖИВО С ЕМБЛЕМИ ОТ API-FOOTBALL.COM === */
// Same as the server's /api/live cache, so each refresh costs at most one API-Football call.
const LIVE_REFRESH_MS = 120_000;
let liveLoad = null;
let liveRefreshTimer = 0;
let liveAttemptAt = 0;

/** Load /api/live into the carousel and the Live grid; one load at a time unless forced. */
function loadLiveMatches(forceRefresh = false) {
  if (liveLoad && !forceRefresh) return liveLoad;
  const run = fetchLiveMatchesIntoUi(forceRefresh);
  liveLoad = run;
  run.finally(() => {
    if (liveLoad === run) liveLoad = null;
    scheduleLiveRefresh();
  }).catch(() => {});
  return run;
}

/**
 * Next refresh two minutes after the last attempt, and only while the tab is visible and something
 * is live: each one can cost an API-Football call, and the free plan has 100 a day.
 */
function scheduleLiveRefresh() {
  clearTimeout(liveRefreshTimer);
  liveRefreshTimer = 0;
  if (document.hidden || state.liveMatches.length === 0 || liveLoad) return;
  const wait = LIVE_REFRESH_MS - (Date.now() - liveAttemptAt);
  if (wait <= 0) loadLiveMatches(false);
  else liveRefreshTimer = setTimeout(() => loadLiveMatches(false), wait);
}

async function fetchLiveMatchesIntoUi(forceRefresh) {
  liveAttemptAt = Date.now();
  const refreshBtn = document.getElementById("refreshLiveBtn");
  if (refreshBtn) refreshBtn.disabled = true;

  try {
    const url = forceRefresh ? "/api/live?refresh=1" : "/api/live";
    const resp = await fetch(url);
    const data = await resp.json();
    const grid = document.getElementById("liveMatchesGrid");
    grid.removeAttribute("aria-busy");
    if (!data.ok) {
      const msg = data.error || "Мачовете на живо са недостъпни в момента.";
      const needsKey = data.configured === false;
      showCarouselLiveError(msg);
      grid.innerHTML = emptyStateHtml(msg, needsKey ? "Настройки & Ключове" : "", "settings");
      document.getElementById("liveCountNavBadge").textContent = "НА ЖИВО";
      if (needsKey) setStatus("sidebarAfStatusDot", "sidebarAfStatusText", false, "API-Football: Не е конфигуриран");
      return;
    }

    state.liveMatches = data.matches || [];
    updateAfQuotaBadges(data.quota);

    const count = state.liveMatches.length;
    document.getElementById("liveCountNavBadge").textContent = `${count} НА ЖИВО`;
    const mobBadge = document.getElementById("mobLiveBadge");
    if (mobBadge) mobBadge.textContent = String(count);

    document.getElementById("liveUpdatedSubtitle").textContent =
      `Активни мачове на живо: ${count} • Последно обновяване: ${data.updated_at || "току-що"}`;

    carousel.liveReady = true;
    carousel.liveError = "";
    if (!carousel.picked) {
      // The first answer picks the opening filter; after that only the user changes it.
      carousel.picked = true;
      carousel.filter = count > 0 ? "live" : "upcoming";
    }
    renderMatchCarousel();

    // Пълната решетка в „Мачове на Живо“
    renderLiveMatchesGrid();
  } catch (err) {
    liveCards.clear();
    const grid = document.getElementById("liveMatchesGrid");
    grid.removeAttribute("aria-busy");
    const msg = `Грешка при зареждане на мачовете на живо: ${err.message}`;
    grid.innerHTML = emptyStateHtml(msg);
    // A failed refresh keeps the cards already on the dashboard; only a first failure says so.
    if (!carousel.liveReady) showCarouselLiveError(msg);
  } finally {
    if (refreshBtn) refreshBtn.disabled = false;
  }
}

/* Live grid is keyed by fixture_id: a refresh patches only what changed (score, minute, clock)
   and the search box only toggles `hidden`, so crests are never re-created or re-decoded. */
const liveCards = new Map();
const prefersReducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function matchClock(m) {
  const minute = parseInt(String(m.minute_str || "").replace(/[^\d]/g, ""), 10);
  return Number.isFinite(minute) ? Math.min(1, minute / 90) : 0;
}

function liveMetaLine(m) {
  const lastEv = m.events && m.events.length > 0 ? m.events[m.events.length - 1] : null;
  if (m.referee) return `Съдия: ${m.referee}`;
  return lastEv ? `${lastEv.minute} ${lastEv.type_bg} – ${lastEv.player}` : `Полувреме: ${m.halftime_score}`;
}

function liveSearchText(m) {
  return `${m.home_bg} ${m.away_bg} ${m.home_en} ${m.away_en} ${m.league_bg} ${m.country_bg}`.toLowerCase();
}

function buildLiveCard(m) {
  const card = document.createElement("article");
  card.className = "live-match-card";
  card.dataset.fid = String(m.fixture_id);
  const lgLogo = m.league_logo
    ? `<img class="lmc-league-logo" src="${escapeHtml(buildCrestProxyUrl(m.league_logo, ""))}" alt="" width="16" height="16" loading="lazy" decoding="async" onerror="this.hidden=true" />`
    : "";
  card.innerHTML = `
    <div class="lmc-top">
      <div class="lmc-league-wrap">
        ${lgLogo}
        <span class="lmc-league">${escapeHtml(m.country_bg)} • ${escapeHtml(m.league_bg)}</span>
      </div>
      <span class="lmc-minute-badge"><span class="live-red-dot"></span><span data-f="minute">${escapeHtml(m.status_bg)} ${escapeHtml(m.minute_str)}</span></span>
    </div>
    <div class="lmc-scoreboard" style="--clock:${matchClock(m).toFixed(3)}">
      <div class="lmc-team">
        ${teamCrestHtml(m.home_logo, m.home_bg, "crest-md")}
        <span class="lmc-team-name">${escapeHtml(m.home_bg)}</span>
      </div>
      <div class="lmc-score" aria-label="${escapeHtml(`${m.goals_home ?? 0}:${m.goals_away ?? 0}`)}"><span class="lmc-goal" data-f="gh">${m.goals_home ?? 0}</span><span class="lmc-sep">:</span><span class="lmc-goal" data-f="ga">${m.goals_away ?? 0}</span></div>
      <div class="lmc-team away">
        <span class="lmc-team-name">${escapeHtml(m.away_bg)}</span>
        ${teamCrestHtml(m.away_logo, m.away_bg, "crest-md")}
      </div>
    </div>
    <div class="lmc-meta">
      <span>Стадион: ${escapeHtml(m.venue_name || m.city || "Официален")}</span>
      <span data-f="meta">${escapeHtml(liveMetaLine(m))}</span>
    </div>
    <div class="lmc-actions">
      <button type="button" class="btn-utility" data-action="inspect">Статистика &amp; Състави</button>
      <button type="button" class="btn-utility accent" data-action="analyze">+EV Анализ (SKILL.MD)</button>
    </div>
  `;
  return card;
}

function flash(el, keyframes, duration) {
  if (prefersReducedMotion() || typeof el.animate !== "function") return;
  el.animate(keyframes, { duration, easing: "cubic-bezier(0.22, 1, 0.36, 1)" });
}

const GOAL_FLASH = [
  { transform: "scale(1)", color: "#e8efea" },
  { transform: "scale(1.3)", color: "#c8f23a", offset: 0.18 },
  { transform: "scale(1)", color: "#e8efea" },
];

function patchLiveCard(entry, m) {
  const { el, m: prev } = entry;
  const q = (f) => el.querySelector(`[data-f="${f}"]`);
  const minuteText = `${m.status_bg} ${m.minute_str}`;
  if (minuteText !== `${prev.status_bg} ${prev.minute_str}`) {
    q("minute").textContent = minuteText;
    el.querySelector(".lmc-scoreboard").style.setProperty("--clock", matchClock(m).toFixed(3));
  }
  let scored = false;
  [["gh", "goals_home"], ["ga", "goals_away"]].forEach(([f, key]) => {
    if ((m[key] ?? 0) === (prev[key] ?? 0)) return;
    const span = q(f);
    span.textContent = m[key] ?? 0;
    flash(span, GOAL_FLASH, 1200);
    scored = true;
  });
  if (scored) {
    el.querySelector(".lmc-score").setAttribute("aria-label", `${m.goals_home ?? 0}:${m.goals_away ?? 0}`);
    flash(el, [{ borderColor: "#c8f23a" }, { borderColor: "rgba(214, 236, 222, 0.08)" }], 1400);
  }
  const meta = liveMetaLine(m);
  if (meta !== liveMetaLine(prev)) q("meta").textContent = meta;
  entry.m = m;
}

function renderLiveMatchesGrid() {
  const grid = document.getElementById("liveMatchesGrid");
  grid.removeAttribute("aria-busy");
  if (liveCards.size === 0) grid.innerHTML = "";

  const ids = state.liveMatches.map((m) => String(m.fixture_id));
  const keep = new Set(ids);
  liveCards.forEach((entry, id) => {
    if (!keep.has(id)) {
      entry.el.remove();
      liveCards.delete(id);
    }
  });

  state.liveMatches.forEach((m) => {
    const id = String(m.fixture_id);
    const entry = liveCards.get(id);
    if (entry) patchLiveCard(entry, m);
    else liveCards.set(id, { el: buildLiveCard(m), m });
  });

  // Re-insert only when the order or membership actually changed.
  const current = Array.from(grid.querySelectorAll(":scope > .live-match-card"), (el) => el.dataset.fid);
  if (current.join("|") !== ids.join("|")) {
    const frag = document.createDocumentFragment();
    ids.forEach((id) => frag.appendChild(liveCards.get(id).el));
    grid.prepend(frag);
  }
  applyLiveFilter();
}

function applyLiveFilter() {
  const grid = document.getElementById("liveMatchesGrid");
  const q = (document.getElementById("liveFilterInput")?.value || "").trim().toLowerCase();
  let shown = 0;
  liveCards.forEach(({ el, m }) => {
    const match = !q || liveSearchText(m).includes(q);
    if (el.hidden === match) el.hidden = !match;
    if (match) shown += 1;
  });

  let empty = document.getElementById("liveGridEmpty");
  if (shown === 0) {
    const msg = state.liveMatches.length === 0
      ? "В момента няма активни срещи на живо."
      : "Няма намерени мачове на живо по зададения филтър.";
    if (!empty) {
      empty = document.createElement("div");
      empty.id = "liveGridEmpty";
      grid.appendChild(empty);
    }
    // Typing in the filter re-runs this per key; rewrite only when the message changes.
    if (empty.dataset.msg !== msg) {
      empty.dataset.msg = msg;
      empty.innerHTML = emptyStateHtml(msg);
    }
  } else if (empty) {
    empty.remove();
  }
}

/* === КАРУСЕЛ С МАЧОВЕ В ТАБЛОТО ===
   Native horizontal scroll-snap does the swiping, so a swipe is a scroll and never a click:
   only a tap opens the inspector. This code adds the depth effect (--d per slide), autoplay,
   and keyed in-place updates, so a refresh never rebuilds cards or reloads crests. */
const CAROUSEL_LIVE_CAP = 12; // the Live screen lists the rest; a "more" card links there
const AUTOPLAY_MS = 4500; // the original carousel's delay

const carousel = {
  filter: "live",
  picked: false, // set by the first /api/live answer or by the user, whichever comes first
  upcoming: null, // ESPN fixtures; null until /api/fixtures answers
  liveReady: false,
  liveError: "",
  slides: new Map(), // key -> { el, item }
  centres: [], // slide centres in the track's scroll coordinates
  index: 0, // slide nearest the centre right now
  target: -1, // slide a smooth scroll is heading to, so quick presses add up; -1 when none
  targetTimer: 0,
  autoplay: true, // the pause button
  hover: false,
  focusWithin: false,
  inView: false,
  holdUntil: 0,
  timer: 0,
  raf: 0,
};

const carouselSlideEls = () => Array.from(document.querySelectorAll("#matchCarouselTrack > .mc-slide[data-key]"));

/** Minute while the ball is rolling; the status word at half-time, when a minute would look frozen. */
function liveBadgeText(m) {
  return m.status_short === "HT" ? m.status_bg || "" : m.minute_str || m.status_bg || "";
}

/** "19.12.2026" -> "19.12": the card has room for the day; the inspector shows the full date. */
const shortDate = (d) => String(d || "").replace(/^(\d{1,2}\.\d{1,2})\.\d{4}$/, "$1");

function carouselItems() {
  const live = state.liveMatches.slice(0, CAROUSEL_LIVE_CAP).map((m) => ({ key: `live-${m.fixture_id}`, kind: "live", m }));
  const extra = state.liveMatches.length - CAROUSEL_LIVE_CAP;
  const more = extra > 0 ? [{ key: "more", kind: "more", n: extra }] : [];
  const upcoming = (carousel.upcoming || []).map((fx) => ({ key: `fx-${fx.id || fx.label_bg}`, kind: "upcoming", fx }));
  if (carousel.filter === "upcoming") return upcoming;
  if (carousel.filter === "all") return [...live, ...more, ...upcoming];
  return [...live, ...more];
}

/** Message for an empty filter; "" while its data is still loading, so the skeleton stays. */
function carouselEmptyText() {
  const liveLoading = !carousel.liveReady && !carousel.liveError;
  if (carousel.filter === "upcoming") return carousel.upcoming === null ? "" : "Няма предстоящи мачове в момента.";
  if (carousel.filter === "live") return liveLoading ? "" : carousel.liveError || "В момента няма активни срещи на живо.";
  if (liveLoading || carousel.upcoming === null) return "";
  return carousel.liveError || "Няма мачове в момента.";
}

function showCarouselLiveError(msg) {
  carousel.liveError = msg;
  if (!carousel.picked) {
    carousel.picked = true;
    carousel.filter = "upcoming";
  }
  renderMatchCarousel();
}

function buildCarouselSlide(it) {
  const li = document.createElement("li");
  li.className = "mc-slide";
  li.dataset.key = it.key;
  if (it.kind === "more") {
    li.innerHTML = `<button type="button" class="mc-card mc-more">
        <span class="mc-more-count">+${it.n}</span>
        <span class="mc-more-label">${it.n === 1 ? "мач на живо" : "мача на живо"}</span>
        <span class="mc-more-cta">Отвори центъра на живо →</span>
      </button>`;
    return li;
  }
  if (it.kind === "live") {
    const m = it.m;
    const lg = m.league_logo
      ? `<img class="lmc-league-logo" src="${escapeHtml(buildCrestProxyUrl(m.league_logo, ""))}" alt="" width="16" height="16" loading="lazy" decoding="async" onerror="this.hidden=true" />`
      : "";
    li.innerHTML = `<button type="button" class="mc-card is-live" aria-haspopup="dialog">
        <span class="mc-card-top">
          <span class="mc-league">${lg}<span>${escapeHtml(m.league_bg)}</span></span>
          <span class="lmc-minute-badge"><span class="live-red-dot"></span><span data-f="minute">${escapeHtml(liveBadgeText(m))}</span></span>
        </span>
        <span class="lmc-scoreboard" style="--clock:${matchClock(m).toFixed(3)}">
          <span class="lmc-team">${teamCrestHtml(m.home_logo, m.home_bg, "crest-md")}<span class="lmc-team-name">${escapeHtml(m.home_bg)}</span></span>
          <span class="lmc-score"><span class="lmc-goal" data-f="gh">${escapeHtml(String(m.goals_home ?? 0))}</span><span class="lmc-sep">:</span><span class="lmc-goal" data-f="ga">${escapeHtml(String(m.goals_away ?? 0))}</span></span>
          <span class="lmc-team away">${teamCrestHtml(m.away_logo, m.away_bg, "crest-md")}<span class="lmc-team-name">${escapeHtml(m.away_bg)}</span></span>
        </span>
        <span class="mc-meta">${escapeHtml([m.venue_name, m.city].filter(Boolean).join(", "))}</span>
      </button>`;
  } else {
    const fx = it.fx;
    li.innerHTML = `<button type="button" class="mc-card is-upcoming" aria-haspopup="dialog">
        <span class="mc-card-top">
          <span class="mc-league"><span>${escapeHtml(fx.league_bg)}</span></span>
          <span class="mc-date-badge">${escapeHtml(shortDate(fx.date_bg))}</span>
        </span>
        <span class="lmc-scoreboard">
          <span class="lmc-team">${teamCrestHtml(fx.home_logo, fx.home_bg, "crest-md")}<span class="lmc-team-name">${escapeHtml(fx.home_bg)}</span></span>
          <span class="mc-kickoff">${escapeHtml(fx.time_bg)}</span>
          <span class="lmc-team away">${teamCrestHtml(fx.away_logo, fx.away_bg, "crest-md")}<span class="lmc-team-name">${escapeHtml(fx.away_bg)}</span></span>
        </span>
        <span class="mc-meta">${escapeHtml([fx.venue, fx.city].filter(Boolean).join(", "))}</span>
      </button>`;
  }
  // Each name follows its crest, so alt text, titles and monograms would read every team twice.
  li.querySelectorAll(".team-crest").forEach((c) => {
    c.removeAttribute("title");
    c.querySelector("img")?.setAttribute("alt", "");
    c.querySelector(".crest-monogram")?.setAttribute("aria-hidden", "true");
  });
  return li;
}

function patchCarouselSlide(entry, it) {
  const prev = entry.item;
  const el = entry.el;
  entry.item = it;
  if (it.kind === "more") {
    if (it.n !== prev.n) {
      el.querySelector(".mc-more-count").textContent = `+${it.n}`;
      el.querySelector(".mc-more-label").textContent = it.n === 1 ? "мач на живо" : "мача на живо";
    }
    return;
  }
  if (it.kind !== "live") return; // fixtures are fetched once per page load and never change
  const { m } = it;
  const p = prev.m;
  const badge = liveBadgeText(m);
  if (badge !== liveBadgeText(p)) el.querySelector('[data-f="minute"]').textContent = badge;
  el.querySelector(".lmc-scoreboard").style.setProperty("--clock", matchClock(m).toFixed(3));
  [["gh", "goals_home"], ["ga", "goals_away"]].forEach(([f, key]) => {
    if ((m[key] ?? 0) === (p[key] ?? 0)) return;
    const span = el.querySelector(`[data-f="${f}"]`);
    span.textContent = m[key] ?? 0;
    flash(span, GOAL_FLASH, 1200);
  });
}

/**
 * Draw the carousel for the current filter, reusing each card's element by key.
 * @param {{reset?: boolean}} [opts] reset: start from the first card (a new filter).
 */
function renderMatchCarousel({ reset = false } = {}) {
  const track = document.getElementById("matchCarouselTrack");
  if (!track) return;
  const liveN = state.liveMatches.length;
  const upN = (carousel.upcoming || []).length;
  [["live", liveN], ["upcoming", upN], ["all", liveN + upN]].forEach(([f, n]) => {
    const el = document.querySelector(`.mc-filter[data-filter="${f}"] .mc-count`);
    if (el && el.textContent !== String(n)) el.textContent = String(n);
  });
  document.querySelectorAll(".mc-filter").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.filter === carousel.filter)));

  const items = carouselItems();
  const centred = reset ? null : carouselSlideEls()[carouselCurrent()]?.dataset.key;
  const hadSlides = carousel.slides.size > 0;
  if (items.length === 0) {
    const msg = carouselEmptyText();
    if (!msg) return;
    carousel.slides.clear();
    track.innerHTML = `<li class="mc-slide mc-empty"><p class="loading-inline-text">${escapeHtml(msg)}</p></li>`;
    track.removeAttribute("aria-busy");
    carousel.centres = [];
    carousel.index = 0;
    updateCarouselUi();
    return;
  }

  // Skeletons and empty messages carry no key.
  track.querySelectorAll(":scope > li:not([data-key])").forEach((li) => li.remove());
  const keys = items.map((it) => it.key);
  const keep = new Set(keys);
  carousel.slides.forEach((entry, key) => {
    if (keep.has(key)) return;
    entry.el.remove();
    carousel.slides.delete(key);
  });
  items.forEach((it) => {
    const entry = carousel.slides.get(it.key);
    if (entry) patchCarouselSlide(entry, it);
    else carousel.slides.set(it.key, { el: buildCarouselSlide(it), item: it });
  });
  if (Array.from(track.children, (li) => li.dataset.key).join("|") !== keys.join("|")) {
    const frag = document.createDocumentFragment();
    keys.forEach((k) => frag.appendChild(carousel.slides.get(k).el));
    track.append(frag);
  }
  track.removeAttribute("aria-busy");
  staggerIn(track, `carousel-${carousel.filter}`);
  measureCarousel();
  const at = centred ? keys.indexOf(centred) : -1;
  const target = at >= 0 ? at : 0;
  // Leave a scroll in progress alone when the centred card kept its place.
  if (reset || !hadSlides || target !== carouselCurrent()) goToCarouselSlide(target, { instant: true });
  else updateCarouselDepth();
}

function measureCarousel() {
  carousel.centres = carouselSlideEls().map((s) => s.offsetLeft + s.offsetWidth / 2);
}

/** The slide the carousel is on, or heading to while a smooth scroll runs. */
const carouselCurrent = () => (carousel.target >= 0 ? carousel.target : carousel.index);

function clearCarouselTarget() {
  clearTimeout(carousel.targetTimer);
  carousel.target = -1;
}

/** Scroll so slide i sits in the centre (clamped); smooth unless instant or motion is reduced. */
function goToCarouselSlide(i, { instant = false } = {}) {
  const track = document.getElementById("matchCarouselTrack");
  const n = carousel.centres.length;
  if (!track || n === 0) return void updateCarouselUi();
  const idx = Math.max(0, Math.min(n - 1, i));
  const left = Math.round(carousel.centres[idx] - track.clientWidth / 2);
  clearCarouselTarget();
  if (instant || reducedMotion.matches || !track.clientWidth) {
    carousel.index = idx;
    track.scrollLeft = left;
    updateCarouselDepth();
    return;
  }
  carousel.target = idx;
  // Smooth scrolls end within ~0.6 s; if one is cut short, stop steering by its target.
  carousel.targetTimer = setTimeout(() => {
    carousel.target = -1;
    updateCarouselUi();
  }, 1000);
  track.scrollTo({ left, behavior: "smooth" });
  updateCarouselUi();
}

/** Per-frame scroll work: --d (0 centred .. 1 a card away) for the depth effect, and the index. */
function updateCarouselDepth() {
  carousel.raf = 0;
  const track = document.getElementById("matchCarouselTrack");
  const slides = carouselSlideEls();
  const { centres } = carousel;
  // Hidden (another view): no geometry to read; keep the index until it is shown again.
  if (!track || !track.clientWidth || slides.length === 0 || centres.length !== slides.length) return void updateCarouselUi();
  const mid = track.scrollLeft + track.clientWidth / 2;
  const step = centres.length > 1 ? centres[1] - centres[0] : track.clientWidth;
  let nearest = 0;
  slides.forEach((s, i) => {
    const off = Math.abs(centres[i] - mid);
    if (off < Math.abs(centres[nearest] - mid)) nearest = i;
    const d = Math.min(1, off / step).toFixed(3);
    if (s.style.getPropertyValue("--d") !== d) s.style.setProperty("--d", d);
  });
  carousel.index = nearest;
  if (carousel.target >= 0 && Math.abs(centres[carousel.target] - mid) < 1.5) clearCarouselTarget();
  updateCarouselUi();
}

function updateCarouselUi() {
  const n = carousel.centres.length;
  const at = carouselCurrent();
  const pos = document.querySelector(".mc-position");
  const text = n ? `${at + 1} / ${n}` : "";
  if (pos && pos.textContent !== text) pos.textContent = text;
  document.querySelectorAll(".mc-nav").forEach((b) => {
    const blocked = String(n === 0 || (Number(b.dataset.dir) < 0 ? at <= 0 : at >= n - 1));
    if (b.getAttribute("aria-disabled") !== blocked) b.setAttribute("aria-disabled", blocked);
  });
}

function autoplayAllowed() {
  return carousel.inView && !carousel.hover && !carousel.focusWithin && !document.hidden
    && Date.now() >= carousel.holdUntil && carousel.centres.length > 1
    && !isShown(document.getElementById("liveMatchInspector"));
}

/** Restart the 4.5 s countdown; nothing runs while autoplay is paused or motion is reduced. */
function restartAutoplay() {
  clearTimeout(carousel.timer);
  carousel.timer = 0;
  if (!carousel.autoplay || reducedMotion.matches) return;
  carousel.timer = setTimeout(() => {
    if (autoplayAllowed()) {
      // Rewind at the end: a seamless loop would need cloned slides in the tab order.
      const next = carouselCurrent() + 1;
      goToCarouselSlide(next < carousel.centres.length ? next : 0);
    }
    restartAutoplay();
  }, AUTOPLAY_MS);
}

function initMatchCarousel() {
  const root = document.getElementById("matchCarousel");
  const track = document.getElementById("matchCarouselTrack");
  if (!root || !track) return;

  root.querySelector(".mc-filters").addEventListener("click", (e) => {
    const btn = e.target.closest(".mc-filter");
    if (!btn || btn.dataset.filter === carousel.filter) return;
    carousel.filter = btn.dataset.filter;
    carousel.picked = true;
    renderMatchCarousel({ reset: true });
    restartAutoplay();
  });
  root.querySelectorAll(".mc-nav").forEach((btn) => btn.addEventListener("click", () => {
    if (btn.getAttribute("aria-disabled") === "true") return;
    goToCarouselSlide(carouselCurrent() + Number(btn.dataset.dir));
    restartAutoplay();
  }));
  document.getElementById("mcAutoplayBtn").addEventListener("click", (e) => {
    carousel.autoplay = !carousel.autoplay;
    e.currentTarget.setAttribute("aria-pressed", String(carousel.autoplay));
    restartAutoplay();
  });

  track.addEventListener("click", (e) => {
    const card = e.target.closest(".mc-card");
    const entry = card && carousel.slides.get(card.closest(".mc-slide")?.dataset.key);
    if (!entry) return;
    const it = entry.item;
    if (it.kind === "more") switchView("live");
    else if (it.kind === "live") openLiveMatchInspector(it.m.fixture_id, it.m.label_bg, card);
    else openUpcomingInspector(it.fx, card);
  });
  track.addEventListener("scroll", () => {
    if (!carousel.raf) carousel.raf = requestAnimationFrame(updateCarouselDepth);
  }, { passive: true });
  track.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    const slides = carouselSlideEls();
    const i = slides.indexOf(e.target.closest(".mc-slide"));
    if (i < 0) return;
    e.preventDefault();
    const j = Math.max(0, Math.min(slides.length - 1, i + (e.key === "ArrowRight" ? 1 : -1)));
    slides[j].querySelector(".mc-card").focus({ preventScroll: true });
  });
  track.addEventListener("focusin", (e) => {
    // Tabbing (or arrowing) to a side card brings it to the centre, as the original carousel did.
    const i = carouselSlideEls().indexOf(e.target.closest(".mc-slide"));
    if (i >= 0 && i !== carouselCurrent()) goToCarouselSlide(i);
  });

  // Autoplay waits while someone reads or steers the carousel (pause on hover and focus).
  root.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") carousel.hover = true; });
  root.addEventListener("pointerleave", (e) => {
    if (e.pointerType !== "mouse") return;
    carousel.hover = false;
    restartAutoplay();
  });
  root.addEventListener("focusin", () => { carousel.focusWithin = true; });
  root.addEventListener("focusout", (e) => {
    carousel.focusWithin = root.contains(e.relatedTarget);
    if (!carousel.focusWithin) restartAutoplay();
  });
  const hold = () => {
    // The finger or wheel now steers: drop any button-driven target.
    clearCarouselTarget();
    carousel.holdUntil = Date.now() + 2 * AUTOPLAY_MS;
    restartAutoplay();
  };
  track.addEventListener("pointerdown", hold, { passive: true });
  track.addEventListener("wheel", hold, { passive: true });

  // Card width follows the container (cqi), so re-measure on width changes, including the
  // dashboard coming back from display:none.
  let width = 0;
  new ResizeObserver(([entry]) => {
    const w = Math.round(entry.contentRect.width);
    if (w === width) return;
    width = w;
    measureCarousel();
    goToCarouselSlide(carouselCurrent(), { instant: true });
  }).observe(track.parentElement);
  new IntersectionObserver(([entry]) => {
    carousel.inView = entry.isIntersecting;
    if (carousel.inView) restartAutoplay();
  }, { threshold: 0.5 }).observe(track);
  reducedMotion.addEventListener("change", restartAutoplay);
  document.addEventListener("visibilitychange", () => {
    restartAutoplay();
    scheduleLiveRefresh();
  });
  restartAutoplay();
}

const isCompactLayout = () => window.matchMedia("(max-width: 880px)").matches;

function priceDrift(value, ref) {
  if (!ref) return "";
  if (value > ref + 0.004) return `<span class="drift up" title="Над пре-мач линията на Pinnacle">▲</span>`;
  if (value < ref - 0.004) return `<span class="drift down" title="Под пре-мач линията на Pinnacle">▼</span>`;
  return "";
}

function priceRow(label, odds, ref, rowClass = "") {
  const cells = ["k1", "kx", "k2"]
    .map((k) => `<span class="price-cell">${odds[k].toFixed(2)}${priceDrift(odds[k], ref && ref[k])}</span>`)
    .join("");
  return `<div class="price-row ${rowClass}"><span class="price-book">${label}</span>${cells}</div>`;
}

let inspectorTrigger = null;

/** Keep Tab and screen readers inside an overlay inspector; it lives outside both containers. */
function setPageInert(on) {
  document.querySelector(".app-shell").inert = on;
  const nav = document.getElementById("mobileBottomNav");
  if (nav) nav.inert = on;
}

/**
 * Show the inspector where it was opened from. On the desktop Live screen it stays an inline card;
 * anywhere else it is an overlay (bottom sheet on phones, side panel on desktop) at body level,
 * because #view-live is display:none outside the Live screen.
 * @param {HTMLElement|null} trigger Gets focus back when the overlay closes.
 */
function presentInspector(trigger) {
  const inspector = document.getElementById("liveMatchInspector");
  const backdrop = document.getElementById("inspectorBackdrop");
  const overlay = isCompactLayout() || state.activeView !== "live";
  if (overlay && inspector.parentElement !== document.body) document.body.append(backdrop, inspector);
  if (!overlay && !inspector.closest("#view-live")) document.getElementById("liveMatchesGrid").before(backdrop, inspector);
  inspector.classList.toggle("is-overlay", overlay);
  backdrop.classList.toggle("is-overlay", overlay);
  if (overlay) inspector.setAttribute("aria-modal", "true");
  else inspector.removeAttribute("aria-modal");
  inspectorTrigger = trigger || null;
  showEl(inspector);
  showEl(backdrop);
  if (overlay) {
    setPageInert(true);
    inspector.scrollTop = 0;
    inspector.focus({ preventScroll: true });
  } else {
    inspector.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
}

function closeLiveMatchInspector({ restoreFocus = true } = {}) {
  const inspector = document.getElementById("liveMatchInspector");
  const wasShown = isShown(inspector);
  setPageInert(false);
  hideEl(inspector);
  hideEl(document.getElementById("inspectorBackdrop"));
  const trigger = inspectorTrigger;
  inspectorTrigger = null;
  if (wasShown && restoreFocus && trigger?.isConnected) trigger.focus({ preventScroll: true });
}

/**
 * Pre-match sheet built from the ESPN fixture alone: upcoming fixtures carry no API-Football id,
 * so there is nothing to fetch until kickoff.
 */
function openUpcomingInspector(fx, trigger = null) {
  document.getElementById("inspectorTitle").textContent = `Предстоящ мач: ${fx.label_bg}`;
  document.getElementById("inspectorBody").innerHTML = `
    <div class="lmc-top insp-scoreboard-top">
      <span class="lmc-league">${escapeHtml(fx.league_bg)}</span>
      <span class="mc-date-badge">${escapeHtml(fx.date_bg)}</span>
    </div>
    <div class="lmc-scoreboard insp-scoreboard">
      <div class="lmc-team">
        ${teamCrestHtml(fx.home_logo, fx.home_bg, "crest-md")}
        <span class="lmc-team-name">${escapeHtml(fx.home_bg)}</span>
      </div>
      <div class="mc-kickoff"><span>${escapeHtml(fx.time_bg)}</span><small>Начален час</small></div>
      <div class="lmc-team away">
        <span class="lmc-team-name">${escapeHtml(fx.away_bg)}</span>
        ${teamCrestHtml(fx.away_logo, fx.away_bg, "crest-md")}
      </div>
    </div>
    <div class="insp-meta"><strong>Стадион:</strong> ${escapeHtml(fx.venue || "-")} (${escapeHtml(fx.city || "-")})</div>
    <p class="insp-upcoming-note">Статистиката, съставите и коефициентите на живо се появяват след началния сигнал. Дотогава можете да пуснете +EV анализ по пре-мач пазара.</p>
  `;
  state.inspectedFixture = { fixture_id: null, label_bg: fx.label_bg };
  presentInspector(trigger);
}

async function openLiveMatchInspector(fixtureId, labelBg, trigger = null) {
  const bodyEl = document.getElementById("inspectorBody");
  document.getElementById("inspectorTitle").textContent = `Инспектор на Живо: ${labelBg}`;
  bodyEl.innerHTML = `<p class="loading-inline-text">Извличане на емблеми, статистика, официални стартови състави и коефициенти...</p>`;
  state.inspectedFixture = { fixture_id: fixtureId, label_bg: labelBg };
  presentInspector(trigger);

  try {
    const resp = await fetch(`/api/live/${encodeURIComponent(fixtureId)}`);
    const d = await resp.json();
    // Two quick taps: only the match still on screen may draw.
    if (state.inspectedFixture?.fixture_id !== fixtureId) return;
    if (!d.ok) {
      bodyEl.innerHTML = `<p class="text-error">Няма детайлни данни за този мач.</p>`;
      return;
    }
    updateAfQuotaBadges(d.quota);

    const c = d.card || {};
    const scoreboardBanner = `
      <div class="lmc-top insp-scoreboard-top">
        <span class="lmc-league">${escapeHtml([c.country_bg, c.league_bg].filter(Boolean).join(" • "))}</span>
        <span class="lmc-minute-badge"><span class="live-red-dot"></span>${escapeHtml(`${c.status_bg || ""} ${c.minute_str || ""}`.trim())}</span>
      </div>
      <div class="lmc-scoreboard insp-scoreboard" style="--clock:${matchClock(c).toFixed(3)}">
        <div class="lmc-team">
          ${teamCrestHtml(c.home_logo, c.home_bg, "crest-md")}
          <span class="lmc-team-name">${escapeHtml(c.home_bg)}</span>
        </div>
        <div class="lmc-score"><span class="lmc-goal">${c.goals_home ?? 0}</span><span class="lmc-sep">:</span><span class="lmc-goal">${c.goals_away ?? 0}</span></div>
        <div class="lmc-team away">
          <span class="lmc-team-name">${escapeHtml(c.away_bg)}</span>
          ${teamCrestHtml(c.away_logo, c.away_bg, "crest-md")}
        </div>
      </div>
    `;

    let statsHtml = "";
    if (d.statistics && d.statistics.length > 0) {
      statsHtml = d.statistics
        .slice(0, 9)
        .map((s) => {
          const hNum = parseFloat(String(s.home).replace("%", "")) || 0;
          const aNum = parseFloat(String(s.away).replace("%", "")) || 0;
          const tot = hNum + aNum || 1;
          const hPct = Math.round((hNum / tot) * 100);
          const aPct = 100 - hPct;
          return `
            <div class="stat-bar-row">
              <div class="stat-bar-labels">
                <strong>${escapeHtml(s.home)}</strong>
                <span>${escapeHtml(s.label_bg)}</span>
                <strong>${escapeHtml(s.away)}</strong>
              </div>
              <div class="stat-bar-track">
                <div class="stat-bar-home" style="width:${hPct}%"></div>
                <div class="stat-bar-away" style="width:${aPct}%"></div>
              </div>
            </div>
          `;
        })
        .join("");
    } else {
      statsHtml = `<p class="loading-inline-text">Статистиката на живо за тази среща се обновява.</p>`;
    }

    // Price board: live line first, drift arrows against Pinnacle's pre-match price.
    const pmBooks = (d.prematch_odds || {}).books_1x2 || {};
    const lo = d.live_odds || {};
    let oddsHtml = `<div class="price-board"><div class="price-row"><span></span><span class="price-head">1</span><span class="price-head">X</span><span class="price-head">2</span></div>`;
    if (lo.live_1x2) {
      oddsHtml += priceRow(`На Живо (${escapeHtml(c.minute_str)})`, lo.live_1x2, pmBooks.Pinnacle, "is-live");
    }
    ["Pinnacle", "Betano", "Bet365", "Betfair"].forEach((bn) => {
      if (pmBooks[bn]) oddsHtml += priceRow(`${escapeHtml(bn)} (Пре-мач)`, pmBooks[bn], null);
    });
    oddsHtml += `</div>`;

    if (lo.live_goals_line && lo.live_goals_line.length > 0) {
      oddsHtml += `<p class="insp-lines"><strong>Голлиния на живо:</strong> ${lo.live_goals_line.map((x) => `${escapeHtml(x.value)} ${escapeHtml(x.line)} @ <strong>${escapeHtml(x.odd)}</strong>`).join(" • ")}</p>`;
    }
    if (lo.live_asian_handicap && lo.live_asian_handicap.length > 0) {
      oddsHtml += `<p class="insp-lines"><strong>Азиатски хендикап на живо:</strong> ${lo.live_asian_handicap.map((x) => `${escapeHtml(x.value)} (${escapeHtml(x.line)}) @ <strong>${escapeHtml(x.odd)}</strong>`).join(" • ")}</p>`;
    }

    let lineupsHtml = "";
    if (d.lineups && d.lineups.length >= 2) {
      lineupsHtml =
        `<div class="lineups-grid">` +
        d.lineups
          .map(
            (lu, idx) => `
          <div class="lineup-card">
            <div class="lineup-head">
              ${teamCrestHtml(lu.team_logo || (idx === 0 ? c.home_logo : c.away_logo), lu.team_bg, "crest-sm")}
              <div>
                <strong class="lineup-team">${escapeHtml(lu.team_bg)} (${escapeHtml(lu.formation || "-")})</strong>
                <span class="lineup-coach">Треньор: ${escapeHtml(lu.coach || "-")}</span>
              </div>
            </div>
            <div class="lineup-xi">${lu.startXI.map(escapeHtml).join(" • ")}</div>
          </div>`
          )
          .join("") +
        `</div>`;
    } else {
      lineupsHtml = `<p class="loading-inline-text mt-12">Официалните стартови състави все още не са публикувани.</p>`;
    }

    bodyEl.innerHTML = `
      ${scoreboardBanner}
      <div class="quant-two-col">
        <div>
          <h4 class="insp-section-title">Статистика в реално време</h4>
          ${statsHtml}
        </div>
        <div>
          <h4 class="insp-section-title">Коефициенти на Живо &amp; Остри Линии</h4>
          ${oddsHtml}
          <div class="insp-meta">
            <strong>Главен съдия:</strong> ${escapeHtml(c.referee || "Не е обявен")} • <strong>Стадион:</strong> ${escapeHtml(c.venue_name || "-")} (${escapeHtml(c.city || "-")})
          </div>
        </div>
      </div>
      ${lineupsHtml}
    `;
  } catch (err) {
    bodyEl.innerHTML = `<p class="text-error">Грешка: ${escapeHtml(err.message)}</p>`;
  }
}

async function loadUpcomingFixtures() {
  try {
    const resp = await fetch("/api/fixtures");
    const data = await resp.json();
    if (!(data.ok && Array.isArray(data.fixtures) && data.fixtures.length > 0)) {
      carousel.upcoming = [];
      decorateStaticUpcomingChips();
    } else {
      carousel.upcoming = data.fixtures.slice(0, CAROUSEL_LIVE_CAP);
      const box = document.getElementById("upcomingFixturesChips");
      box.innerHTML = "";
      data.fixtures.slice(0, 6).forEach((fx) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "fixture-chip";
        btn.title = `${fx.league_bg} • ${fx.date_bg} ${fx.time_bg} ч.`;
        btn.innerHTML = `
          ${teamCrestHtml(fx.home_logo, fx.home_bg, "crest-xs")}
          <span>${escapeHtml(fx.label_bg)} • ${escapeHtml(fx.date_bg)}</span>
          ${teamCrestHtml(fx.away_logo, fx.away_bg, "crest-xs")}
        `;
        btn.addEventListener("click", () => {
          document.getElementById("matchQueryInput").value = fx.label_bg;
          startMatchWorkflow(fx.label_bg, null);
        });
        box.appendChild(btn);
      });
      staggerIn(box, "fixtures");
    }
  } catch (_) {
    // Static chips stay usable offline; crests are only worth fetching when nothing replaces them.
    carousel.upcoming = [];
    decorateStaticUpcomingChips();
  }
  renderMatchCarousel();
}

async function loadSkillSpec() {
  try {
    const resp = await fetch("/api/skill");
    const data = await resp.json();
    if (data.ok) {
      state.skillMarkdown = data.markdown;
      document.getElementById("skillMarkdownViewer").innerHTML = renderMarkdown(data.markdown);
    }
  } catch (_) {
    document.getElementById("skillMarkdownViewer").textContent = "Грешка при зареждане на SKILL.MD.";
  }
}

async function loadHistoryList() {
  try {
    // Summary payload (~1 KB) instead of every full report (~40 KB each).
    const resp = await fetch("/api/history?summary=1");
    const data = await resp.json();
    if (!data.ok) return;
    state.historyItems = data.items || [];
    document.getElementById("historyListContainer").removeAttribute("aria-busy");
    document.getElementById("historyCountBadge").textContent = state.historyItems.length;

    const container = document.getElementById("historyListContainer");
    if (state.historyItems.length === 0) {
      container.innerHTML = `<p class="loading-inline-text">Все още няма запазени анализи. Въведете мач или изберете среща на живо, за да генерирате първия +EV доклад.</p>`;
      return;
    }

    container.innerHTML = "";
    state.historyItems.forEach((item) => {
      const card = document.createElement("div");
      card.className = "history-card";
      const mm = item.match_meta || {};
      const hName = mm.home_team_bg || (item.match_title || "").split("–")[0]?.trim() || "Домакин";
      const aName = mm.away_team_bg || (item.match_title || "").split("–")[1]?.trim() || "Гост";
      const evSign = item.best_ev > 0 ? "+" : "";
      card.innerHTML = `
        <div class="history-card-top">
          <span class="eyebrow-tag">${escapeHtml(item.competition || "Футболен двубой")}</span>
          <small class="history-date">${escapeHtml(item.created_at)}</small>
        </div>
        <div class="history-teams-line">
          ${teamCrestHtml(item.home_logo || mm.home_logo, hName, "crest-sm")}
          <h4>${escapeHtml(item.match_title)}</h4>
          ${teamCrestHtml(item.away_logo || mm.away_logo, aName, "crest-sm")}
        </div>
        <div class="history-pick">
          Топ селекция: <strong>${escapeHtml(item.best_bet)}</strong>
          <span class="${item.best_ev >= 0 ? "ev-pos-pill" : "ev-neg-pill"}">${evSign}${Number(item.best_ev).toFixed(2)}% EV</span>
        </div>
        <div class="history-card-actions">
          <button class="btn-utility accent open-hist-btn">Отвори доклада</button>
          <button class="btn-utility del-hist-btn">Изтрий</button>
        </div>
      `;
      card.querySelector(".open-hist-btn").addEventListener("click", async (e) => {
        const btn = e.currentTarget;
        btn.disabled = true;
        try {
          const detail = await (await fetch(`/api/history/${encodeURIComponent(item.id)}`)).json();
          if (!detail.ok) throw new Error(detail.error || "404");
          restoreAnalysisToDashboard(detail.item);
          switchView("dashboard");
        } catch (err) {
          btn.textContent = `Грешка: ${err.message}`;
        } finally {
          btn.disabled = false;
        }
      });
      card.querySelector(".del-hist-btn").addEventListener("click", async () => {
        await fetch(`/api/history/${encodeURIComponent(item.id)}`, { method: "DELETE" });
        await fadeOutAndRemove(card);
        loadHistoryList();
      });
      container.appendChild(card);
    });
    staggerIn(container, state.historyItems.map((x) => x.id).join(","));
  } catch (_) {}
}

function restoreAnalysisToDashboard(record) {
  state.activeAnalysis = {
    match_meta: record.match_meta,
    quant: record.quant,
    report_markdown: record.report_markdown,
  };
  document.getElementById("welcomeEmptyState").classList.add("hidden");
  document.getElementById("workflowProgressCard").classList.add("hidden");
  document.getElementById("analysisResultsContainer").classList.remove("hidden");

  renderQuantSections(record.match_meta, record.quant);
  document.getElementById("reportMarkdownBody").innerHTML = renderMarkdown(record.report_markdown);
  updateChatContextBadge();
}

function updateChatContextBadge() {
  if (state.activeAnalysis && state.activeAnalysis.match_meta) {
    const m = state.activeAnalysis.match_meta;
    const label = `Активен контекст: ${m.home_team_bg} – ${m.away_team_bg} (${m.competition_bg || ""}) • €`;
    document.getElementById("chatContextIndicator").textContent = label;
    document.getElementById("drawerMatchBadge").textContent = `${m.home_team_bg} – ${m.away_team_bg}`;
  }
}

/* Четец за SSE поток */
async function consumeSsePost(url, payload, onEvent) {
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (!resp.ok) {
    const errText = await resp.text();
    throw new Error(errText || `HTTP грешка ${resp.status}`);
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";

    for (const part of parts) {
      const lines = part.split("\n");
      for (const line of lines) {
        if (line.startsWith("data: ")) {
          try {
            const parsed = JSON.parse(line.slice(6));
            onEvent(parsed);
          } catch (_) {}
        }
      }
    }
  }
}

/* Follow the stream only if the reader is already at the bottom; never yank them back up. */
function isPinnedToBottom(el) {
  return el.scrollHeight - el.scrollTop - el.clientHeight < 96;
}

/**
 * Animates a number in an element once (the analysis reveal). Skipped under reduced motion.
 * @param {HTMLElement} el
 * @param {number} to
 * @param {(v: number) => string} format
 */
function countUp(el, to, format) {
  if (!el || prefersReducedMotion() || !Number.isFinite(to)) return;
  const t0 = performance.now();
  const dur = 700;
  const step = (t) => {
    const p = Math.min(1, (t - t0) / dur);
    el.textContent = format(to * (1 - Math.pow(1 - p, 3)));
    if (p < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function playResultsReveal() {
  const box = document.getElementById("analysisResultsContainer");
  if (prefersReducedMotion()) return;
  box.classList.add("is-revealing");
  const topEv = box.querySelector(".kpi-value.emerald");
  if (topEv && topEv.dataset.ev) {
    const ev = parseFloat(topEv.dataset.ev);
    countUp(topEv, ev, (v) => `${ev > 0 ? "+" : ""}${v.toFixed(2)}% EV`);
  }
  setTimeout(() => box.classList.remove("is-revealing"), 1100);
}

function setStepNodes(activeStep, completedAll = false) {
  for (let i = 1; i <= 4; i++) {
    const el = document.getElementById(`stepNode${i}`);
    el.classList.remove("active", "completed");
    if (completedAll || i < activeStep) {
      el.classList.add("completed");
    } else if (i === activeStep) {
      el.classList.add("active");
    }
  }
}

function appendWorkflowLog(text) {
  const box = document.getElementById("workflowLogsBox");
  const row = document.createElement("div");
  const now = new Date().toLocaleTimeString("bg-BG");
  row.textContent = `[${now}] ${text}`;
  box.appendChild(row);
  box.scrollTop = box.scrollHeight;
}

const CUSTOM_ODDS_FIELDS = {
  pinnacle_1: "custPin1",
  pinnacle_x: "custPinX",
  pinnacle_2: "custPin2",
  local_1: "custLoc1",
  local_x: "custLocX",
  local_2: "custLoc2",
  soft_1: "custSoft1",
  soft_x: "custSoftX",
  soft_2: "custSoft2",
};

/* Only filled fields are sent: the deployed backend calls float() on every key present and
   crashed with "float() argument must be ... not 'NoneType'" when empty fields went up as null. */
function collectCustomOdds() {
  const out = {};
  Object.entries(CUSTOM_ODDS_FIELDS).forEach(([key, id]) => {
    const v = parseFloat(document.getElementById(id).value);
    if (Number.isFinite(v) && v > 1.01) out[key] = v;
  });
  return out;
}

async function startMatchWorkflow(matchText, fixtureId = null) {
  if (state.isAnalyzing || !matchText.trim()) return;
  switchView("dashboard");

  state.isAnalyzing = true;
  const startBtn = document.getElementById("startAnalysisBtn");
  startBtn.disabled = true;

  document.getElementById("welcomeEmptyState").classList.add("hidden");
  document.getElementById("workflowProgressCard").classList.remove("hidden");
  document.getElementById("analysisResultsContainer").classList.remove("hidden");
  document.getElementById("workflowLogsBox").innerHTML = "";
  document.getElementById("matchHeroBanner").innerHTML = `
    <p class="mhb-loading">
      Зареждане на официални емблеми, стартови състави и пазарни линии за <strong>${escapeHtml(matchText)}</strong>...
    </p>
  `;
  document.getElementById("reportMarkdownBody").innerHTML =
    `<p class="loading-inline-text">Извличане на данни от API-Football и генериране на българския доклад чрез Groq в Евро (€)...</p>`;
  document.getElementById("workflowPulse").classList.remove("done");

  setStepNodes(1, false);
  appendWorkflowLog(`Стартиране на работен процес SKILL.MD за: „${matchText}“${fixtureId ? " (API-Football ID #" + fixtureId + ")" : ""}`);

  state.startTimeMs = performance.now();
  clearInterval(state.timerInterval);
  state.timerInterval = setInterval(() => {
    const sec = ((performance.now() - state.startTimeMs) / 1000).toFixed(1);
    document.getElementById("workflowElapsedBadge").textContent = `${sec} сек.`;
  }, 150);

  const bankroll = parseFloat(document.getElementById("globalBankrollInput").value) || 1000;
  const custom_odds = collectCustomOdds();

  const reportBody = document.getElementById("reportMarkdownBody");
  const reportStream = createStreamRenderer([reportBody]);
  let renderedQuantJson = "";

  try {
    await consumeSsePost(
      "/api/analyze",
      { match: matchText.trim(), bankroll, currency: CURRENCY, custom_odds, fixture_id: fixtureId, language: window.I18n?.locale || "bg" },
      (ev) => {
        if (ev.type === "phase") {
          document.getElementById("workflowPhaseTitle").textContent = ev.title;
          setStepNodes(ev.step, false);
          if (ev.detail) appendWorkflowLog(ev.detail);
        } else if (ev.type === "log") {
          appendWorkflowLog(ev.message);
        } else if (ev.type === "quant_data") {
          setStepNodes(3, false);
          state.activeAnalysis = {
            match_meta: ev.match_meta,
            quant: ev.quant,
            report_markdown: "",
          };
          renderQuantSections(ev.match_meta, ev.quant);
          renderedQuantJson = JSON.stringify(ev.quant);
          playResultsReveal();
          updateChatContextBadge();
          appendWorkflowLog("Количественият модел (Шин, Диксън–Коулс, Дъчинг, 1/4 Кели в €) е изчислен.");
        } else if (ev.type === "report_chunk") {
          reportStream.push(ev.content);
        } else if (ev.type === "complete") {
          setStepNodes(4, true);
          document.getElementById("workflowPhaseTitle").textContent =
            `Анализът на ${ev.match_meta.home_team_bg} – ${ev.match_meta.away_team_bg} завърши успешно!`;
          document.getElementById("workflowPulse").classList.add("done");
          state.activeAnalysis = {
            match_meta: ev.match_meta,
            quant: ev.quant,
            report_markdown: ev.report_markdown,
          };
          reportStream.finish(ev.report_markdown);
          // Re-render (and re-reveal) only if the final numbers differ from the quant_data pass.
          if (JSON.stringify(ev.quant) !== renderedQuantJson) {
            renderQuantSections(ev.match_meta, ev.quant);
            if (!renderedQuantJson) playResultsReveal();
          }
          updateChatContextBadge();
          loadHistoryList();
          appendWorkflowLog("Верификацията по Секция 4 на SKILL.MD премина успешно.");
        } else if (ev.type === "error") {
          reportStream.abort();
          appendWorkflowLog(`ГРЕШКА: ${ev.message}`);
          document.getElementById("workflowPhaseTitle").textContent = "Възникна грешка при анализа";
          reportBody.innerHTML = `<p class="text-error">${escapeHtml(ev.message)}</p>`;
        }
      }
    );
  } catch (err) {
    reportStream.abort();
    appendWorkflowLog(`Грешка: ${err.message}`);
    reportBody.innerHTML = `<p class="text-error">Грешка при свързване: ${escapeHtml(err.message)}</p>`;
  } finally {
    clearInterval(state.timerInterval);
    state.isAnalyzing = false;
    startBtn.disabled = false;
  }
}

/* Рендериране на Match Hero с Емблеми, KPI карти в Евро (€), Диксън–Коулс и Шин */
function renderQuantSections(matchMeta, quant) {
  if (!quant || !matchMeta) return;
  const bankroll = parseFloat(document.getElementById("globalBankrollInput").value) || quant.bankroll || 1000;

  const homeName = matchMeta.home_team_bg || "Домакин";
  const awayName = matchMeta.away_team_bg || "Гост";
  const topBet = quant.highlights.best_overall;
  const blend = quant.models.blended;
  const pinBook = quant.bookmakers.find((b) => b.key === "pinnacle") || quant.bookmakers[0];
  const softBook = quant.bookmakers.find((b) => b.key === "soft") || quant.bookmakers[3];
  const stakeAmt = ((bankroll * topBet.quarter_kelly_pct) / 100).toFixed(2);
  const lineupStatus = matchMeta.lineup_status_bg || "очаквани";

  // 1. Табло на мача с големи официални емблеми
  const liveSt = matchMeta.live_state || {};
  const isLive = Boolean(liveSt.is_live);
  const centerMain = isLive
    ? `${liveSt.goals_home ?? 0} : ${liveSt.goals_away ?? 0}`
    : `${blend.lambda_home.toFixed(2)} : ${blend.lambda_away.toFixed(2)}`;
  const centerSub = isLive
    ? `НА ЖИВО • ${liveSt.elapsed || ""}' • xG ${blend.lambda_home.toFixed(2)}:${blend.lambda_away.toFixed(2)}`
    : `Очаквани голове (xG)`;

  const tac = matchMeta.tactics || {};
  const w = matchMeta.weather || {};
  const refName = (matchMeta.referee || {}).main_bg || "Очаква се";

  document.getElementById("matchHeroBanner").innerHTML = `
    <div class="mhb-top-meta">
      <span class="mhb-comp-pill">
        ${matchMeta.league_logo ? `<img class="mhb-league-logo" src="${escapeHtml(buildCrestProxyUrl(matchMeta.league_logo, ""))}" width="16" height="16" alt="" onerror="this.hidden=true" />` : ""}
        ${escapeHtml(matchMeta.competition_bg || "Футболен двубой")} • ${escapeHtml(matchMeta.round_stage_bg || "")}
      </span>
      <span>
        ${escapeHtml(matchMeta.match_date_bg || "")} ${escapeHtml(matchMeta.kickoff_time_bg || "")} ${escapeHtml(matchMeta.timezone_bg || "EET")}
        • ${escapeHtml(matchMeta.stadium_bg || matchMeta.city_bg || "")}
        ${w.temp_c !== undefined ? ` • ${escapeHtml(w.temp_c)}°C` : ""}
        • Съдия: <strong>${escapeHtml(refName)}</strong>
      </span>
    </div>
    <div class="mhb-teams-row">
      <div class="mhb-side">
        ${teamCrestHtml(matchMeta.home_logo, homeName, "crest-lg")}
        <div class="mhb-team-info">
          <h2>${escapeHtml(homeName)}</h2>
          <div class="mhb-team-sub">Схема: ${escapeHtml(tac.home_formation || "4-2-3-1")} ${tac.home_coach_bg ? "• Тр. " + escapeHtml(tac.home_coach_bg) : ""}</div>
        </div>
      </div>
      <div class="mhb-center-box">
        <div class="mhb-center-main">${escapeHtml(centerMain)}</div>
        <div class="mhb-center-sub">${escapeHtml(centerSub)}</div>
      </div>
      <div class="mhb-side away">
        <div class="mhb-team-info">
          <h2>${escapeHtml(awayName)}</h2>
          <div class="mhb-team-sub">Схема: ${escapeHtml(tac.away_formation || "4-3-3")} ${tac.away_coach_bg ? "• Тр. " + escapeHtml(tac.away_coach_bg) : ""}</div>
        </div>
        ${teamCrestHtml(matchMeta.away_logo, awayName, "crest-lg")}
      </div>
    </div>
  `;

  // 2. KPI Карти изцяло в Евро (€)
  document.getElementById("kpiCardsGrid").innerHTML = `
    <div class="kpi-card highlight-ev">
      <div class="kpi-label">Топ +EV Препоръка</div>
      <div class="kpi-value emerald" data-ev="${topBet.ev_pct}">${topBet.ev_pct > 0 ? "+" : ""}${topBet.ev_pct.toFixed(2)}% EV</div>
      <div class="kpi-sub"><strong>${escapeHtml(topBet.short_selection || topBet.selection)}</strong> @ ${topBet.k_available.toFixed(2)} (${escapeHtml(topBet.bookmaker)})</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Препоръчителен 1/4 Кели Залог (€)</div>
      <div class="kpi-value cyan">${topBet.quarter_kelly_pct.toFixed(2)}% (${stakeAmt} €)</div>
      <div class="kpi-sub">Справедлив коеф.: ${topBet.fair_odds.toFixed(2)} • Моделна вер.: ${topBet.p_model_pct.toFixed(1)}%</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Вероятности по Блендиран Модел</div>
      <div class="kpi-value">${blend.probs_pct["1"].toFixed(1)}% / ${blend.probs_pct["X"].toFixed(1)}% / ${blend.probs_pct["2"].toFixed(1)}%</div>
      <div class="kpi-sub">1 / X / 2 • Диксън–Коулс корелация ρ = -0.09</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Марж Pinnacle vs Мек Пазар &amp; Състави</div>
      <div class="kpi-value amber">${pinBook.margin_pct.toFixed(2)}% vs ${softBook.margin_pct.toFixed(2)}%</div>
      <div class="kpi-sub">Стартови състави: <strong>${escapeHtml(lineupStatus.toUpperCase())}</strong></div>
    </div>
  `;

  document.getElementById("dcMatrixSubtitle").textContent =
    `${homeName} (редове, λ=${blend.lambda_home.toFixed(2)}) срещу ${awayName} (колони, λ=${blend.lambda_away.toFixed(2)})`;

  const grid = blend.grid_6x6;
  let maxCell = 0.01;
  grid.forEach((r) => r.forEach((v) => { if (v > maxCell) maxCell = v; }));

  let hmHtml = `<table class="dc-grid-table"><thead><tr><th>Дом \\ Гост</th>`;
  for (let j = 0; j <= 5; j++) hmHtml += `<th>${j} г.</th>`;
  hmHtml += `</tr></thead><tbody>`;

  for (let i = 0; i <= 5; i++) {
    hmHtml += `<tr><th>${i} г.</th>`;
    for (let j = 0; j <= 5; j++) {
      const val = grid[i][j];
      // Home win / draw / away win cells; intensity is the share of the most likely score.
      const alpha = Math.min(0.6, Math.max(0.05, (val / maxCell) * 0.6));
      const side = i > j ? "hm-h" : i === j ? "hm-d" : "hm-a";
      hmHtml += `<td class="${side}${val >= 7 ? " hm-top" : ""}" style="--a:${alpha.toFixed(2)}">${val.toFixed(2)}%</td>`;
    }
    hmHtml += `</tr>`;
  }
  hmHtml += `</tbody></table>`;
  staggerIn(document.getElementById("kpiCardsGrid"), `${homeName}|${awayName}|${matchMeta.snapshot_timestamp || ""}`);
  document.getElementById("dcHeatmapContainer").innerHTML = hmHtml;

  let dutchHtml = `<div class="md-table-wrap"><table class="md-table"><thead><tr>
    <th>Производен пазар</th><th>Готов коеф.</th><th>Синтетичен коеф.</th><th>Предимство</th><th>Формула за Дъчинг</th>
  </tr></thead><tbody>`;
  quant.dutching.comparisons.forEach((c) => {
    const cls = c.edge_ticks > 0 ? "ev-pos-pill" : "ev-neg-pill";
    const sign = c.edge_ticks > 0 ? "+" : "";
    dutchHtml += `<tr>
      <td><strong>${escapeHtml(c.market)}</strong></td>
      <td>${c.retail_odds.toFixed(2)}</td>
      <td><strong>${c.synthetic_odds.toFixed(3)}</strong></td>
      <td><span class="${cls}">${sign}${c.edge_ticks.toFixed(1)} тика</span></td>
      <td>${escapeHtml(c.dutch_formula)}</td>
    </tr>`;
  });
  dutchHtml += `</tbody></table></div>`;
  document.getElementById("dutchingTableContainer").innerHTML = dutchHtml;

  let shinHtml = `<div class="md-table-wrap"><table class="md-table"><thead><tr>
    <th>Букмейкър / Линия</th><th>1</th><th>X</th><th>2</th><th>Марж</th><th>Параметър z</th><th>Вероятности по Шин</th><th>Справедливи коеф.</th>
  </tr></thead><tbody>`;
  quant.bookmakers.forEach((b) => {
    shinHtml += `<tr>
      <td><strong>${escapeHtml(b.name)}</strong></td>
      <td>${b.k1.toFixed(2)}</td>
      <td>${b.kx.toFixed(2)}</td>
      <td>${b.k2.toFixed(2)}</td>
      <td>${b.margin_pct.toFixed(2)}%</td>
      <td><code>${b.shin_z.toFixed(4)}</code></td>
      <td>${b.p_fair[0].toFixed(2)}% / ${b.p_fair[1].toFixed(2)}% / ${b.p_fair[2].toFixed(2)}%</td>
      <td>${b.k_fair[0].toFixed(2)} / ${b.k_fair[1].toFixed(2)} / ${b.k_fair[2].toFixed(2)}</td>
    </tr>`;
  });
  shinHtml += `</tbody></table></div>`;
  document.getElementById("shinDetailedContainer").innerHTML = shinHtml;

  const an = quant.anomalies;
  document.getElementById("anomaliesCardsContainer").innerHTML = `
    <div class="anomaly-card">
      <h4>1. ${escapeHtml(an.derivative_mispricing.title)}</h4>
      <p>Готовият пазар <strong>${escapeHtml(an.derivative_mispricing.market)}</strong> е оценен на <strong>${an.derivative_mispricing.retail_odds.toFixed(2)}</strong> срещу синтетичен коефициент <strong>${an.derivative_mispricing.synthetic_odds.toFixed(3)}</strong> (${an.derivative_mispricing.edge_ticks > 0 ? "+" : ""}${an.derivative_mispricing.edge_ticks.toFixed(1)} тика предимство чрез: ${escapeHtml(an.derivative_mispricing.formula)}).</p>
    </div>
    <div class="anomaly-card">
      <h4>2. ${escapeHtml(an.soft_book_compression.title)}</h4>
      <p>Фаворитът <strong>${escapeHtml(an.soft_book_compression.outcome)}</strong> при ${escapeHtml(an.soft_book_compression.soft_book)} е компресиран на <strong>${an.soft_book_compression.soft_odds.toFixed(2)}</strong> спрямо острата линия <strong>${an.soft_book_compression.pinnacle_odds.toFixed(2)}</strong> (разлика ${an.soft_book_compression.compression_ticks.toFixed(1)} тика; +${an.soft_book_compression.margin_diff_pct.toFixed(2)}% по-висок марж).</p>
    </div>
    <div class="anomaly-card">
      <h4>3. ${escapeHtml(an.totals_line_lag.title)}</h4>
      <p>Спрямо референтната линия <strong>${escapeHtml(an.totals_line_lag.pinnacle_line)}</strong> (@ ${an.totals_line_lag.pinnacle_odds.toFixed(2)}), селекцията <strong>${escapeHtml(an.totals_line_lag.retail_market)}</strong> при ${escapeHtml(an.totals_line_lag.retail_book)} (@ ${an.totals_line_lag.retail_odds.toFixed(2)}) носи <strong>${an.totals_line_lag.ev_pct > 0 ? "+" : ""}${an.totals_line_lag.ev_pct.toFixed(2)}% EV</strong>.</p>
    </div>
    <div class="anomaly-card">
      <h4>4. ${escapeHtml(an.public_score_and_props.title)}</h4>
      <p>Публичният натиск компресира <strong>${escapeHtml(an.public_score_and_props.compressed_score)}</strong> до ${an.public_score_and_props.compressed_odds.toFixed(2)} (справедлив ${an.public_score_and_props.compressed_fair.toFixed(2)}), докато <strong>${escapeHtml(an.public_score_and_props.value_score)}</strong> остава на <strong>${an.public_score_and_props.value_score_odds.toFixed(2)}</strong> (${an.public_score_and_props.value_score_ev > 0 ? "+" : ""}${an.public_score_and_props.value_score_ev.toFixed(2)}% EV).</p>
    </div>
  `;

  document.getElementById("verificationChecklistContainer").innerHTML = quant.verification_checklist
    .map(
      (c) => `
      <div class="checklist-item">
        <div class="check-icon${c.passed ? "" : " is-warn"}">${c.passed ? "✓" : "!"}</div>
        <div>
          <strong class="checklist-title">${escapeHtml(c.dimension)}</strong>
          <span class="checklist-detail">${escapeHtml(c.detail)}</span>
        </div>
      </div>`
    )
    .join("");
}

/* Чат функционалност */
function appendChatMessage(containerEl, role, htmlContent, compact = false) {
  const bubble = document.createElement("div");
  bubble.className = `chat-bubble ${role}${compact ? " compact" : ""}`;
  const roleLabel = role === "user" ? "Вие" : "D3VIG";
  bubble.innerHTML = `
    <div class="bubble-role">${roleLabel}</div>
    <div class="bubble-content">${htmlContent}</div>
  `;
  containerEl.appendChild(bubble);
  containerEl.scrollTop = containerEl.scrollHeight;
  return bubble.querySelector(".bubble-content");
}

function detectMatchTriggerPhrase(text) {
  const m = text.trim();
  const triggerRegex = /^(?:анализирай|проучи|изследвай|пълен доклад за|мач)\s+(.+[-–—vsсрещу].+)$/i;
  const hit = m.match(triggerRegex);
  if (hit) return hit[1].trim();
  if (/^[А-Яа-яA-Za-z0-9.\s]{3,35}\s*(?:[-–—]|vs\.?|срещу)\s*[А-Яа-яA-Za-z0-9.\s]{3,35}$/i.test(m)) {
    return m;
  }
  return null;
}

async function sendChatPrompt(userText) {
  const text = userText.trim();
  if (!text) return;

  const mainBox = document.getElementById("mainChatMessages");
  const drawerBox = document.getElementById("drawerChatMessages");

  appendChatMessage(mainBox, "user", escapeHtml(text), false);
  appendChatMessage(drawerBox, "user", escapeHtml(text), true);

  const matchCandidate = detectMatchTriggerPhrase(text);
  state.chatHistory.push({ role: "user", content: text });

  const mainAssistantContent = appendChatMessage(mainBox, "assistant", "<em>Генериране на отговор чрез Groq...</em>", false);
  const drawerAssistantContent = appendChatMessage(drawerBox, "assistant", "<em>Генериране...</em>", true);

  const drawerEl = document.getElementById("quickChatDrawer");
  const chatStream = createStreamRenderer([mainAssistantContent, drawerAssistantContent], () => {
    // Follow the stream only if the reader is already at the bottom; never yank them back up.
    // Visibility comes from app state, not layout reads, so hidden panes cost no reflow.
    const followMain = state.activeView === "chat" && isPinnedToBottom(mainBox);
    const followDrawer = isShown(drawerEl) && isPinnedToBottom(drawerBox);
    return () => {
      if (followMain) mainBox.scrollTop = mainBox.scrollHeight;
      if (followDrawer) drawerBox.scrollTop = drawerBox.scrollHeight;
    };
  });
  try {
    await consumeSsePost(
      "/api/chat",
      {
        messages: state.chatHistory.slice(-CHAT_CONTEXT_MESSAGES),
        active_analysis: state.activeAnalysis,
        language: window.I18n?.locale || "bg",
      },
      (ev) => {
        if (ev.type === "chat_chunk") {
          chatStream.push(ev.content);
        } else if (ev.type === "error") {
          chatStream.abort();
          mainAssistantContent.innerHTML = `<span class="text-error">${escapeHtml(ev.message)}</span>`;
          drawerAssistantContent.innerHTML = `<span class="text-error">${escapeHtml(ev.message)}</span>`;
        }
      }
    );
    const accum = chatStream.text;
    if (accum) chatStream.finish();
    state.chatHistory.push({ role: "assistant", content: accum });

    if (matchCandidate) {
      const btnWrap = document.createElement("div");
      btnWrap.className = "bubble-action";
      const runBtn = document.createElement("button");
      runBtn.type = "button";
      runBtn.className = "btn-utility accent";
      runBtn.textContent = `Стартирай пълен 4-стъпков SKILL.MD доклад за „${matchCandidate}“ →`;
      runBtn.addEventListener("click", () => {
        document.getElementById("matchQueryInput").value = matchCandidate;
        setDrawerOpen(false);
        startMatchWorkflow(matchCandidate, null);
      });
      btnWrap.appendChild(runBtn);
      mainAssistantContent.appendChild(btnWrap);

      const btnWrap2 = btnWrap.cloneNode(true);
      btnWrap2.querySelector("button").addEventListener("click", () => {
        document.getElementById("matchQueryInput").value = matchCandidate;
        setDrawerOpen(false);
        startMatchWorkflow(matchCandidate, null);
      });
      drawerAssistantContent.appendChild(btnWrap2);
    }
  } catch (err) {
    chatStream.abort();
    mainAssistantContent.textContent = `Грешка: ${err.message}`;
    drawerAssistantContent.textContent = `Грешка: ${err.message}`;
  }
}

/* Квантов Калкулатор в Евро (€) */
async function runCalculator() {
  const bankroll = parseFloat(document.getElementById("globalBankrollInput").value) || 1000;
  const payload = {
    k1: parseFloat(document.getElementById("calcK1").value) || 1.94,
    kx: parseFloat(document.getElementById("calcKX").value) || 4.27,
    k2: parseFloat(document.getElementById("calcK2").value) || 3.52,
    lambda_home: parseFloat(document.getElementById("calcLH").value) || 1.68,
    lambda_away: parseFloat(document.getElementById("calcLA").value) || 1.24,
    rho: parseFloat(document.getElementById("calcRho").value) || -0.09,
    p_model_pct: parseFloat(document.getElementById("calcProb").value) || 51.5,
    k_available: parseFloat(document.getElementById("calcAvailOdds").value) || 2.06,
    retail_dc_1x: parseFloat(document.getElementById("calcRetail1X").value) || 1.25,
    bankroll,
  };

  try {
    const resp = await fetch("/api/calculate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const d = await resp.json();
    if (!d.ok) return;

    const evSign = d.ev_kelly.ev_pct > 0 ? "+" : "";
    const evCls = d.ev_kelly.ev_pct > 0 ? "ev-pos-pill" : "ev-neg-pill";
    const dc = d.dixon_coles;
    const sh = d.shin;

    document.getElementById("calcOutputBody").innerHTML = `
      <div class="calc-results-stack">
        <div class="anomaly-card tone-ev">
          <h4>Оценка на +EV и Дробен Четвърт-Кели (€)</h4>
          <p>Очаквана стойност: <span class="${evCls}">${evSign}${d.ev_kelly.ev_pct.toFixed(2)}% EV</span> • Справедлив коеф.: <strong>${d.ev_kelly.fair_odds.toFixed(2)}</strong></p>
          <p>Препоръчителен 1/4 Кели залог: <strong>${d.ev_kelly.quarter_kelly_pct.toFixed(2)}%</strong> (<strong>${d.ev_kelly.stake_currency.toFixed(2)} €</strong>)</p>
        </div>

        <div class="anomaly-card tone-shin">
          <h4>Модел на Шин (Марж: ${sh.margin_pct.toFixed(2)}%, z = ${sh.shin_z.toFixed(4)})</h4>
          <p>Истински вероятности (Шин): <strong>${sh.p_fair[0].toFixed(2)}% / ${sh.p_fair[1].toFixed(2)}% / ${sh.p_fair[2].toFixed(2)}%</strong></p>
          <p>Справедливи коефициенти: <strong>${sh.k_fair[0].toFixed(2)} / ${sh.k_fair[1].toFixed(2)} / ${sh.k_fair[2].toFixed(2)}</strong></p>
          <p>Синтетичен 1X (Дъчинг): <strong>${d.dutching.synth_1x.toFixed(3)}</strong> (срещу готов 1X @ ${payload.retail_dc_1x.toFixed(2)})</p>
        </div>

        <div class="anomaly-card">
          <h4>Проекция на Диксън–Коулс (λ = ${dc.lambda_home.toFixed(2)} : ${dc.lambda_away.toFixed(2)}, ρ = ${dc.rho})</h4>
          <p>Вероятности 1 / X / 2: <strong>${dc.probs_pct["1"].toFixed(2)}% / ${dc.probs_pct["X"].toFixed(2)}% / ${dc.probs_pct["2"].toFixed(2)}%</strong></p>
          <p>Над 2.5 гола: <strong>${dc.probs_pct.over_25.toFixed(2)}%</strong> • Под 2.5: <strong>${dc.probs_pct.under_25.toFixed(2)}%</strong> • Г/Г Да: <strong>${dc.probs_pct.btts_yes.toFixed(2)}%</strong></p>
          <p>Водещи точни резултати: ${dc.top_scores.slice(0, 4).map((s) => `<strong>${s.score}</strong> (${s.prob_pct.toFixed(1)}%)`).join(", ")}</p>
        </div>
      </div>
    `;
  } catch (_) {}
}

function bindEvents() {
  // Странична навигация
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view));
  });

  // Мобилна долна навигация
  document.querySelectorAll(".mob-nav-item[data-mob-view]").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.mobView));
  });
  document.getElementById("mobMoreMenuBtn").addEventListener("click", openMobileSidebar);

  document.getElementById("mobileMenuBtn").addEventListener("click", openMobileSidebar);
  document.getElementById("closeSidebarMobileBtn").addEventListener("click", closeMobileSidebar);
  document.getElementById("sidebarBackdrop").addEventListener("click", closeMobileSidebar);

  // PWA Бутони и Модал
  document.getElementById("topInstallPwaBtn").addEventListener("click", handleInstallPwaClick);
  document.getElementById("sidebarInstallPwaBtn").addEventListener("click", handleInstallPwaClick);
  document.getElementById("closePwaModalBtn").addEventListener("click", () => {
    hideEl(document.getElementById("pwaModalBackdrop"));
  });
  document.getElementById("dismissPwaModalBtn").addEventListener("click", () => {
    hideEl(document.getElementById("pwaModalBackdrop"));
  });
  document.getElementById("nativePwaPromptBtn").addEventListener("click", async () => {
    if (state.deferredPwaPrompt) {
      state.deferredPwaPrompt.prompt();
      await state.deferredPwaPrompt.userChoice;
      state.deferredPwaPrompt = null;
      hideEl(document.getElementById("pwaModalBackdrop"));
    }
  });

  document.getElementById("openAllLiveBtn").addEventListener("click", () => switchView("live"));
  document.getElementById("refreshLiveBtn").addEventListener("click", () => loadLiveMatches(true));

  document.getElementById("liveFilterInput").addEventListener("input", () => {
    if (state.filterRaf) cancelAnimationFrame(state.filterRaf);
    state.filterRaf = requestAnimationFrame(applyLiveFilter);
  });

  // One delegated listener instead of two per card per refresh.
  document.getElementById("liveMatchesGrid").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-action]");
    const card = btn && btn.closest(".live-match-card");
    const entry = card && liveCards.get(card.dataset.fid);
    if (!entry) return;
    const m = entry.m;
    if (btn.dataset.action === "inspect") {
      openLiveMatchInspector(m.fixture_id, m.label_bg, btn);
    } else {
      document.getElementById("matchQueryInput").value = m.label_bg;
      startMatchWorkflow(m.label_bg, m.fixture_id);
    }
  });

  document.getElementById("closeInspectorBtn").addEventListener("click", closeLiveMatchInspector);
  document.getElementById("inspectorBackdrop")?.addEventListener("click", closeLiveMatchInspector);

  document.getElementById("inspectorRunSkillBtn").addEventListener("click", () => {
    if (state.inspectedFixture) {
      closeLiveMatchInspector();
      document.getElementById("matchQueryInput").value = state.inspectedFixture.label_bg;
      startMatchWorkflow(state.inspectedFixture.label_bg, state.inspectedFixture.fixture_id);
    }
  });

  document.querySelectorAll(".subtab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.subtab;
      document.querySelectorAll(".subtab-btn").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".subtab-panel").forEach((p) => p.classList.toggle("active", p.id === `subtab-${target}`));
    });
  });

  document.getElementById("toggleCustomOddsBtn").addEventListener("click", (e) => {
    const odds = document.getElementById("customOddsDrawer");
    const open = !isShown(odds);
    if (open) showEl(odds);
    else hideEl(odds);
    e.currentTarget.setAttribute("aria-expanded", String(open));
  });

  document.getElementById("matchAnalyzeForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const val = document.getElementById("matchQueryInput").value;
    startMatchWorkflow(val, null);
  });

  document.querySelectorAll("#upcomingFixturesChips .fixture-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const m = chip.dataset.match;
      document.getElementById("matchQueryInput").value = m;
      startMatchWorkflow(m, null);
    });
  });

  document.getElementById("globalBankrollInput").addEventListener("change", () => {
    if (state.activeAnalysis && state.activeAnalysis.quant) {
      renderQuantSections(state.activeAnalysis.match_meta, state.activeAnalysis.quant);
    }
    runCalculator();
  });

  document.getElementById("copyReportBtn").addEventListener("click", async () => {
    if (!state.activeAnalysis?.report_markdown) return;
    await navigator.clipboard.writeText(state.activeAnalysis.report_markdown);
    const btn = document.getElementById("copyReportBtn");
    const prev = btn.textContent;
    btn.textContent = "Копирано!";
    setTimeout(() => (btn.textContent = prev), 1800);
  });

  document.getElementById("downloadReportBtn").addEventListener("click", () => {
    if (!state.activeAnalysis?.report_markdown) return;
    const mm = state.activeAnalysis.match_meta || {};
    const fname = `Анализ_${mm.home_team_bg || "Мач"}_${mm.away_team_bg || "Доклад"}.md`.replace(/\s+/g, "_");
    const blob = new Blob([state.activeAnalysis.report_markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = fname;
    a.click();
    URL.revokeObjectURL(url);
  });

  document.getElementById("askChatAboutMatchBtn").addEventListener("click", () => {
    setDrawerOpen(true);
    document.getElementById("drawerChatInput").focus({ preventScroll: true });
  });

  document.getElementById("quickChatDrawerBtn").addEventListener("click", () => {
    setDrawerOpen(!isShown(document.getElementById("quickChatDrawer")));
  });
  document.getElementById("closeDrawerBtn").addEventListener("click", () => setDrawerOpen(false));

  // Escape closes the top-most overlay.
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const modal = document.getElementById("pwaModalBackdrop");
    if (isShown(modal)) return void hideEl(modal);
    if (isShown(document.getElementById("quickChatDrawer"))) return void setDrawerOpen(false);
    if (isShown(document.getElementById("liveMatchInspector"))) return void closeLiveMatchInspector();
    if (document.getElementById("sidebar").classList.contains("open")) closeMobileSidebar();
  });

  // Empty-state actions jump to the view that fixes them.
  document.addEventListener("click", (e) => {
    const target = e.target.closest?.("[data-goto-view]");
    if (target) switchView(target.dataset.gotoView);
  });

  document.getElementById("mainChatForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = document.getElementById("mainChatInput");
    const val = inp.value;
    inp.value = "";
    sendChatPrompt(val);
  });

  document.getElementById("drawerChatForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = document.getElementById("drawerChatInput");
    const val = inp.value;
    inp.value = "";
    sendChatPrompt(val);
  });

  document.querySelectorAll(".prompt-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      if (pill.dataset.matchRun) {
        document.getElementById("matchQueryInput").value = pill.dataset.matchRun;
        startMatchWorkflow(pill.dataset.matchRun, null);
      } else if (pill.dataset.prompt) {
        sendChatPrompt(pill.dataset.prompt);
      }
    });
  });

  document.getElementById("runFullWorkflowFromChatBtn").addEventListener("click", () => {
    const inpVal = document.getElementById("mainChatInput").value.trim();
    if (inpVal) {
      document.getElementById("matchQueryInput").value = inpVal;
      document.getElementById("mainChatInput").value = "";
      startMatchWorkflow(inpVal, null);
    } else {
      switchView("dashboard");
      document.getElementById("matchQueryInput").focus();
    }
  });

  document.getElementById("clearChatBtn").addEventListener("click", () => {
    state.chatHistory = [];
    document.getElementById("mainChatMessages").innerHTML = `
      <div class="chat-bubble assistant">
        <div class="bubble-role">D3VIG</div>
        <div class="bubble-content">Историята на чата е изчистена. Въведете нов мач за проучване или изберете среща на живо!</div>
      </div>
    `;
    document.getElementById("drawerChatMessages").innerHTML = `
      <div class="chat-bubble assistant compact">
        <div class="bubble-content">Чатът е готов за нови въпроси в Евро (€)!</div>
      </div>
    `;
  });

  document.getElementById("quantCalcForm").addEventListener("submit", (e) => {
    e.preventDefault();
    runCalculator();
  });

  // Настройки (Groq + API-Football, Валута: Евро €)
  document.getElementById("settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const keyVal = document.getElementById("settingsApiKeyInput").value.trim();
    const afKeyVal = document.getElementById("settingsAfKeyInput").value.trim();
    const bankrollVal = parseFloat(document.getElementById("settingsBankrollInput").value) || 1000;
    const msgEl = document.getElementById("settingsFeedbackMsg");
    msgEl.textContent = "Запазване и проверка на връзката с Groq API и API-Football...";

    const payload = { default_bankroll: bankrollVal, currency: CURRENCY };
    if (keyVal) payload.groq_api_key = keyVal;
    if (afKeyVal) payload.apifootball_key = afKeyVal;

    const resp = await fetch("/api/config", {
      method: "POST",
      headers: adminHeaders(),
      body: JSON.stringify(payload),
    });
    const d = await resp.json();
    if (d.ok) {
      document.getElementById("globalBankrollInput").value = bankrollVal;
      document.getElementById("settingsKeyStatus").textContent = `Интегриран ключ: ${d.masked_key} • Модел: ${d.model} • Активен`;
      if (d.apifootball && d.apifootball.ok) {
        updateAfQuotaBadges(d.apifootball.quota, d.apifootball.masked_key);
      }
      document.getElementById("settingsApiKeyInput").value = "";
      document.getElementById("settingsAfKeyInput").value = "";
      msgEl.textContent = "Настройките са запазени успешно! Банката е обновена в Евро (€).";
    } else if (d.saved) {
      // Stored, but the Groq check failed (e.g. no key yet): don't report the save as lost.
      document.getElementById("globalBankrollInput").value = bankrollVal;
      document.getElementById("settingsApiKeyInput").value = "";
      document.getElementById("settingsAfKeyInput").value = "";
      if (d.apifootball && d.apifootball.ok) {
        updateAfQuotaBadges(d.apifootball.quota, d.apifootball.masked_key);
      }
      msgEl.textContent = `Настройките са запазени. Groq: ${d.error}`;
    } else {
      msgEl.textContent = `Грешка: ${d.error}`;
    }
  });

  document.getElementById("testGroqBtn").addEventListener("click", async () => {
    const msgEl = document.getElementById("settingsFeedbackMsg");
    msgEl.textContent = "Тестване на връзката с Groq API...";
    const resp = await fetch("/api/config", {
      method: "POST",
      headers: adminHeaders(),
      body: JSON.stringify({ action: "test" }),
    });
    const d = await resp.json();
    msgEl.textContent = d.ok
      ? `Успешна връзка с Groq API! Активен модел: ${d.model} (${d.masked_key})`
      : `Грешка при тест на Groq: ${d.error}`;
  });

  document.getElementById("testAfBtn").addEventListener("click", async () => {
    const msgEl = document.getElementById("settingsFeedbackMsg");
    msgEl.textContent = "Проверка на статуса и дневната квота в API-Football.com...";
    const resp = await fetch("/api/config", {
      method: "POST",
      headers: adminHeaders(),
      body: JSON.stringify({ action: "test_apifootball" }),
    });
    const d = await resp.json();
    if (d.ok) {
      updateAfQuotaBadges(d.quota, d.masked_key);
      msgEl.textContent = `API-Football е активен (${d.masked_key})! План: ${d.quota.plan} • Оставащи заявки днес: ${d.quota.remaining_day} / ${d.quota.limit_day}`;
    } else {
      msgEl.textContent = `Грешка при API-Football: ${d.error}`;
    }
  });
}

document.addEventListener("DOMContentLoaded", initApp);
window.addEventListener("localechange", () => {
  if (state?.activeView) switchView(state.activeView, { push: false, animate: false });
});
