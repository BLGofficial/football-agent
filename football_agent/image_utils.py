"""Crest image shrinking for the logo proxy.

Upstream crests are 500 px PNGs (90-190 KB) rendered at 22-64 CSS px, so the proxy
re-encodes them once to a small WebP and caches the result.
"""

import io

from PIL import Image, UnidentifiedImageError

# 2x the largest on-screen crest (64 px) keeps medallions sharp on high-DPI screens.
CREST_MAX_PX = 128
WEBP_QUALITY = 82
RASTER_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif"}


def shrink_crest(
    data: bytes, content_type: str, max_px: int = CREST_MAX_PX
) -> tuple[bytes, str]:
    """Downscale a raster crest to at most ``max_px`` and re-encode it as WebP.

    Vector, unknown or undecodable payloads are returned unchanged, so a failed
    conversion can never turn a working crest into a broken one.

    Args:
        data: Raw image bytes from the upstream crest host.
        content_type: Upstream Content-Type without parameters.
        max_px: Longest edge of the output; smaller images are never upscaled.

    Returns:
        ``(bytes, content_type)`` of the image to serve.
    """
    if content_type not in RASTER_TYPES:
        return data, content_type
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            # Preserve transparency: crests sit on a glass medallion.
            frame = img.convert("RGBA")
            source_size = img.size
    except (UnidentifiedImageError, OSError, ValueError):
        return data, content_type

    frame.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    frame.save(out, "WEBP", quality=WEBP_QUALITY, method=6)
    encoded = out.getvalue()
    # A tiny source can already beat WebP; keep whichever is smaller.
    if len(encoded) >= len(data) and frame.size == source_size:
        return data, content_type
    return encoded, "image/webp"
