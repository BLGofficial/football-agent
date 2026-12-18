/* Квантов +EV Футболен Агент • SKILL.MD & API-Football — PWA Клиентско приложение (100% Български • Евро €) */

const CURRENCY = "€";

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
    sub: "Работен процес SKILL.MD • Данни и емблеми в реално време от API-Football • Валута: Евро (€)",
  },
  live: {
    title: "Мачове на Живо в Реално Време (API-Football.com)",
    sub: "Официални емблеми, текущи резултати, статистика на живо, стартови 11 и In-Play +EV анализ",
  },
  chat: {
    title: "Агентен Чат Бокс (Groq ИИ + SKILL.MD)",
    sub: "Интерактивен количествен консултант и изследовател на футболни мачове в Евро (€)",
  },
  calculator: {
    title: "Квантов Калкулатор (+EV, Модел на Шин, Дъчинг & Диксън–Коулс)",
    sub: "Директни математически симулации по формулите от Стъпка 2 на SKILL.MD в Евро (€)",
  },
  skill: {
    title: "Вграден Skill Файл (SKILL.MD Спецификация)",
    sub: "Пълната интегрирана методология от Football Betting Market Analysis Skill.pdf",
  },
  history: {
    title: "Архив на Генерираните Анализи и Доклади",
    sub: "Запазени проучвания на мачове с официални емблеми и +EV разчети в Евро (€)",
  },
  settings: {
    title: "Настройки на Системата и API Ключове (Groq & API-Football)",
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

/**
 * Coalesce streamed markdown chunks into at most one render per ~50 ms frame.
 * Re-parsing the whole report on every token made rendering O(n²) and janked phones.
 */
function createStreamRenderer(targets, onRender) {
  let text = "";
  let scheduled = false;
  let lastRender = 0;
  let done = false;
  const render = (withCaret) => {
    const html = renderMarkdown(text);
    targets.forEach((el) => {
      el.innerHTML = html;
      if (withCaret) appendStreamCaret(el);
    });
    lastRender = performance.now();
    if (onRender) onRender();
  };
  return {
    push(chunk) {
      text += chunk;
      if (scheduled || done) return;
      scheduled = true;
      const wait = Math.max(0, 50 - (performance.now() - lastRender));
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

function teamCrestHtml(logoUrl, teamName, sizeClass = "crest-md") {
  const mono = escapeHtml(getTeamMonogram(teamName));
  const src = buildCrestProxyUrl(logoUrl, teamName);
  if (!src) {
    return `<span class="team-crest ${sizeClass}" title="${escapeHtml(teamName)}"><span class="crest-monogram">${mono}</span></span>`;
  }
  return `
    <span class="team-crest ${sizeClass}" title="${escapeHtml(teamName)}">
      <img src="${escapeHtml(src)}" alt="${escapeHtml(teamName)}" loading="lazy" decoding="async"
           onerror="this.style.display='none';this.nextElementSibling.style.display='inline';" />
      <span class="crest-monogram" style="display:none;">${mono}</span>
    </span>
  `;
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
        html += '<pre style="background:rgba(5,10,20,0.85);padding:13px;border-radius:9px;overflow-x:auto;margin:10px 0;"><code>';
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
      html += '<hr style="border:none;border-top:1px solid rgba(148,187,233,0.18);margin:20px 0;" />';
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

  // Поддръжка за PWA стартови преки пътища и споделими адреси (?view=live | ?view=chat ...)
  const startView = viewFromLocation();
  history.replaceState({ view: startView }, "", viewUrl(startView));
  switchView(startView, { push: false, animate: false });
  window.addEventListener("popstate", (e) => {
    switchView(e.state?.view || viewFromLocation(), { push: false });
  });

  // Декориране на първоначалните статични чипове с емблеми
  decorateStaticUpcomingChips();

  try {
    const hResp = await fetch("/api/health");
    const hData = await hResp.json();
    if (hData.ok) {
      const groqOn = hData.groq_configured !== false;
      const afOn = hData.apifootball_configured !== false;
      setStatus("sidebarStatusDot", "sidebarStatusText", groqOn, groqOn ? "Groq API: Активен" : "Groq API: Не е конфигуриран");
      setStatus("sidebarAfStatusDot", "sidebarAfStatusText", afOn, afOn ? "API-Football: Активен" : "API-Football: Не е конфигуриран");
      document.getElementById("sidebarModelText").textContent = `Модел: ${hData.model}`;
      document.getElementById("settingsKeyStatus").textContent = groqOn
        ? `Интегриран ключ: ${hData.masked_key} • Модел: ${hData.model} • Активен`
        : "Groq ключът не е конфигуриран. Добавете GROQ_API_KEY или въведете ключ по-долу.";
      document.getElementById("liveQuotaBadge").textContent = afOn ? "API квота: Активна" : "API квота: Няма ключ";
      if (!afOn) {
        document.getElementById("settingsAfKeyStatus").textContent =
          "API-Football ключът не е конфигуриран. Добавете APIFOOTBALL_KEY или въведете ключ по-долу.";
      } else if (hData.apifootball_masked_key) {
        updateAfQuotaBadges(hData.apifootball_quota || {}, hData.apifootball_masked_key);
      }
      const defBankroll = hData.default_bankroll || 1000;
      document.getElementById("globalBankrollInput").value = defBankroll;
      document.getElementById("settingsBankrollInput").value = defBankroll;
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
async function loadLiveMatches(forceRefresh = false) {
  const refreshBtn = document.getElementById("refreshLiveBtn");
  if (refreshBtn) refreshBtn.disabled = true;

  try {
    const url = forceRefresh ? "/api/live?refresh=1" : "/api/live";
    const resp = await fetch(url);
    const data = await resp.json();
    const dashChips = document.getElementById("dashboardLiveChips");
    const grid = document.getElementById("liveMatchesGrid");
    dashChips.removeAttribute("aria-busy");
    grid.removeAttribute("aria-busy");
    if (!data.ok) {
      const msg = data.error || "Мачовете на живо са недостъпни в момента.";
      const needsKey = data.configured === false;
      dashChips.innerHTML = `<span class="loading-inline-text">${escapeHtml(msg)}</span>`;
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

    // 1. Рендериране на лентата с мачове на живо и емблеми в Главното табло
    if (count === 0) {
      dashChips.innerHTML = `<span class="loading-inline-text">В момента няма активни срещи на живо.</span>`;
    } else {
      dashChips.innerHTML = "";
      state.liveMatches.slice(0, 6).forEach((m) => {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "fixture-chip live-chip";
        const minTxt = m.minute_str || m.status_bg;
        chip.title = `${m.league_bg} (${m.country_bg}) — Кликнете за пълен +EV анализ на живо!`;
        chip.innerHTML = `
          <span class="chip-min-tag">${escapeHtml(minTxt)}</span>
          ${teamCrestHtml(m.home_logo, m.home_bg, "crest-xs")}
          <span>${escapeHtml(m.home_bg)}</span>
          <span class="chip-score-pill">${m.goals_home ?? 0}:${m.goals_away ?? 0}</span>
          <span>${escapeHtml(m.away_bg)}</span>
          ${teamCrestHtml(m.away_logo, m.away_bg, "crest-xs")}
        `;
        chip.addEventListener("click", () => {
          document.getElementById("matchQueryInput").value = m.label_bg;
          startMatchWorkflow(m.label_bg, m.fixture_id);
        });
        dashChips.appendChild(chip);
      });
      staggerIn(dashChips, `live-${data.updated_at || ""}-${count}`);
    }

    // 2. Рендериране на пълната решетка в „Мачове на Живо“
    renderLiveMatchesGrid(true);
  } catch (err) {
    const msg = `Грешка при зареждане на мачовете на живо: ${err.message}`;
    document.getElementById("liveMatchesGrid").innerHTML = emptyStateHtml(msg);
    document.getElementById("dashboardLiveChips").innerHTML = `<span class="loading-inline-text">${escapeHtml(msg)}</span>`;
  } finally {
    if (refreshBtn) refreshBtn.disabled = false;
  }
}

function renderLiveMatchesGrid(animate = false) {
  const grid = document.getElementById("liveMatchesGrid");
  const filterQ = (document.getElementById("liveFilterInput")?.value || "").trim().toLowerCase();

  const filtered = state.liveMatches.filter((m) => {
    if (!filterQ) return true;
    const hay = `${m.home_bg} ${m.away_bg} ${m.home_en} ${m.away_en} ${m.league_bg} ${m.country_bg}`.toLowerCase();
    return hay.includes(filterQ);
  });

  if (filtered.length === 0) {
    grid.innerHTML = emptyStateHtml(
      state.liveMatches.length === 0 ? "В момента няма активни срещи на живо." : "Няма намерени мачове на живо по зададения филтър."
    );
    return;
  }

  const frag = document.createDocumentFragment();
  filtered.forEach((m) => {
    const card = document.createElement("div");
    card.className = "live-match-card";
    const lgLogo = m.league_logo
      ? `<img class="lmc-league-logo" src="${escapeHtml(buildCrestProxyUrl(m.league_logo, ""))}" alt="" loading="lazy" decoding="async" onerror="this.style.display='none'" />`
      : "";
    const lastEv = m.events && m.events.length > 0 ? m.events[m.events.length - 1] : null;
    const evLine = lastEv
      ? `${lastEv.minute} ${lastEv.type_bg} – ${lastEv.player}`
      : `Полувреме: ${m.halftime_score}`;

    card.innerHTML = `
      <div class="lmc-top">
        <div class="lmc-league-wrap">
          ${lgLogo}
          <span class="lmc-league">${escapeHtml(m.country_bg)} • ${escapeHtml(m.league_bg)}</span>
        </div>
        <span class="lmc-minute-badge"><span class="live-red-dot"></span> ${escapeHtml(m.status_bg)} ${escapeHtml(m.minute_str)}</span>
      </div>
      <div class="lmc-scoreboard">
        <div class="lmc-team">
          ${teamCrestHtml(m.home_logo, m.home_bg, "crest-md")}
          <span class="lmc-team-name">${escapeHtml(m.home_bg)}</span>
        </div>
        <div class="lmc-score">${m.goals_home ?? 0} : ${m.goals_away ?? 0}</div>
        <div class="lmc-team away">
          <span class="lmc-team-name">${escapeHtml(m.away_bg)}</span>
          ${teamCrestHtml(m.away_logo, m.away_bg, "crest-md")}
        </div>
      </div>
      <div class="lmc-meta">
        <span>Стадион: ${escapeHtml(m.venue_name || m.city || "Официален")}</span>
        <span>${escapeHtml(m.referee ? "Съдия: " + m.referee : evLine)}</span>
      </div>
      <div class="lmc-actions">
        <button type="button" class="btn-utility inspect-live-btn">Статистика &amp; Състави</button>
        <button type="button" class="btn-utility accent analyze-live-btn">+EV Анализ (SKILL.MD)</button>
      </div>
    `;

    card.querySelector(".inspect-live-btn").addEventListener("click", () => {
      openLiveMatchInspector(m.fixture_id, m.label_bg);
    });
    card.querySelector(".analyze-live-btn").addEventListener("click", () => {
      document.getElementById("matchQueryInput").value = m.label_bg;
      startMatchWorkflow(m.label_bg, m.fixture_id);
    });

    frag.appendChild(card);
  });

  grid.innerHTML = "";
  grid.appendChild(frag);
  // Typing in the filter re-renders constantly; only fresh data animates in.
  if (animate) staggerIn(grid, `grid-${state.liveMatches.length}-${Date.now()}`);
  else grid.classList.remove("stagger-in");
}

async function openLiveMatchInspector(fixtureId, labelBg) {
  const inspector = document.getElementById("liveMatchInspector");
  const bodyEl = document.getElementById("inspectorBody");
  showEl(inspector);
  document.getElementById("inspectorTitle").textContent = `Инспектор на Живо: ${labelBg}`;
  bodyEl.innerHTML = `<p class="loading-inline-text">Извличане на емблеми, статистика, официални стартови състави и коефициенти...</p>`;
  inspector.scrollIntoView({ behavior: "smooth", block: "nearest" });

  state.inspectedFixture = { fixture_id: fixtureId, label_bg: labelBg };

  try {
    const resp = await fetch(`/api/live/${encodeURIComponent(fixtureId)}`);
    const d = await resp.json();
    if (!d.ok) {
      bodyEl.innerHTML = `<p style="color:var(--accent-rose-bright);">Няма детайлни данни за този мач.</p>`;
      return;
    }
    updateAfQuotaBadges(d.quota);

    const c = d.card || {};
    // Хедър табло с емблеми
    const scoreboardBanner = `
      <div class="lmc-scoreboard" style="margin-bottom:16px;">
        <div class="lmc-team">
          ${teamCrestHtml(c.home_logo, c.home_bg, "crest-md")}
          <span class="lmc-team-name">${escapeHtml(c.home_bg)}</span>
        </div>
        <div class="lmc-score">${c.goals_home ?? 0} : ${c.goals_away ?? 0} <small style="font-size:12px;color:#fda4af;margin-left:6px;">${escapeHtml(c.minute_str || c.status_bg)}</small></div>
        <div class="lmc-team away">
          <span class="lmc-team-name">${escapeHtml(c.away_bg)}</span>
          ${teamCrestHtml(c.away_logo, c.away_bg, "crest-md")}
        </div>
      </div>
    `;

    // 1. Статистика прогрес барове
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
                <span style="color:var(--text-secondary);">${escapeHtml(s.label_bg)}</span>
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

    // 2. Коефициенти на живо + Pinnacle / Betano / Bet365
    const pmBooks = (d.prematch_odds || {}).books_1x2 || {};
    const lo = d.live_odds || {};
    let oddsHtml = `<div class="md-table-wrap"><table class="md-table"><thead><tr><th>Букмейкър</th><th>1</th><th>X</th><th>2</th></tr></thead><tbody>`;
    if (lo.live_1x2) {
      oddsHtml += `<tr><td><strong style="color:#fda4af;">На Живо (${escapeHtml(c.minute_str)})</strong></td><td><strong>${lo.live_1x2.k1.toFixed(2)}</strong></td><td><strong>${lo.live_1x2.kx.toFixed(2)}</strong></td><td><strong>${lo.live_1x2.k2.toFixed(2)}</strong></td></tr>`;
    }
    ["Pinnacle", "Betano", "Bet365", "Betfair"].forEach((bn) => {
      if (pmBooks[bn]) {
        oddsHtml += `<tr><td>${escapeHtml(bn)} (Пре-мач)</td><td>${pmBooks[bn].k1.toFixed(2)}</td><td>${pmBooks[bn].kx.toFixed(2)}</td><td>${pmBooks[bn].k2.toFixed(2)}</td></tr>`;
      }
    });
    oddsHtml += `</tbody></table></div>`;

    if (lo.live_goals_line && lo.live_goals_line.length > 0) {
      oddsHtml += `<p style="font-size:12.5px;color:var(--text-secondary);margin-top:6px;"><strong>Голлиния на живо:</strong> ${lo.live_goals_line.map((x) => `${escapeHtml(x.value)} ${escapeHtml(x.line)} @ <strong>${x.odd}</strong>`).join(" • ")}</p>`;
    }
    if (lo.live_asian_handicap && lo.live_asian_handicap.length > 0) {
      oddsHtml += `<p style="font-size:12.5px;color:var(--text-secondary);margin-top:4px;"><strong>Азиатски хендикап на живо:</strong> ${lo.live_asian_handicap.map((x) => `${escapeHtml(x.value)} (${escapeHtml(x.line)}) @ <strong>${x.odd}</strong>`).join(" • ")}</p>`;
    }

    // 3. Официални Стартови Състави с емблеми
    let lineupsHtml = "";
    if (d.lineups && d.lineups.length >= 2) {
      lineupsHtml =
        `<div class="quant-two-col" style="margin-top:14px;">` +
        d.lineups
          .map(
            (lu, idx) => `
          <div style="background:rgba(7,13,26,0.72);padding:14px 16px;border-radius:12px;border:1px solid var(--glass-border);">
            <div style="display:flex;align-items:center;gap:10px;margin-bottom:6px;">
              ${teamCrestHtml(lu.team_logo || (idx === 0 ? c.home_logo : c.away_logo), lu.team_bg, "crest-sm")}
              <div>
                <strong style="color:#6ee7b7;display:block;">${escapeHtml(lu.team_bg)} (${escapeHtml(lu.formation || "-")})</strong>
                <span style="font-size:12px;color:var(--text-secondary);">Треньор: ${escapeHtml(lu.coach || "-")}</span>
              </div>
            </div>
            <div style="font-size:12.8px;color:var(--text-body);line-height:1.58;">${lu.startXI.map(escapeHtml).join(" • ")}</div>
          </div>`
          )
          .join("") +
        `</div>`;
    } else {
      lineupsHtml = `<p class="loading-inline-text" style="margin-top:10px;">Официалните стартови състави все още не са публикувани.</p>`;
    }

    bodyEl.innerHTML = `
      ${scoreboardBanner}
      <div class="quant-two-col">
        <div>
          <h4 style="margin-bottom:10px;color:#7dd3fc;">Статистика в реално време</h4>
          ${statsHtml}
        </div>
        <div>
          <h4 style="margin-bottom:10px;color:#6ee7b7;">Коефициенти на Живо &amp; Остри Линии</h4>
          ${oddsHtml}
          <div style="margin-top:10px;font-size:12.5px;color:var(--text-secondary);">
            <strong>Главен съдия:</strong> ${escapeHtml(c.referee || "Не е обявен")} • <strong>Стадион:</strong> ${escapeHtml(c.venue_name || "-")} (${escapeHtml(c.city || "-")})
          </div>
        </div>
      </div>
      ${lineupsHtml}
    `;
  } catch (err) {
    bodyEl.innerHTML = `<p style="color:var(--accent-rose-bright);">Грешка: ${escapeHtml(err.message)}</p>`;
  }
}

async function loadUpcomingFixtures() {
  try {
    const resp = await fetch("/api/fixtures");
    const data = await resp.json();
    if (data.ok && Array.isArray(data.fixtures) && data.fixtures.length > 0) {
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
  } catch (_) {}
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
          <small style="color:var(--text-muted);font-family:var(--font-mono);">${escapeHtml(item.created_at)}</small>
        </div>
        <div class="history-teams-line">
          ${teamCrestHtml(item.home_logo || mm.home_logo, hName, "crest-sm")}
          <h4>${escapeHtml(item.match_title)}</h4>
          ${teamCrestHtml(item.away_logo || mm.away_logo, aName, "crest-sm")}
        </div>
        <div style="font-size:13px;color:var(--text-secondary);">
          Топ селекция: <strong>${escapeHtml(item.best_bet)}</strong>
          <span class="${item.best_ev >= 0 ? "ev-pos-pill" : "ev-neg-pill"}" style="margin-left:6px;">${evSign}${Number(item.best_ev).toFixed(2)}% EV</span>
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

function collectCustomOdds() {
  const g = (id) => {
    const v = parseFloat(document.getElementById(id).value);
    return Number.isFinite(v) && v > 1.01 ? v : null;
  };
  return {
    pinnacle_1: g("custPin1"),
    pinnacle_x: g("custPinX"),
    pinnacle_2: g("custPin2"),
    local_1: g("custLoc1"),
    local_x: g("custLocX"),
    local_2: g("custLoc2"),
    soft_1: g("custSoft1"),
    soft_x: g("custSoftX"),
    soft_2: g("custSoft2"),
  };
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
    <div style="text-align:center;color:var(--text-secondary);font-size:14px;">
      Зареждане на официални емблеми, стартови състави и пазарни линии за <strong>${escapeHtml(matchText)}</strong>...
    </div>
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
          renderQuantSections(ev.match_meta, ev.quant);
          updateChatContextBadge();
          loadHistoryList();
          appendWorkflowLog("Верификацията по Секция 4 на SKILL.MD премина успешно.");
        } else if (ev.type === "error") {
          reportStream.abort();
          appendWorkflowLog(`ГРЕШКА: ${ev.message}`);
          document.getElementById("workflowPhaseTitle").textContent = "Възникна грешка при анализа";
          document.getElementById("reportMarkdownBody").innerHTML = `<p style="color:var(--accent-rose-bright);">${escapeHtml(ev.message)}</p>`;
        }
      }
    );
  } catch (err) {
    reportStream.abort();
    appendWorkflowLog(`Грешка: ${err.message}`);
    document.getElementById("reportMarkdownBody").innerHTML = `<p style="color:var(--accent-rose-bright);">Грешка при свързване: ${escapeHtml(err.message)}</p>`;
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
        ${matchMeta.league_logo ? `<img src="${escapeHtml(buildCrestProxyUrl(matchMeta.league_logo, ""))}" width="16" height="16" alt="" style="border-radius:3px;background:#fff;padding:1px;" onerror="this.style.display='none'" />` : ""}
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
      <div class="kpi-value emerald">${topBet.ev_pct > 0 ? "+" : ""}${topBet.ev_pct.toFixed(2)}% EV</div>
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
      const alpha = Math.min(0.76, Math.max(0.06, (val / maxCell) * 0.72));
      const bg = i > j
        ? `rgba(16, 185, 129, ${alpha.toFixed(2)})`
        : i === j
        ? `rgba(56, 189, 248, ${alpha.toFixed(2)})`
        : `rgba(245, 158, 11, ${alpha.toFixed(2)})`;
      hmHtml += `<td style="background:${bg};color:#ffffff;font-weight:${val >= 7 ? "800" : "500"};">${val.toFixed(2)}%</td>`;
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
        <div class="check-icon">${c.passed ? "✓" : "!"}</div>
        <div>
          <strong style="display:block;font-size:13.8px;color:#ffffff;">${escapeHtml(c.dimension)}</strong>
          <span style="font-size:12.8px;color:var(--text-body);">${escapeHtml(c.detail)}</span>
        </div>
      </div>`
    )
    .join("");
}

/* Чат функционалност */
function appendChatMessage(containerEl, role, htmlContent, compact = false) {
  const bubble = document.createElement("div");
  bubble.className = `chat-bubble ${role}${compact ? " compact" : ""}`;
  const roleLabel = role === "user" ? "Вие" : "Квантов +EV Агент";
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

  const chatStream = createStreamRenderer([mainAssistantContent, drawerAssistantContent], () => {
    mainBox.scrollTop = mainBox.scrollHeight;
    drawerBox.scrollTop = drawerBox.scrollHeight;
  });
  try {
    await consumeSsePost(
      "/api/chat",
      {
        messages: state.chatHistory,
          active_analysis: state.activeAnalysis,
          language: window.I18n?.locale || "bg",
      },
      (ev) => {
        if (ev.type === "chat_chunk") {
          chatStream.push(ev.content);
        } else if (ev.type === "error") {
          chatStream.abort();
          mainAssistantContent.innerHTML = `<span style="color:var(--accent-rose-bright);">${escapeHtml(ev.message)}</span>`;
          drawerAssistantContent.innerHTML = `<span style="color:var(--accent-rose-bright);">${escapeHtml(ev.message)}</span>`;
        }
      }
    );

    const accum = chatStream.text;
    if (accum) chatStream.finish();
    state.chatHistory.push({ role: "assistant", content: accum });

    if (matchCandidate) {
      const btnWrap = document.createElement("div");
      btnWrap.style.marginTop = "10px";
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
      <div style="display:grid;gap:12px;">
        <div class="anomaly-card" style="border-color:rgba(52,211,153,0.4);">
          <h4 style="color:#6ee7b7;">Оценка на +EV и Дробен Четвърт-Кели (€)</h4>
          <p>Очаквана стойност: <span class="${evCls}">${evSign}${d.ev_kelly.ev_pct.toFixed(2)}% EV</span> • Справедлив коеф.: <strong>${d.ev_kelly.fair_odds.toFixed(2)}</strong></p>
          <p>Препоръчителен 1/4 Кели залог: <strong>${d.ev_kelly.quarter_kelly_pct.toFixed(2)}%</strong> (<strong>${d.ev_kelly.stake_currency.toFixed(2)} €</strong>)</p>
        </div>

        <div class="anomaly-card" style="border-color:rgba(56,189,248,0.4);">
          <h4 style="color:#7dd3fc;">Модел на Шин (Марж: ${sh.margin_pct.toFixed(2)}%, z = ${sh.shin_z.toFixed(4)})</h4>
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
    state.filterRaf = requestAnimationFrame(renderLiveMatchesGrid);
  });

  document.getElementById("closeInspectorBtn").addEventListener("click", () => {
    hideEl(document.getElementById("liveMatchInspector"));
  });

  document.getElementById("inspectorRunSkillBtn").addEventListener("click", () => {
    if (state.inspectedFixture) {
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
        <div class="bubble-role">Квантов +EV Агент</div>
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
