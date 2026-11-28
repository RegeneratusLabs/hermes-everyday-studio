"""The studio's saved state: the works library and the brand kit.

A work is a delivered design as the Studio page lists it — a title, the
artifact's path, the module it belongs to, an optional theme, and an optional
thumbnail filename. The file is the only copy of that list: the page and the
``studio_library`` tool read the same rows, so a work registered in chat appears
on the page without a restart and the two surfaces cannot disagree.

A brand kit is one saved palette, type pairing and tone that every later draft
can follow. It is saved only when its text/ground pairs pass WCAG AA — a kit
that cannot be read is worse than no kit, because the model would apply it to
every delivery. The gate refuses the save; the page shows the same maths live so
the person fixing the pair sees it before saving.

Three rules keep the files trustworthy:

 - **A row is validated.** An unknown field is an error, never something to
   drop: quietly discarding a caller's field hides the mistake until the data is
   gone. A malformed row is reported by position, so the file can be fixed by
   hand.
 - **Nothing outside the studio directory is touched.** The artifact path is
   recorded as text and never opened; the store reads and writes only
   ``library.json``, ``brand.json`` and ``thumbs/``. The model cannot use this
   tool to probe the filesystem. The one exception is a brand logo, which is
   checked once at save for being a regular file and then stored as text.
 - **Writes are atomic and private.** 0700 for the directory and 0600 for the
   file, and a temp-then-rename write so a crash cannot truncate the list.

The library is re-read on every operation instead of cached: the file is small,
and an edit made by hand (or by a future importer) must not be hidden behind a
stale in-memory copy.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from studio_color import AA_NORMAL, contrast_ratio

LIBRARY_FILE = "library.json"
BRAND_FILE = "brand.json"
THUMBS_DIR = "thumbs"

WORK_FIELDS = ["id", "title", "path", "module", "theme", "createdAt", "thumb"]
ADD_FIELDS = ["path", "title", "module", "theme"]

MAX_TITLE = 200
MAX_PATH = 4096
MAX_MODULE = 40
MAX_THEME = 120
MAX_THUMB = 160
MAX_WORKS = 500

BRAND_FIELDS = ["name", "colors", "fonts", "tone", "logo"]
COLOR_FIELDS = ["role", "hex"]
FONT_FIELDS = ["heading", "body"]
ROLES = ["primary", "accent", "text", "ground"]
MAX_BRAND_NAME = 80
MIN_COLORS = 2
MAX_COLORS = 8
MAX_FONT = 60
MAX_TONE = 400
MAX_LOGO = 4096

WORK_ID = re.compile(r"^WORK-[1-9]\d*$")
MODULE_TOKEN = re.compile(r"^[a-z][a-z0-9-]*$")
THUMB_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
HEX_COLOR = re.compile(r"^#[0-9a-f]{6}$", re.IGNORECASE)


class StudioError(Exception):
    """A store failure with a stable code, so a route or tool can say what went wrong."""

    def __init__(self, message: str, code: str = "studio_error", status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _assert_known_fields(obj: dict, allowed: list[str], where: str = "a work") -> None:
    for key in obj:
        if key not in allowed:
            raise StudioError(f'{where} has no field "{key}"; use {", ".join(allowed)}', "unknown_field")


def _clean_text(
    value: Any, field: str, max_length: int, required: bool = True
) -> Optional[str]:
    if value is None:
        if required:
            raise StudioError(f"{field} is required", "missing_field")
        return None
    if not isinstance(value, str):
        raise StudioError(f"{field} must be text", "invalid_field")
    text = value.strip()
    if not text:
        if required:
            raise StudioError(f"{field} is empty", "missing_field")
        return None
    if len(text) > max_length:
        raise StudioError(f"{field} is longer than {max_length} characters", "field_too_long")
    return text


def _expand_path(text: str) -> str:
    if text == "~":
        return str(Path.home())
    if text.startswith("~/"):
        return str(Path.home() / text[2:])
    return text if os.path.isabs(text) else str(Path.cwd() / text)


def clean_path(value: Any) -> str:
    text = _clean_text(value, "path", MAX_PATH)
    assert text is not None
    if "\0" in text:
        raise StudioError("path contains a null byte", "invalid_path")
    return _expand_path(text)


def clean_module(value: Any) -> str:
    raw = _clean_text(value, "module", MAX_MODULE)
    assert raw is not None
    text = re.sub(r"[\s_]+", "-", raw.lower())
    if not MODULE_TOKEN.match(text):
        raise StudioError(
            f'not a module name: "{text}" (use a lowercase word such as web, deck, '
            "infographic, motion or xiaohongshu)",
            "invalid_module",
        )
    return text


def clean_theme(value: Any) -> Optional[str]:
    return _clean_text(value, "theme", MAX_THEME, required=False)


def clean_thumb(value: Any, where: str = "thumb") -> Optional[str]:
    text = _clean_text(value, where, MAX_THUMB, required=False)
    if text is None:
        return None
    if not THUMB_NAME.match(text) or Path(text).name != text:
        raise StudioError(f'{where} must be a file name in thumbs/, not a path: "{text}"', "invalid_thumb")
    return text


def clean_created_at(value: Any, where: str = "createdAt") -> str:
    text = _clean_text(value, where, 40)
    assert text is not None
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise StudioError(f'{where} is not a date: "{text}"', "invalid_date") from None
    return text


def clean_id(value: Any) -> str:
    if not isinstance(value, str) or not WORK_ID.match(value.strip()):
        raise StudioError(f'not a work id: "{value}" (expected WORK-1)', "invalid_id")
    return value.strip()


def clean_role(value: Any, where: str) -> str:
    role = value.strip().lower() if isinstance(value, str) else ""
    if role not in ROLES:
        raise StudioError(
            f'{where} role must be one of {", ".join(ROLES)}, not "{value}"', "invalid_role"
        )
    return role


def clean_hex(value: Any, where: str) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not HEX_COLOR.match(text):
        raise StudioError(
            f'{where} needs a six-digit hex colour such as #1a2b3c, not "{value}"', "invalid_hex"
        )
    return text.lower()


def clean_logo(value: Any) -> str:
    text = _clean_text(value, "logo", MAX_LOGO, required=False)
    if text is None:
        return ""
    resolved = _expand_path(text)
    path = Path(resolved)
    try:
        info = path.lstat()
    except OSError:
        raise StudioError(
            f'logo is not a file: "{text}" — a brand logo must be an existing file', "invalid_logo"
        ) from None
    if path.is_symlink() or not path.is_file():
        raise StudioError(f'logo is not a regular file: "{text}"', "invalid_logo")
    return str(path)


def _color_label(color: dict) -> str:
    return f'{color["role"].capitalize()} {color["hex"]}'


def clean_brand(raw: Any, where: str = "a brand kit", check_logo: bool = False) -> dict:
    if not isinstance(raw, dict):
        raise StudioError(f"{where} is not an object", "invalid_brand")
    _assert_known_fields(raw, BRAND_FIELDS, where)
    name = _clean_text(raw.get("name"), "brand name", MAX_BRAND_NAME)
    colors_raw = raw.get("colors")
    if not isinstance(colors_raw, list):
        raise StudioError("colors must be a list of swatches with a role and a hex value", "invalid_colors")
    if not MIN_COLORS <= len(colors_raw) <= MAX_COLORS:
        raise StudioError(
            f"a brand kit has {MIN_COLORS} to {MAX_COLORS} colors, not {len(colors_raw)}", "invalid_colors"
        )
    colors = []
    for index, entry in enumerate(colors_raw):
        at = f"color {index + 1}"
        if not isinstance(entry, dict):
            raise StudioError(f"{at} is not a swatch object", "invalid_color")
        _assert_known_fields(entry, COLOR_FIELDS, at)
        colors.append({"role": clean_role(entry.get("role"), at), "hex": clean_hex(entry.get("hex"), at)})
    if not any(color["role"] == "text" for color in colors):
        raise StudioError("a brand kit needs at least one text color", "missing_role")
    if not any(color["role"] == "ground" for color in colors):
        raise StudioError("a brand kit needs at least one ground color", "missing_role")
    fonts_raw = raw.get("fonts") or {}
    if not isinstance(fonts_raw, dict):
        raise StudioError("fonts must be an object with a heading and a body font", "invalid_fonts")
    _assert_known_fields(fonts_raw, FONT_FIELDS, "fonts")
    logo_raw = raw.get("logo")
    return {
        "name": name,
        "colors": colors,
        "fonts": {
            "heading": _clean_text(fonts_raw.get("heading"), "heading font", MAX_FONT, required=False) or "",
            "body": _clean_text(fonts_raw.get("body"), "body font", MAX_FONT, required=False) or "",
        },
        "tone": _clean_text(raw.get("tone"), "tone", MAX_TONE, required=False) or "",
        "logo": clean_logo(logo_raw) if check_logo else (
            _clean_text(raw.get("logo"), "logo", MAX_LOGO, required=False) or ""
        ),
    }


def assert_contrast(colors: list[dict]) -> None:
    """Refuse the whole save when any text/ground pair misses AA for normal text."""
    texts = [color for color in colors if color["role"] == "text"]
    grounds = [color for color in colors if color["role"] == "ground"]
    failures = []
    for text in texts:
        for ground in grounds:
            ratio = contrast_ratio(text["hex"], ground["hex"])
            if ratio is None or ratio >= AA_NORMAL:
                continue
            failures.append(
                f'{_color_label(text)} on ground {ground["hex"]} measures {ratio:.1f}:1 — '
                f"at least {AA_NORMAL}:1 is needed for text."
            )
    if failures:
        raise StudioError("\n".join(failures), "contrast_failed")


def brand_report(colors: list[dict]) -> list[dict]:
    """Every non-ground colour against every ground, with its ratio and AA verdict."""
    grounds = [color for color in colors if color["role"] == "ground"]
    rows = []
    for color in colors:
        if color["role"] == "ground":
            continue
        for ground in grounds:
            ratio = contrast_ratio(color["hex"], ground["hex"])
            if ratio is None:
                continue
            rows.append(
                {
                    "role": color["role"],
                    "hex": color["hex"],
                    "groundHex": ground["hex"],
                    "ratio": round(ratio * 100) / 100,
                    "aa": ratio >= AA_NORMAL,
                }
            )
    return rows


def _read_json(path: Path, label: str) -> Any:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise StudioError(f"cannot read {label}: {exc}", "store_unreadable", 500) from None
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise StudioError(f"{label} is not valid JSON ({exc}); fix or remove it", "store_corrupt", 500) from None


def _write_private_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass
    handle = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=str(path.parent), prefix=f"{path.name}.", suffix=".tmp", delete=False
    )
    temp = Path(handle.name)
    try:
        with handle:
            handle.write(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
        try:
            temp.chmod(0o600)
        except OSError:
            pass
        temp.replace(path)
    except OSError:
        try:
            temp.unlink()
        except OSError:
            pass
        raise


def _normalize_work(raw: Any, where: str = "a work") -> dict:
    if not isinstance(raw, dict):
        raise StudioError(f"{where} is not an object", "invalid_work")
    _assert_known_fields(raw, WORK_FIELDS, where)
    # A hand-edited row must say which row is wrong, so every field error is
    # re-raised with the position in front of it.
    try:
        return {
            "id": clean_id(raw.get("id")),
            "title": _clean_text(raw.get("title"), f"{where} title", MAX_TITLE),
            "path": clean_path(raw.get("path")),
            "module": clean_module(raw.get("module")),
            "theme": clean_theme(raw.get("theme")),
            "createdAt": clean_created_at(raw.get("createdAt"), f"{where} createdAt"),
            "thumb": clean_thumb(raw.get("thumb"), f"{where} thumb"),
        }
    except StudioError as exc:
        if str(exc).startswith(where):
            raise
        raise StudioError(f"{where}: {exc}", exc.code, exc.status) from None


def _clean_input(input: dict) -> dict:
    if not isinstance(input, dict):
        raise StudioError("a work needs a path, a title and a module", "invalid_work")
    _assert_known_fields(input, ADD_FIELDS)
    work = {
        "path": clean_path(input.get("path")),
        "title": _clean_text(input.get("title"), "title", MAX_TITLE),
        "module": clean_module(input.get("module")),
    }
    # An absent theme is "leave it alone"; an explicit empty one clears it.
    if "theme" in input:
        work["theme"] = clean_theme(input.get("theme"))
    return work


def _next_id(works: list[dict]) -> str:
    highest = 0
    for work in works:
        try:
            number = int(work["id"][len("WORK-"):])
        except (TypeError, ValueError):
            continue
        highest = max(highest, number)
    return f"WORK-{highest + 1}"


def _by_recency(work: dict) -> tuple[str, int]:
    return (str(work.get("createdAt") or ""), int(str(work.get("id", "WORK-0"))[5:] or 0))


class Store:
    """The studio directory: library.json, brand.json and thumbs/."""

    def __init__(self, directory: Optional[Path] = None) -> None:
        self.dir = Path(directory) if directory else library_dir()
        self.library_path = self.dir / LIBRARY_FILE
        self.brand_path = self.dir / BRAND_FILE
        self.thumbs_dir = self.dir / THUMBS_DIR
        self.dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        for target in (self.dir, self.thumbs_dir):
            try:
                target.chmod(0o700)
            except OSError:
                pass
        self.thumbs_dir.mkdir(parents=True, exist_ok=True, mode=0o700)

    # ── works ────────────────────────────────────────────────────────────────

    def _read_library(self) -> list[dict]:
        parsed = _read_json(self.library_path, LIBRARY_FILE)
        if parsed is None:
            return []
        if not isinstance(parsed, list):
            raise StudioError(f"{LIBRARY_FILE} must hold a list of works", "store_corrupt", 500)
        return [
            _normalize_work(row, f"work {index + 1} in {LIBRARY_FILE}") for index, row in enumerate(parsed)
        ]

    def list_works(self) -> list[dict]:
        return sorted(self._read_library(), key=_by_recency, reverse=True)

    def add_work(self, input: dict) -> tuple[dict, bool]:
        clean = _clean_input(input)
        works = self._read_library()
        for index, work in enumerate(works):
            if work["path"] == clean["path"]:
                nxt = dict(work)
                nxt["title"] = clean["title"]
                nxt["module"] = clean["module"]
                if "theme" in clean:
                    nxt["theme"] = clean["theme"]
                works[index] = nxt
                _write_private_json(self.library_path, works)
                return nxt, False
        if len(works) >= MAX_WORKS:
            raise StudioError(
                f"the library holds {MAX_WORKS} works; remove one before adding another", "library_full", 409
            )
        work = {
            "id": _next_id(works),
            "title": clean["title"],
            "path": clean["path"],
            "module": clean["module"],
            "theme": clean.get("theme"),
            "createdAt": _now(),
            "thumb": None,
        }
        works.append(work)
        _write_private_json(self.library_path, works)
        return work, True

    def find_work(self, work_id: Any) -> dict:
        key = work_id.strip() if isinstance(work_id, str) else ""
        if not key:
            raise StudioError("a work id is required", "missing_id")
        for work in self._read_library():
            if work["id"] == key:
                return work
        raise StudioError(f"no work {key}", "not_found", 404)

    def remove_work(self, work_id: Any) -> dict:
        key = work_id.strip() if isinstance(work_id, str) else ""
        if not key:
            raise StudioError("a work id is required", "missing_id")
        works = self._read_library()
        for index, work in enumerate(works):
            if work["id"] == key:
                removed = works.pop(index)
                _write_private_json(self.library_path, works)
                return removed
        raise StudioError(f"no work {key}", "not_found", 404)

    # ── brand kit ────────────────────────────────────────────────────────────

    def _read_brand(self) -> Optional[dict]:
        parsed = _read_json(self.brand_path, BRAND_FILE)
        if parsed is None:
            return None
        return clean_brand(parsed, f"the brand kit in {BRAND_FILE}")

    def get_brand(self) -> dict:
        kit = self._read_brand()
        return {"kit": kit, "report": brand_report(kit["colors"]) if kit else []}

    def save_brand(self, input: Any) -> dict:
        kit = clean_brand(input, "a brand kit", check_logo=True)
        self._read_brand()
        assert_contrast(kit["colors"])
        _write_private_json(self.brand_path, kit)
        return {"kit": kit, "report": brand_report(kit["colors"])}


def hermes_home() -> Path:
    """This process's Hermes home, profile-aware when the runtime is importable."""
    try:
        from hermes_constants import get_hermes_home  # type: ignore[import-not-found]

        return Path(get_hermes_home())
    except Exception:
        return Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))


def library_dir() -> Path:
    """``$HERMES_HOME/studio`` — beside the rest of this profile's data."""
    return hermes_home() / "studio"


def open_store(directory: Optional[Path] = None) -> Store:
    return Store(Path(directory) if directory else library_dir())
