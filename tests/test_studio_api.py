"""The routes and the export path, without a browser or a network.

The router is imported the way the dashboard imports it (its own module file, with
the plugin root on `sys.path`), so a broken import is a failing test rather than a
404 in the app.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import studio_export  # noqa: E402
import studio_specimens  # noqa: E402


@pytest.fixture()
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    spec = importlib.util.spec_from_file_location("studio_api_under_test", ROOT / "dashboard" / "plugin_api.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(coro):
    return asyncio.run(coro)


def test_health_reports_the_library_it_will_use(api, tmp_path):
    payload = run(api.health())
    assert payload["ok"] is True
    assert payload["works"] == 0
    assert payload["library"] == str(tmp_path / "home" / "studio" / "library.json")


def test_a_registered_work_comes_back_from_the_route(api, tmp_path):
    studio = tmp_path / "home" / "studio"
    studio.mkdir(parents=True)
    page = tmp_path / "poster.html"
    page.write_text("<h1>Poster</h1>", encoding="utf-8")
    (studio / "library.json").write_text(
        '[{"id": "WORK-1", "title": "Poster", "path": "%s", "module": "poster",'
        ' "theme": null, "createdAt": "2026-11-28T00:00:00.000Z", "thumb": null}]' % page
    )
    payload = run(api.works())
    assert payload["ok"] is True
    assert [row["id"] for row in payload["works"]] == ["WORK-1"]


def test_preview_returns_the_html_and_never_a_path(api, tmp_path):
    studio = tmp_path / "home" / "studio"
    studio.mkdir(parents=True)
    page = tmp_path / "poster.html"
    page.write_text("<!doctype html><h1>Poster</h1>", encoding="utf-8")
    (studio / "library.json").write_text(
        '[{"id": "WORK-1", "title": "Poster", "path": "%s", "module": "poster",'
        ' "theme": null, "createdAt": "2026-11-28T00:00:00.000Z", "thumb": null}]' % page
    )
    payload = run(api.preview(id="WORK-1"))
    assert payload["ok"] is True
    assert "<h1>Poster</h1>" in payload["html"]
    assert "path" not in payload


def test_preview_of_an_unknown_id_is_a_quiet_404(api):
    response = run(api.preview(id="WORK-9"))
    assert response.status_code == 404


def test_a_request_cannot_name_a_file(api, tmp_path):
    """The route takes an id. A path in its place is not a work id, so it is refused."""
    response = run(api.preview(id="../../.env"))
    assert response.status_code == 404


def test_the_specimen_route_serves_a_pinned_sheet_and_refuses_everything_else(api):
    served = run(api.specimen(name="en/06-trading-cards.jpg"))
    assert served["ok"] is True and served["mime"] == "image/jpeg"
    assert served["size"] > 10_000
    for name in ["../SKILL.md", "en/../../SKILL.md", "/etc/passwd", "en/not-pinned.jpg", ""]:
        response = run(api.specimen(name=name))
        assert response.status_code == 404, name


def test_a_thumbnail_name_cannot_climb_out_of_thumbs(api):
    for name in ["../library.json", "..", "/etc/passwd", "a/b.png"]:
        response = run(api.thumb(name=name))
        assert response.status_code == 404, name


def test_export_without_a_browser_is_a_sentence(api, tmp_path, monkeypatch):
    monkeypatch.setattr(studio_export, "find_chrome_binary", lambda home=None: "")
    studio = tmp_path / "home" / "studio"
    studio.mkdir(parents=True)
    page = tmp_path / "poster.html"
    page.write_text("<h1>Poster</h1>", encoding="utf-8")
    (studio / "library.json").write_text(
        '[{"id": "WORK-1", "title": "Poster", "path": "%s", "module": "poster",'
        ' "theme": null, "createdAt": "2026-11-28T00:00:00.000Z", "thumb": null}]' % page
    )
    response = run(api.export(id="WORK-1", format="png"))
    assert response.status_code == 503
    assert b"browser" in response.body


def test_an_unknown_format_is_refused_before_any_render(api, tmp_path):
    studio = tmp_path / "home" / "studio"
    studio.mkdir(parents=True)
    page = tmp_path / "poster.html"
    page.write_text("<h1>Poster</h1>", encoding="utf-8")
    (studio / "library.json").write_text(
        '[{"id": "WORK-1", "title": "Poster", "path": "%s", "module": "poster",'
        ' "theme": null, "createdAt": "2026-11-28T00:00:00.000Z", "thumb": null}]' % page
    )
    response = run(api.export(id="WORK-1", format="exe"))
    assert response.status_code == 400


def test_a_non_html_work_is_refused_for_preview(tmp_path):
    movie = tmp_path / "loop.mp4"
    movie.write_bytes(b"\x00\x00")
    with pytest.raises(studio_export.StudioError) as caught:
        studio_export.read_preview({"id": "WORK-1", "path": str(movie)})
    assert caught.value.code == "not_html"


def test_a_symlinked_artifact_is_not_read(tmp_path):
    real = tmp_path / "real.html"
    real.write_text("<h1>Poster</h1>", encoding="utf-8")
    link = tmp_path / "link.html"
    link.symlink_to(real)
    with pytest.raises(studio_export.StudioError) as caught:
        studio_export.read_preview({"id": "WORK-1", "path": str(link)})
    assert caught.value.code == "not_a_file"


def test_the_export_name_is_ascii_and_header_safe():
    name = studio_export.export_filename({"title": "Sprig & Soil — market “poster”"}, "pdf")
    assert name.endswith(".pdf")
    assert "&" not in name and "“" not in name
    assert name.startswith("Sprig")


def test_the_pinned_sheet_list_matches_the_shipped_files():
    served = 0
    for name in studio_specimens.SPECIMEN_FILES:
        assert studio_specimens.read_specimen(name) is not None, name
        served += 1
    assert served == 9
