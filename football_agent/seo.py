"""Server-rendered SEO surfaces: per-view head metadata, robots.txt and sitemap.xml.

The app is a single document whose views are client-side panels. Each view now
has its own ``/?view=<name>`` URL, so the server fills title, description,
canonical, Open Graph and JSON-LD for the requested view before the JS runs.
"""

import html
import json
import os
import re
from datetime import datetime, timezone

from aiohttp import web

SITE_NAME = "D3VIG Football Analyzer"
# Home-screen label, iOS app title and the ending of every non-dashboard tab title.
SHORT_NAME = "D3VIG"
OG_IMAGE_PATH = "/static/og-image.png"

# (title, description) per view. Bulgarian is the canonical product language.
VIEW_SEO: dict[str, tuple[str, str]] = {
    "dashboard": (
        f"{SITE_NAME} — количествен анализ на футболни пазари",
        (
            "Намерете +EV залози с модел на Шин, Диксън–Коулс, синтетичен дъчинг и 1/4 Кели в евро. "
            "Мачове на живо, състави и коефициенти от API-Football и доклади на български от Groq ИИ."
        ),
    ),
    "live": (
        "Мачове на живо — резултати, състави и In-Play +EV анализ",
        (
            "Футболни мачове на живо с официални емблеми, текущ резултат, статистика, стартови състави "
            "и In-Play коефициенти от API-Football, готови за количествен +EV анализ."
        ),
    ),
    "calculator": (
        "Квантов калкулатор — +EV, модел на Шин, Диксън–Коулс и Кели",
        (
            "Калкулатор за очаквана стойност, премахване на маржа по модела на Шин, "
            "матрица на точните резултати по Диксън–Коулс, синтетичен дъчинг и залог по 1/4 Кели в евро."
        ),
    ),
    "skill": (
        "Методология SKILL.MD — количествен анализ на футболни пазари",
        (
            "Пълната методология на агента: събиране на данни, модел на Шин, Диксън–Коулс, одит на пазарни "
            "неефективности, задължителен български шаблон за доклад и 4-точкова верификация."
        ),
    ),
    "chat": (
        "Агентен чат — ИИ консултант за футболни пазари",
        "Разговаряйте с количествения +EV агент на Groq ИИ за конкретен мач, коефициент или пазар.",
    ),
    "history": (
        "Архив на анализите — запазени +EV доклади",
        "Запазени количествени анализи на футболни мачове с емблеми и разчети в евро.",
    ),
    "settings": (
        "Настройки и API ключове",
        "Статус на Groq и API-Football ключовете и банка по подразбиране в евро.",
    ),
}
# User-state views canonicalise to the dashboard instead of being indexed alone.
INDEXABLE_VIEWS = ("dashboard", "live", "calculator", "skill")

_HOST_RE = re.compile(r"^[A-Za-z0-9.-]+(?::\d{1,5})?$")


def normalize_view(raw: str) -> str:
    """Return a known view name, defaulting to the dashboard."""
    return raw if raw in VIEW_SEO else "dashboard"


def view_path(view: str) -> str:
    """Root-relative URL of a view (the dashboard owns ``/``)."""
    return "/" if view == "dashboard" else f"/?view={view}"


def document_title(view: str) -> str:
    """Tab title for a view: the dashboard carries the full product name."""
    title = VIEW_SEO[view][0]
    return title if view == "dashboard" else f"{title} • {SHORT_NAME}"


def public_origin(request: web.Request) -> str:
    """Absolute origin for canonical and social URLs.

    ``PUBLIC_URL`` wins so production never depends on proxy headers. The
    fallback reads forwarded headers but validates the host, so an arbitrary
    ``Host`` cannot inject markup into the rendered document.

    Args:
        request: The incoming request.
    """
    configured = (os.environ.get("PUBLIC_URL") or "").strip().rstrip("/")
    if configured:
        return configured
    proto = (
        request.headers.get("X-Forwarded-Proto", request.scheme).split(",")[0].strip()
    )
    if proto not in ("http", "https"):
        proto = request.scheme
    host = request.headers.get("X-Forwarded-Host", request.host).split(",")[0].strip()
    if not _HOST_RE.match(host):
        host = "localhost"
    return f"{proto}://{host}"


def render_head_tokens(template: str, origin: str, view: str, og_image_path: str = OG_IMAGE_PATH) -> str:
    """Fill the ``__SEO_*__`` placeholders of index.html for one view.

    Args:
        template: index.html source.
        origin: Absolute origin without a trailing slash.
        view: A key of :data:`VIEW_SEO`.
        og_image_path: Root-relative URL of the share image. Link previews cache images
            by URL, so callers pass a content-versioned one to get a changed image refetched.
    """
    description = VIEW_SEO[view][1]
    page_title = document_title(view)
    canonical_view = view if view in INDEXABLE_VIEWS else "dashboard"
    canonical = f"{origin}{view_path(canonical_view)}"
    og_image = f"{origin}{og_image_path}"
    ld = {
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": SITE_NAME,
        "alternateName": SHORT_NAME,
        "url": f"{origin}/",
        "description": VIEW_SEO["dashboard"][1],
        "applicationCategory": "SportsApplication",
        "operatingSystem": "Any",
        "browserRequirements": "Requires JavaScript",
        "inLanguage": ["bg", "en"],
        "image": og_image,
    }
    # "</" would close the script element early; JSON allows the escaped form.
    ld_json = json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")
    # The client reuses these on view switches so tab titles match the server's.
    titles_json = json.dumps({v: document_title(v) for v in VIEW_SEO}, ensure_ascii=False).replace("</", "<\\/")
    replacements = {
        "__SEO_TITLE__": html.escape(page_title),
        "__SEO_DESCRIPTION__": html.escape(description),
        "__SEO_CANONICAL__": html.escape(canonical),
        "__SEO_OG_IMAGE__": html.escape(og_image),
        "__SEO_JSONLD__": ld_json,
        "__SEO_VIEW_TITLES__": titles_json,
    }
    for token, value in replacements.items():
        template = template.replace(token, value)
    return template


def robots_txt(origin: str) -> str:
    """robots.txt that keeps crawlers off the metered provider-backed API."""
    return (
        f"User-agent: *\nAllow: /\nDisallow: /api/\n\nSitemap: {origin}/sitemap.xml\n"
    )


def sitemap_xml(origin: str, last_modified: float) -> str:
    """sitemap.xml listing the indexable views.

    Args:
        origin: Absolute origin without a trailing slash.
        last_modified: POSIX mtime of the shell document.
    """
    lastmod = datetime.fromtimestamp(last_modified, tz=timezone.utc).date().isoformat()
    entries = "".join(
        f"  <url><loc>{html.escape(origin + view_path(v))}</loc><lastmod>{lastmod}</lastmod>"
        f"<priority>{'1.0' if v == 'dashboard' else '0.7'}</priority></url>\n"
        for v in INDEXABLE_VIEWS
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{entries}</urlset>\n"
    )
