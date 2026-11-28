"""The specimen images the Templates gallery shows, and their allowlist.

The gallery shows finished output from the skill's curated specimen library
(``skills/studio/assets/style-specimens/``), not a second theme catalog. Each
card pins one representative English edition of a sheet; the translations and
their 1200x750 renders live in ``en/``, and the original Chinese sheets are kept
untouched beside them.

This list is the allowlist: the route refuses a name that is not pinned even when
the file exists, so a draft, a note or an unrelated image left in the skill tree
cannot become public through the page. Every segment is a bare file name — no
``.``, no ``..``, no separator inside a segment — and the resolved path must stay
inside the specimen directory.

The page cannot import this module, so ``desktop/plugin.js`` carries its own copy
of the pins. Keep the two in step; the studio's specimen route is what catches a
drift (a name the page asks for that this list refuses answers 404).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

SPECIMEN_FILES = (
    "en/09-tanaka-geometric-poster.jpg",
    "en/06-trading-cards.jpg",
    "en/12-warm-editorial.jpg",
    "en/01-neo-swiss-billboard.jpg",
    "en/09-pixel-side-scroller.jpg",
    "en/02-explanation-graphics.jpg",
    "en/07-feed-waterfall.jpg",
    "en/18-humanist-rounded-cards.jpg",
    "en/17-editorial-longform.jpg",
)

SPECIMEN_DIR = Path(__file__).resolve().parent / "skills" / "studio" / "assets" / "style-specimens"

MAX_SPECIMEN_BYTES = 4 * 1024 * 1024

_PINNED = set(SPECIMEN_FILES)

RASTER_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

_NAME_SEGMENT = __import__("re").compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _pinned_segments(name: object) -> Optional[list[str]]:
    if not isinstance(name, str) or not name or len(name) > 200:
        return None
    if name not in _PINNED:
        return None
    if "\\" in name or name.startswith("/") or "\0" in name:
        return None
    parts = name.split("/")
    if len(parts) > 2:
        return None
    for part in parts:
        if part in (".", "..") or not _NAME_SEGMENT.match(part):
            return None
    return parts


def read_specimen(name: object, directory: Optional[Path] = None) -> Optional[tuple[bytes, str]]:
    """One pinned sheet: its bytes and mime type, or None for a quiet miss."""
    segments = _pinned_segments(name)
    if not segments:
        return None
    root = Path(directory or SPECIMEN_DIR).resolve()
    file = root.joinpath(*segments)
    try:
        file.relative_to(root)
    except ValueError:
        return None
    try:
        info = file.lstat()
    except OSError:
        return None
    if file.is_symlink() or not file.is_file():
        return None
    mime = RASTER_TYPES.get(file.suffix.lower())
    if not mime or info.st_size > MAX_SPECIMEN_BYTES:
        return None
    try:
        data = file.read_bytes()
    except OSError:
        return None
    if len(data) > MAX_SPECIMEN_BYTES:
        return None
    return data, mime
