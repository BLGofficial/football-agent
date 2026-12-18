"""In-memory static delivery: content-hash versions, gzip, ETags and cache policy.

aiohttp's FileResponse bypasses the response-compression middleware and sends no
Cache-Control, so every visit re-downloaded ~160 KB of uncompressed HTML/CSS/JS.
Assets are small, so each file is read, hashed and gzipped once per mtime.
"""

import gzip
import hashlib
import mimetypes
from dataclasses import dataclass
from pathlib import Path

from aiohttp import web

IMMUTABLE = "public, max-age=31536000, immutable"
REVALIDATE = "no-cache"
ONE_WEEK = "public, max-age=604800"

CONTENT_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
}
COMPRESSIBLE = {".css", ".js", ".html", ".json", ".webmanifest", ".txt", ".svg"}
# Below this size the gzip header costs more than it saves.
MIN_GZIP_BYTES = 512


@dataclass(frozen=True)
class Asset:
    """A static file held in memory with its precomputed gzip variant."""

    body: bytes
    gzipped: bytes | None
    content_type: str
    version: str

    @property
    def etag(self) -> str:
        # Weak: the identity and gzip representations share one validator.
        return f'W/"{self.version}"'


_cache: dict[Path, tuple[int, Asset]] = {}


def build_asset(body: bytes, suffix: str) -> Asset:
    """Hash and (when worthwhile) gzip a payload.

    Args:
        body: Raw bytes to serve.
        suffix: Lower-case file extension that selects the content type.

    Returns:
        The immutable :class:`Asset`.
    """
    version = hashlib.sha256(body).hexdigest()[:10]
    gz = None
    if suffix in COMPRESSIBLE and len(body) >= MIN_GZIP_BYTES:
        gz = gzip.compress(body, compresslevel=9, mtime=0)
        if len(gz) >= len(body):
            gz = None
    ctype = (
        CONTENT_TYPES.get(suffix)
        or mimetypes.guess_type(f"x{suffix}")[0]
        or "application/octet-stream"
    )
    return Asset(body=body, gzipped=gz, content_type=ctype, version=version)


def load_asset(path: Path) -> Asset:
    """Return the cached asset for ``path``, rebuilding it when the file changes.

    Args:
        path: Absolute path to an existing file.
    """
    mtime = path.stat().st_mtime_ns
    hit = _cache.get(path)
    if hit and hit[0] == mtime:
        return hit[1]
    asset = build_asset(path.read_bytes(), path.suffix.lower())
    _cache[path] = (mtime, asset)
    return asset


def resolve_static(root: Path, rel: str) -> Path | None:
    """Map a URL tail to a file strictly inside ``root`` (no traversal, no dirs).

    Args:
        root: Static root directory.
        rel: Path below ``/static/`` as received in the URL.
    """
    try:
        base = root.resolve()
        candidate = (base / rel).resolve()
    except (OSError, ValueError):
        return None
    if base not in candidate.parents or not candidate.is_file():
        return None
    return candidate


def cache_policy(rel: str, requested_version: str | None, asset: Asset) -> str:
    """Pick Cache-Control for a static path.

    Only a URL carrying the current content hash may be cached forever; a stale
    ``?v=`` must revalidate so a deploy is never masked by an old immutable copy.
    Fonts are versioned by file name (``sofia-sans-*.<sha256[:8]>.woff2``), icons rarely change.
    """
    if requested_version and requested_version == asset.version:
        return IMMUTABLE
    if rel.startswith("fonts/"):
        return IMMUTABLE
    if rel.startswith("icons/") or rel.endswith((".png", ".webp")):
        return ONE_WEEK
    return REVALIDATE


def asset_response(
    request: web.Request, asset: Asset, cache_control: str
) -> web.Response:
    """Serve an asset with conditional-GET and gzip negotiation.

    Args:
        request: Incoming request (reads If-None-Match and Accept-Encoding).
        asset: The asset to send.
        cache_control: Cache-Control header value.
    """
    headers = {
        "Cache-Control": cache_control,
        "ETag": asset.etag,
        "Vary": "Accept-Encoding",
    }
    if asset.etag in request.headers.get("If-None-Match", ""):
        return web.Response(status=304, headers=headers)
    use_gzip = (
        asset.gzipped is not None
        and "gzip" in request.headers.get("Accept-Encoding", "").lower()
    )
    if use_gzip:
        headers["Content-Encoding"] = "gzip"
    headers["Content-Type"] = asset.content_type
    return web.Response(body=asset.gzipped if use_gzip else asset.body, headers=headers)


def versioned_url(root: Path, rel: str) -> str:
    """``/static/<rel>?v=<hash>`` for a file below ``root``."""
    return f"/static/{rel}?v={load_asset(root / rel).version}"
