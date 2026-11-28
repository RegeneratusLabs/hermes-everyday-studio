"""everyday-studio — the Studio page and the design skill that fills it.

Wires: one tool (``studio_library``, the model's door into the same works library
the page shows), the bundled ``studio`` skill, and a dashboard router the desktop
page reaches through ``ctx.rest``.

The library lives in this profile's own data directory (``$HERMES_HOME/studio``),
so a work registered in chat appears on the page without a restart and the two
surfaces cannot disagree.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import studio_store  # noqa: E402
from studio_store import StudioError  # noqa: E402

MAX_LISTED = 50
MAX_SHOWN_PATH = 220


def _store() -> studio_store.Store:
    return studio_store.open_store()


def work_line(work: dict) -> str:
    """One work as a line: its id, title, module and path — enough to act on next."""
    path = str(work.get("path") or "")
    if len(path) > MAX_SHOWN_PATH:
        path = f"{path[:MAX_SHOWN_PATH - 1]}…"
    theme = f", {work['theme']}" if work.get("theme") else ""
    return f"{work['id']}  {work['title']}  [{work['module']}{theme}]  {path}"


def brand_summary(result: dict) -> str:
    """A saved kit as the model reads it: palette, type, tone and the AA verdict per pair."""
    kit = result.get("kit")
    report = result.get("report") or []
    if not kit:
        return "No brand kit saved yet."
    colors = ", ".join(f"{color['role']} {color['hex']}" for color in kit["colors"])
    fonts_block = kit.get("fonts") or {}
    fonts = (
        f"heading {fonts_block.get('heading') or 'not set'}, body {fonts_block.get('body') or 'not set'}"
        if fonts_block.get("heading") or fonts_block.get("body")
        else "not set"
    )
    lines = [
        f"Brand: {kit['name']}",
        f"Colors: {colors}",
        f"Fonts: {fonts}",
        f"Tone: {kit.get('tone') or 'not set'}",
        f"Logo: {kit.get('logo') or 'none'}",
    ]
    if report:
        lines.append("Contrast:")
        for row in report:
            verdict = "passes AA" if row["aa"] else "fails AA"
            lines.append(
                f"  {row['role']} {row['hex']} on ground {row['groundHex']} — "
                f"{row['ratio']:.1f}:1, {verdict}"
            )
    return "\n".join(lines)


SCHEMA = {
    "name": "studio_library",
    "description": (
        "Keep the Studio's works library and the saved brand kit. At delivery time register the "
        "delivered file with action 'add': give its path, a title, and the module it belongs to "
        "(web, deck, infographic, motion or xiaohongshu). Adding the same path again updates that "
        "work instead of duplicating it. Use 'list' to see what is registered, and 'remove' with an "
        "id to withdraw a work. Use action 'brand' with op 'get' at the start of a design task to "
        "read the user's saved brand kit (colors, fonts, tone) and let it steer the work; op 'save' "
        "stores a kit, refusing one whose text colors do not reach AA contrast on its ground colors. "
        "This only records paths inside the studio's own library directory; it never opens, moves or "
        "changes the delivered file, and it does not read anything outside that directory. Record "
        "only what was actually delivered."
    ),
    "parameters": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "action": {
                "type": "string",
                "enum": ["add", "list", "remove", "brand"],
                "description": "What to do: the works library, or the brand kit.",
            },
            "id": {"type": "string", "description": "The work id, for remove."},
            "path": {
                "type": "string",
                "description": "For add: the delivered file, absolute or starting with ~/.",
            },
            "title": {"type": "string", "description": "For add: what the work is, in a few words."},
            "module": {
                "type": "string",
                "description": "For add: the studio module it came from — web, deck, infographic, motion or xiaohongshu.",
            },
            "theme": {
                "type": "string",
                "description": "For add: an optional theme or direction it explored. An empty string clears it on update.",
            },
            "op": {"type": "string", "enum": ["get", "save"], "description": "For brand: 'get' reads the saved kit, 'save' stores one."},
            "kit": {
                "type": "object",
                "description": (
                    "For brand save: {name, colors: [{role: primary|accent|text|ground, "
                    'hex: "#rrggbb"}], fonts: {heading, body}, tone, logo}.'
                ),
            },
        },
        "required": ["action"],
    },
}


def handle_library(params: Optional[dict] = None, **kwargs: Any) -> str:
    raw = dict(params or {})
    action = raw.get("action")
    verb = "read" if action == "list" or (action == "brand" and raw.get("op") != "save") else "saved"
    try:
        store = _store()
        if action == "add":
            fields = {key: value for key, value in raw.items() if key != "action"}
            work, created = store.add_work(fields)
            return json.dumps(
                {
                    "message": f"{'Registered' if created else 'Updated'} {work['id']}: "
                    f"{work['title']} [{work['module']}] — {work['path']}"
                }
            )
        if action == "list":
            works = store.list_works()
            if not works:
                return json.dumps(
                    {"message": 'Works: none registered yet. Register a delivered file with action "add".'}
                )
            shown = works[:MAX_LISTED]
            lines = [f"Works ({len(works)})", *[work_line(work) for work in shown]]
            if len(works) > len(shown):
                lines.append(f"+{len(works) - len(shown)} more — remove one to keep the list short.")
            return json.dumps({"message": "\n".join(lines)})
        if action == "remove":
            removed = store.remove_work(raw.get("id"))
            return json.dumps({"message": f"Removed {removed['id']}: {removed['title']}"})
        if action == "brand":
            op = raw.get("op")
            if op == "save":
                saved = store.save_brand(raw.get("kit"))
                return json.dumps(
                    {
                        "message": f'Saved the brand kit "{saved["kit"]["name"]}": '
                        f'{len(saved["kit"]["colors"])} colors; text on ground passes AA.'
                    }
                )
            if op in (None, "get"):
                return json.dumps({"message": brand_summary(store.get_brand())})
            return json.dumps({"message": f'Not saved: "{op}" is not get or save.'})
        return json.dumps({"message": f'Not saved: "{action}" is not add, list, remove or brand.'})
    except StudioError as exc:
        return json.dumps({"message": f"Not {verb}: {exc}"})
    except Exception as exc:  # a store fault must arrive as a sentence, never a raise
        logger.debug("studio_library failed", exc_info=True)
        return json.dumps({"message": f"Not {verb}: {exc}"})


def register(ctx) -> None:
    ctx.register_tool(
        name="studio_library",
        toolset="studio",
        schema=SCHEMA,
        handler=handle_library,
        description=SCHEMA["description"].split(".")[0],
        emoji="\U0001F3A8",
    )
    skill = _HERE / "skills" / "studio" / "SKILL.md"
    try:
        ctx.register_skill("studio", skill)
    except Exception:
        logger.warning("everyday-studio: could not register the studio skill", exc_info=True)
    logger.info("everyday-studio: registered studio_library and the studio skill")
