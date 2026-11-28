"""Serving a delivered work: preview bytes, and a PNG or PDF rendered by Chromium's headless shell.

Two rules shape this file:

 - **The library is the allowlist.** A request names a work id; the artifact
   path comes from that row, never from the request. A row that does not point
   at a regular ``.html`` file is refused with a sentence, so neither route can
   be turned into a file reader.
 - **Every failure is a sentence.** The page shows what the answer said; a stack,
   a raw errno or an empty body would leave the user without a next step.

The browser is whatever the user already has: a configured path first, then the
newest ``chrome-headless-shell`` (or ``chromium``) under the Playwright cache,
then a system Chromium on PATH.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from studio_store import StudioError

EXPORT_FORMATS = {"png", "pdf"}
RENDER_TIMEOUT_S = 60
MAX_PREVIEW_BYTES = 8 * 1024 * 1024
MAX_EXPORT_BYTES = 32 * 1024 * 1024

COMMON_FLAGS = [
    "--no-sandbox",
    "--disable-gpu",
    "--disable-dev-shm-usage",
    "--disable-crash-reporter",
    "--no-first-run",
    "--disable-extensions",
    "--virtual-time-budget=5000",
    "--run-all-compositor-stages-before-draw",
]

_SYSTEM_NAMES = [
    "chromium",
    "chromium-browser",
    "google-chrome",
    "google-chrome-stable",
    "chrome-headless-shell",
]


def _playwright_candidates(home: Path) -> list[str]:
    cache = home / ".cache" / "ms-playwright"
    if not cache.is_dir():
        return []

    def by_version(prefix: str) -> list[tuple[int, Path]]:
        rows = []
        for entry in cache.iterdir():
            if not entry.name.startswith(prefix):
                continue
            try:
                version = int(entry.name[len(prefix):])
            except ValueError:
                version = 0
            rows.append((version, entry))
        return sorted(rows, reverse=True)

    found = []
    for _, entry in by_version("chromium_headless_shell-"):
        for arch in ("chrome-headless-shell-linux64", "chrome-headless-shell-mac-arm64", "chrome-headless-shell-mac-x64"):
            binary = entry / arch / "chrome-headless-shell"
            if binary.is_file():
                found.append(str(binary))
    for _, entry in by_version("chromium-"):
        for arch in ("chrome-linux64", "chrome-mac-arm64", "chrome-mac-x64"):
            binary = entry / arch / "chrome"
            if binary.is_file():
                found.append(str(binary))
    return found


def find_chrome_binary(home: Optional[Path] = None) -> str:
    """An absolute browser path, or '' when none is installed."""
    home = Path(home or Path.home())
    for candidate in _playwright_candidates(home):
        return candidate
    for candidate in (
        home / ".local" / "bin" / "chromium",
        home / ".cache" / "puppeteer" / "chrome",
    ):
        if candidate.is_file():
            return str(candidate)
    for name in _SYSTEM_NAMES:
        resolved = shutil.which(name)
        if resolved:
            return resolved
    return ""


def resolve_chrome(configured: str = "") -> str:
    """The configured binary, or auto-detection. Empty config means 'find it'."""
    value = configured.strip() if isinstance(configured, str) else ""
    if value and Path(value).expanduser().is_file():
        return str(Path(value).expanduser())
    return find_chrome_binary()


def artifact_file(work: dict) -> tuple[Path, int]:
    """One work's artifact as a regular HTML file. Never follows a symlink."""
    work_id = str(work.get("id") or "this work")
    raw = str(work.get("path") or "")
    if not raw.lower().endswith(".html"):
        raise StudioError(
            f"{work_id} is not an HTML page, so it cannot be previewed or exported here", "not_html", 415
        )
    path = Path(raw)
    try:
        info = path.lstat()
    except OSError:
        raise StudioError(f"The file for {work_id} is not there any more: {raw}", "missing_file", 404) from None
    if path.is_symlink() or not path.is_file():
        raise StudioError(f"The file for {work_id} is not a regular file: {raw}", "not_a_file", 415)
    return path, info.st_size


