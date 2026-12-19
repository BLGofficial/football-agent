/* Bulgarian-first locale layer for D3VIG Football Analyzer. */
(() => {
  const english = {
    "SKILL.MD • API-Football • €": "SKILL.MD • API-Football • €",
    "Основно меню": "Main menu",
    "ОСНОВЕН РАБОТЕН ПРОЦЕС": "CORE WORKFLOW",
    "Табло за Анализ": "Analysis Dashboard",
    "Табло": "Dashboard",
    "На Живо": "Live",
    "Архив": "Archive",
    "Настройки": "Settings",
    "Skill файл": "Skill file",
    "Над пре-мач линията на Pinnacle": "Above Pinnacle's pre-match line",
    "Под пре-мач линията на Pinnacle": "Below Pinnacle's pre-match line",
    "Мачове на Живо": "Live Matches",
    "НА ЖИВО": "LIVE",
    "Агентен Чат Бокс": "Agent Chat Box",
    "Groq ИИ": "Groq AI",
    "КВАНТОВИ ИНСТРУМЕНТИ": "QUANT TOOLS",
    "Квантов Калкулатор": "Quant Calculator",
    "Вграден Skill Файл": "Embedded Skill File",
    "Архив на Анализите": "Analysis Archive",
    "Настройки & Ключове": "Settings & Keys",
    "Запази на Начален Екран": "Save to Home Screen",
    "Groq API: Активен": "Groq API: Active",
    "API-Football: Активен": "API-Football: Active",
    "Groq API: Проверка…": "Groq API: Checking…",
    "API-Football: Проверка…": "API-Football: Checking…",
    "Groq API: Не е конфигуриран": "Groq API: Not configured",
    "API-Football: Не е конфигуриран": "API-Football: Not configured",
    "API-Football ключът не е конфигуриран.": "API-Football key is not configured.",
    "API-Football е временно недостъпен.": "API-Football is temporarily unavailable.",
    "Мачовете на живо са недостъпни в момента.": "Live matches are unavailable right now.",
    "Groq ключът не е конфигуриран. Добавете GROQ_API_KEY или въведете ключ по-долу.": "Groq key is not configured. Set GROQ_API_KEY or enter a key below.",
    "API-Football ключът не е конфигуриран. Добавете APIFOOTBALL_KEY или въведете ключ по-долу.": "API-Football key is not configured. Set APIFOOTBALL_KEY or enter a key below.",
    "Groq ключът не е конфигуриран. Добавете GROQ_API_KEY на сървъра.": "Groq key is not configured. Set GROQ_API_KEY on the server.",
    "API-Football ключът не е конфигуриран. Добавете APIFOOTBALL_KEY на сървъра.": "API-Football key is not configured. Set APIFOOTBALL_KEY on the server.",
    // Tab titles (mirrors seo.py VIEW_SEO so the English UI gets English titles).
    "D3VIG Football Analyzer — количествен анализ на футболни пазари": "D3VIG Football Analyzer — quantitative football market analysis",
    "Мачове на живо — резултати, състави и In-Play +EV анализ • D3VIG": "Live matches — scores, lineups and in-play +EV analysis • D3VIG",
    "Квантов калкулатор — +EV, модел на Шин, Диксън–Коулс и Кели • D3VIG": "Quant calculator — +EV, Shin model, Dixon–Coles and Kelly • D3VIG",
    "Методология SKILL.MD — количествен анализ на футболни пазари • D3VIG": "SKILL.MD methodology — quantitative football market analysis • D3VIG",
    "Агентен чат — ИИ консултант за футболни пазари • D3VIG": "Agent chat — AI advisor for football markets • D3VIG",
    "Архив на анализите — запазени +EV доклади • D3VIG": "Analysis archive — saved +EV reports • D3VIG",
    "Настройки и API ключове • D3VIG": "Settings and API keys • D3VIG",
    "Мачове на живо • v3 API": "Live matches • v3 API",
    "Отвори меню": "Open menu",
    "Затвори менюто": "Close menu",
    "Табло за Количествен Анализ на Футболни Пазари (+EV)": "Football Market Quantitative Analysis Dashboard (+EV)",
    "Работен процес SKILL.MD • Данни и емблеми в реално време от API-Football • Валута: Евро (€)": "SKILL.MD workflow • Real-time data and crests from API-Football • Currency: Euro (€)",
    "Банка": "Bankroll",
    "Банка в Евро": "Bankroll in Euro",
    "Запази като уеб приложение на Начален екран": "Save as a web app on the Home Screen",
    "Чат ИИ": "AI Chat",
    "ИНТЕГРИРАН ПРОЦЕС • SKILL.MD + API-FOOTBALL НА ЖИВО": "INTEGRATED WORKFLOW • SKILL.MD + LIVE API-FOOTBALL",
    "Изследване на футболен мач и откриване на +EV пазарни неефективности": "Research a football match and discover +EV market inefficiencies",
    "+ Собствени коефициенти": "+ Custom odds",
    "Въведете мач (напр. Германия – Нидерландия, Арсенал – Дортмунд, Левски – ЦСКА)...": "Enter a match (e.g. Germany – Netherlands, Arsenal – Dortmund, Levski – CSKA)...",
    "Стартирай +EV Анализ": "Start +EV Analysis",
    "НА ЖИВО В МОМЕНТА:": "LIVE NOW:",
    "Всички на живо →": "All live →",
    "Мачове на живо и предстоящи": "Live and upcoming matches",
    "Покажи мачове": "Show matches",
    "На живо": "Live",
    "Предстоящи": "Upcoming",
    "Всички": "All",
    "Мачове": "Matches",
    "Предишен мач": "Previous match",
    "Следващ мач": "Next match",
    "Автоматично превъртане": "Auto-advance",
    "Няма предстоящи мачове в момента.": "No upcoming matches right now.",
    "Няма мачове в момента.": "No matches right now.",
    "мач на живо": "live match",
    "мача на живо": "live matches",
    "Отвори центъра на живо →": "Open the live centre →",
    "Начален час": "Kick-off",
    "Стадион:": "Stadium:",
    "Статистиката, съставите и коефициентите на живо се появяват след началния сигнал. Дотогава можете да пуснете +EV анализ по пре-мач пазара.":
      "Live stats, line-ups and odds appear after kick-off. Until then you can run a +EV analysis on the pre-match market.",
    "Зареждане на мачовете на живо с емблеми...": "Loading live matches with crests...",
    "Предстоящи дербита:": "Upcoming fixtures:",
    "Изпълнение на работния процес от SKILL.MD...": "Running the SKILL.MD workflow...",
    "API-Football & Данни": "API-Football & Data",
    "Състави, съдия, време, коеф.": "Lineups, referee, weather, odds",
    "Квантов Модел": "Quant Model",
    "Шин, Дъчинг, Диксън–Коулс": "Shin, dutching, Dixon–Coles",
    "Пазарен Одит": "Market Audit",
    "Свръхкомпресия и голлинии": "Compression and goal lines",
    "Български Доклад": "Bulgarian Report",
    "English Report": "English Report",
    "Шаблон Секция 3 & 1/4 Кели (€)": "Section 3 template & 1/4 Kelly (€)",
    "Официални Емблеми, Състави & In-Play": "Official crests, lineups & In-Play",
    "Премахване на Маржа & Голова Матрица": "Margin Removal & Goal Matrix",
    "Одит на Пазарни Неефективности": "Market Inefficiency Audit",
    "Български Доклад + 1/4 Кели в Евро (€)": "Bulgarian Report + 1/4 Kelly in Euro (€)",
    "Български Доклад (SKILL.MD)": "Bulgarian Report (SKILL.MD)",
    "Квантови Матрици (Шин & xG)": "Quant Matrices (Shin & xG)",
    "Пазарни Грешки & Чеклист": "Market Errors & Checklist",
    "Копирай": "Copy",
    "Изтегли (.md)": "Download (.md)",
    "Дискутирай в Чата": "Discuss in Chat",
    "Матрица на точните резултати (Диксън–Коулс, ρ = -0.09)": "Exact Score Matrix (Dixon–Coles, ρ = -0.09)",
    "Синтетични коефициенти и Дъчинг одит": "Synthetic Odds & Dutching Audit",
    "Детайлна таблица по модела на Шин (Премахване на маржа и z-параметър)": "Detailed Shin Model Table (Margin Removal and z-Parameter)",
    "Контролен списък за качество на верификацията (Секция 4 от SKILL.MD)": "Verification Quality Checklist (Section 4 of SKILL.MD)",
    "Център за Мачове на Живо (API-Football.com)": "Live Match Center (API-Football.com)",
    "Емблеми, резултати, статистика, официални стартови състави и In-Play коефициенти": "Crests, scores, statistics, official lineups and In-Play odds",
    "Търси отбор или турнир...": "Search team or competition...",
    "Филтрирай мачове на живо": "Filter live matches",
    "API квота: Активна": "API quota: Active",
    "API квота: Проверка…": "API quota: Checking…",
    "API квота: Няма ключ": "API quota: No key",
    "↻ Обнови на живо": "↻ Refresh live",
    "Детайли за мача на живо": "Live match details",
    "+EV Доклад (SKILL.MD)": "+EV Report (SKILL.MD)",
    "Затвори ✕": "Close ✕",
    "Интерактивен Чат с D3VIG (Groq ИИ)": "Interactive Chat with D3VIG (Groq AI)",
    "Пълен Доклад за Мач": "Full Match Report",
    "Изчисти": "Clear",
    "Изпрати": "Send",
    "Най-добър +EV и 1/4 Кели (€)": "Best +EV & 1/4 Kelly (€)",
    "Синтетичен дъчинг 1X / X2": "Synthetic dutching 1X / X2",
    "Време и съдия": "Weather & referee",
    "Анализ: Арсенал – Борусия Дортмунд": "Analyze: Arsenal – Borussia Dortmund",
    "Входни пазарни и моделни параметри": "Market and model inputs",
    "Резултати от квантовата оценка": "Quant assessment results",
    "Изчисли квантови показатели (€)": "Calculate quant metrics (€)",
    "Спецификация на Агентния Скил (football-betting-market-analysis)": "Agent Skill Specification (football-betting-market-analysis)",
    "Запазени проучвания и +EV доклади": "Saved research and +EV reports",
    "Конфигурация на интегрираните API ключове (Groq & API-Football)": "Integrated API Keys (Groq & API-Football)",
    "Запази настройките": "Save settings",
    "Тествай Groq API": "Test Groq API",
    "Администраторски токен (ADMIN_TOKEN)": "Admin token (ADMIN_TOKEN)",
    "Нужен за запазване и тест на ключовете": "Required to save and test keys",
    "Провери API-Football квота": "Check API-Football quota",
    "Настройките са само за четене": "Settings are read-only",
    "На сървъра няма ADMIN_TOKEN, затова ключовете могат да се сменят само чрез променливите на средата GROQ_API_KEY и APIFOOTBALL_KEY (във Vercel: Settings → Environment Variables, след това Redeploy). За да запазвате настройки оттук, добавете и ADMIN_TOKEN.":
      "The server has no ADMIN_TOKEN, so keys can only be changed through the GROQ_API_KEY and APIFOOTBALL_KEY environment variables (in Vercel: Settings → Environment Variables, then Redeploy). To save settings from here, add ADMIN_TOKEN as well.",
    "PWA Приложение & Архитектура в Реално Време": "PWA App & Real-time Architecture",
    "Бърз Чат с D3VIG": "Quick Chat with D3VIG",
    "Затвори панела": "Close panel",
    "Въпрос или мач на български...": "Question or match in Bulgarian...",
    "Калкулатор": "Calculator",
    "Меню": "Menu",
    "Запази като Приложение (PWA)": "Save as App (PWA)",
    "Разбрах": "Got it",
    "Инсталирай сега с 1 клик": "Install now with 1 click",
    "Затвори": "Close",
    "English": "English",
    "Български": "Bulgarian",
    "Език": "Language",
  };

  const replacements = [
    ["НА ЖИВО", "LIVE"],
    ["Модел:", "Model:"],
    ["заявки", "requests"],
    ["01 • API-FOOTBALL НА ЖИВО", "01 • LIVE API-FOOTBALL"],
    ["02 • ШИН & ДИКСЪН–КОУЛС", "02 • SHIN & DIXON–COLES"],
    ["03 • СИНТЕТИЧЕН ДЪЧИНГ", "03 • SYNTHETIC DUTCHING"],
    ["04 • GROQ 120B & ЕВРО (€)", "04 • GROQ 120B & EURO (€)"],
    ["Директна връзка с", "Direct connection to"],
    ["за клубни и национални емблеми, текущ резултат, стартови 11, съдия и реални линии от", "for club and national crests, current score, starting XI, referee and real lines from"],
    ["Числен солвър по модела на Шин", "Numerical solver based on the Shin model"],
    ["Откриване на ценови разлики между готови производни пазари", "Finding price differences between ready-made derivative markets"],
    ["Пълен доклад по задължителния български шаблон", "Full report using the mandatory Bulgarian template"],
    ["Зареждане на мачовете на живо от API-Football...", "Loading live matches from API-Football..."],
    ["В момента няма активни срещи на живо.", "There are no active live matches right now."],
    ["Няма намерени мачове на живо по зададения филтър.", "No live matches found for this filter."],
    ["Статистика & Състави", "Statistics & Lineups"],
    ["Грешка при зареждане на мачовете на живо", "Error loading live matches"],
    ["Извличане на емблеми, статистика, официални стартови състави и коефициенти...", "Loading crests, statistics, official lineups and odds..."],
    ["Няма детайлни данни за този мач.", "No detailed data is available for this match."],
    ["Официалните стартови състави все още не са публикувани.", "Official starting lineups have not been published yet."],
    ["Топ +EV Препоръка", "Top +EV Recommendation"],
    ["Препоръчителен 1/4 Кели Залог (€)", "Recommended 1/4 Kelly Stake (€)"],
    ["Вероятности по Блендиран Модел", "Blended Model Probabilities"],
    ["Пазарни Грешки", "Market Errors"],
    ["Открийте първата +EV възможност", "Discover the first +EV opportunity"],
    ["Все още няма запазени анализи.", "No saved analyses yet."],
    ["Отвори доклада", "Open report"],
    ["Изтрий", "Delete"],
    ["Проверка на конкретен залог", "Check a specific bet"],
    ["Грешка при свързване", "Connection error"],
    ["Грешка при анализа", "Analysis error"],
    ["Активен контекст:", "Active context:"],
    ["Квота днес:", "Today's quota:"],
    ["Оставащи заявки днес:", "Requests remaining today:"],
    ["Стартиране на работен процес", "Starting workflow"],
    ["е изчислен.", "has been calculated."],
    ["завърши успешно!", "completed successfully!"],
    ["Верификацията по Секция 4 на SKILL.MD премина успешно.", "Section 4 verification passed successfully."],
    ["План:", "Plan:"],
    ["Активен модел:", "Active model:"],
    ["Настройките са запазени успешно!", "Settings saved successfully!"],
    ["Тестване на връзката с Groq API...", "Testing Groq API connection..."],
    // Server errors arrive inside composed messages ("Грешка: …"), so they need substring matching.
    ["Промяната на настройките е изключена. Задайте ADMIN_TOKEN на сървъра.", "Settings changes are disabled. Set ADMIN_TOKEN on the server."],
    ["Невалиден администраторски токен.", "Invalid admin token."],
    ["Groq ключът не е конфигуриран.", "Groq key is not configured."],
    ["Задайте GROQ_API_KEY или ключ в Настройки.", "Set GROQ_API_KEY or a key in Settings."],
    ["Настройките са запазени. Groq:", "Settings saved. Groq:"],
    ["Проверка на статуса и дневната квота в API-Football.com...", "Checking API-Football.com status and daily quota..."],
    ["Предстоящ мач:", "Upcoming match:"],
  ];

  const attributes = ["placeholder", "aria-label", "title"];
  const original = new WeakMap();
  let locale = localStorage.getItem("football-agent-locale") || "bg";

  function mapText(value) {
    const trimmed = String(value || "").trim();
    if (!trimmed) return value;
    if (locale === "bg") return value;
    if (english[trimmed]) return value.replace(trimmed, english[trimmed]);
    let next = value;
    replacements.forEach(([bg, en]) => { next = next.split(bg).join(en); });
    return next;
  }

  function translate(root = document) {
    if (!root) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach((node) => {
      if (!original.has(node)) original.set(node, node.nodeValue);
      const source = original.get(node);
      const next = locale === "bg" ? source : mapText(source);
      // Writing an unchanged value still dirties layout; skip it.
      if (node.nodeValue !== next) node.nodeValue = next;
    });
    root.querySelectorAll?.(attributes.map((a) => `[${a}]`).join(",")).forEach((el) => {
      attributes.forEach((attr) => {
        if (!el.hasAttribute(attr)) return;
        const key = `${attr}:${el.getAttribute(attr)}`;
        if (!el.dataset.bgI18n) el.dataset.bgI18n = el.getAttribute(attr);
        const source = el.dataset.bgI18n;
        const next = locale === "bg" ? source : mapText(source);
        if (el.getAttribute(attr) !== next) el.setAttribute(attr, next);
      });
    });
  }

  function injectControl() {
    const target = document.querySelector(".topbar-right");
    if (!target || document.getElementById("languageSwitcher")) return;
    const wrap = document.createElement("div");
    wrap.className = "language-switcher";
    wrap.id = "languageSwitcher";
    wrap.setAttribute("aria-label", "Език / Language");
    wrap.innerHTML = `<span class="language-label">Език</span><button type="button" data-locale="bg">БГ</button><button type="button" data-locale="en">EN</button>`;
    target.insertBefore(wrap, target.firstChild);
    wrap.querySelectorAll("button").forEach((btn) => btn.addEventListener("click", () => setLanguage(btn.dataset.locale)));
  }

  function updateControl() {
    document.querySelectorAll("#languageSwitcher button").forEach((btn) => btn.classList.toggle("active", btn.dataset.locale === locale));
    document.documentElement.lang = locale === "bg" ? "bg" : "en";
    // document.title is per-view now; app.js sets it on navigation and on "localechange".
  }

  function setLanguage(next) {
    locale = next === "en" ? "en" : "bg";
    localStorage.setItem("football-agent-locale", locale);
    translate(document.body);
    updateControl();
    window.dispatchEvent(new CustomEvent("localechange", { detail: { locale } }));
  }

  function init() {
    injectControl();
    translate(document.body);
    updateControl();
    // Bulgarian is the source language, so new nodes need no work. In English, translate each
    // batch once in a microtask (still before paint, so no Bulgarian flash) and skip detached nodes.
    const pending = new Set();
    let queued = false;
    const flush = () => {
      queued = false;
      pending.forEach((node) => { if (node.isConnected) translate(node); });
      pending.clear();
    };
    const observer = new MutationObserver((records) => {
      if (locale === "bg") return;
      records.forEach((record) => record.addedNodes.forEach((node) => {
        // textContent writes (e.g. the top-bar title on view switch) add bare text nodes.
        if (node.nodeType === Node.ELEMENT_NODE) pending.add(node);
        else if (node.nodeType === Node.TEXT_NODE && node.parentElement) pending.add(node.parentElement);
      }));
      if (pending.size && !queued) {
        queued = true;
        queueMicrotask(flush);
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });
  }

  window.I18n = { get locale() { return locale; }, t: mapText, setLanguage, init, translate };
  document.addEventListener("DOMContentLoaded", init, { once: true });
})();