def read_preview(work: dict) -> bytes:
    """The work's HTML bytes, capped so a huge page cannot be held in memory."""
    path, size = artifact_file(work)
    if size > MAX_PREVIEW_BYTES:
        raise StudioError(
            f"{work['id']} is {round(size / (1024 * 1024))} MB; previews stop at "
            f"{MAX_PREVIEW_BYTES // (1024 * 1024)} MB. Export it instead.",
            "too_large",
            413,
        )
    try:
        return path.read_bytes()
    except OSError:
        raise StudioError(f"The file for {work['id']} could not be read: {path}", "unreadable_file", 500) from None


def export_filename(work: dict, fmt: str) -> str:
    """A download name that is safe in a header and readable on disk."""
    title = str(work.get("title") or "")
    import re

    ascii_title = title.encode("ascii", "ignore").decode("ascii")
    safe = re.sub(r"[^A-Za-z0-9 ._-]+", "-", ascii_title)
    safe = re.sub(r"\s+", " ", safe).strip(" .-")[:80].strip()
    return f"{safe or 'studio-work'}.{fmt}"


def build_export_args(chrome: str, file: Path, output: Path, fmt: str) -> list[str]:
    if fmt not in EXPORT_FORMATS:
        raise StudioError(f'"{fmt}" is not an export format; use png or pdf', "invalid_format")
    if not chrome:
        raise StudioError(
            "No browser found to render this work; install the Chromium headless shell or set "
            "chrome_binary for the everyday-studio plugin",
            "no_browser",
            503,
        )
    url = file.resolve().as_uri()
    if fmt == "pdf":
        return [chrome, *COMMON_FLAGS, "--no-pdf-header-footer", f"--print-to-pdf={output}", url]
    return [
        chrome,
        *COMMON_FLAGS,
        "--hide-scrollbars",
        "--window-size=1920,1080",
        "--force-device-scale-factor=1",
        f"--screenshot={output}",
        url,
    ]


def render(work: dict, fmt: str, chrome: str, work_dir: Path) -> tuple[bytes, str]:
    """Render one work to PNG or PDF. Returns the bytes and the download name."""
    if fmt not in EXPORT_FORMATS:
        raise StudioError(f'"{fmt or "no format"}" is not an export format; use png or pdf', "invalid_format")
    path, _ = artifact_file(work)
    if not chrome or not Path(chrome).is_file():
        raise StudioError(
            "No browser found to render this work; install the Chromium headless shell or set "
            "chrome_binary for the everyday-studio plugin",
            "no_browser",
            503,
        )
    export_dir = Path(work_dir) / "exports"
    export_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        export_dir.chmod(0o700)
    except OSError:
        pass
    with tempfile.NamedTemporaryFile("wb", dir=str(export_dir), prefix="render-", suffix=f".{fmt}", delete=False) as handle:
        output = Path(handle.name)
    argv = build_export_args(chrome, path, output, fmt)
    try:
        try:
            completed = subprocess.run(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=RENDER_TIMEOUT_S,
            )
        except subprocess.TimeoutExpired:
            raise StudioError(
                f"Rendering {work['id']} timed out after {RENDER_TIMEOUT_S} seconds", "render_timeout", 504
            ) from None
        except OSError as exc:
            raise StudioError(f"The browser could not be started: {exc}", "render_failed", 502) from None
        if not output.exists() or output.stat().st_size == 0:
            tail = (completed.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
            raise StudioError(
                f"The browser did not produce a file (exit {completed.returncode}); try again or "
                f"export to PDF. {tail[0]}".strip(),
                "render_failed",
                502,
            )
        size = output.stat().st_size
        if size > MAX_EXPORT_BYTES:
            raise StudioError(
                f"The rendered {fmt.upper()} is larger than {MAX_EXPORT_BYTES // (1024 * 1024)} MB; "
                "export a smaller page",
                "export_too_large",
                500,
            )
        return output.read_bytes(), export_filename(work, fmt)
    finally:
        try:
            output.unlink()
        except OSError:
            pass


def chrome_hint() -> str:
    """One line for the page when export is unavailable."""
    found = find_chrome_binary()
    return "" if found else os.pathsep.join(_SYSTEM_NAMES)
