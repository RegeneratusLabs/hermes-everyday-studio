"""The store: what it records, what it refuses, and the file it keeps.

Every test points the store at a throwaway directory, so the shipped code never
touches a real `$HERMES_HOME`.
"""

from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import studio_store as store_mod
from studio_store import StudioError

GOOD_KIT = {
    "name": "Sprig & Soil",
    "colors": [
        {"role": "text", "hex": "#1b1b1b"},
        {"role": "ground", "hex": "#f6f3ec"},
        {"role": "accent", "hex": "#2f6f4e"},
    ],
    "fonts": {"heading": "Fraunces", "body": "Inter"},
    "tone": "Dry, unhurried.",
    "logo": "",
}


@pytest.fixture()
def studio(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    return store_mod.open_store(home / "studio"), home


@pytest.fixture()
def artifact(tmp_path):
    page = tmp_path / "poster.html"
    page.write_text("<!doctype html><h1>Poster</h1>", encoding="utf-8")
    return page


def test_an_empty_store_reads_as_empty_without_creating_a_library(studio):
    store, _ = studio
    assert store.list_works() == []
    assert not store.library_path.exists()
    assert store.get_brand() == {"kit": None, "report": []}


def test_add_registers_one_work_with_an_id_and_a_timestamp(studio, artifact):
    store, _ = studio
    work, created = store.add_work({"path": str(artifact), "title": "Poster", "module": "poster"})
    assert created is True
    assert work["id"] == "WORK-1"
    assert work["thumb"] is None
    assert work["createdAt"].endswith("Z")
    assert [row["id"] for row in store.list_works()] == ["WORK-1"]


def test_the_same_path_updates_instead_of_duplicating(studio, artifact):
    store, _ = studio
    first, _ = store.add_work({"path": str(artifact), "title": "Poster", "module": "poster"})
    second, created = store.add_work(
        {"path": str(artifact), "title": "Poster v2", "module": "poster", "theme": "Field Journal"}
    )
    assert created is False
    assert second["id"] == first["id"]
    assert second["title"] == "Poster v2"
    assert [row["title"] for row in store.list_works()] == ["Poster v2"]


def test_an_absent_theme_leaves_the_old_one_and_an_empty_theme_clears_it(studio, artifact):
    store, _ = studio
    store.add_work({"path": str(artifact), "title": "Poster", "module": "poster", "theme": "Neo Swiss"})
    kept, _ = store.add_work({"path": str(artifact), "title": "Poster", "module": "poster"})
    assert kept["theme"] == "Neo Swiss"
    cleared, _ = store.add_work({"path": str(artifact), "title": "Poster", "module": "poster", "theme": ""})
    assert cleared["theme"] is None


def test_works_are_listed_newest_first(studio, tmp_path):
    store, _ = studio
    for index, name in enumerate(["a", "b", "c"]):
        page = tmp_path / f"{name}.html"
        page.write_text("<p>x</p>", encoding="utf-8")
        work, _ = store.add_work({"path": str(page), "title": name.upper(), "module": "web"})
        raw = json.loads(store.library_path.read_text())
        raw[-1]["createdAt"] = f"2026-11-0{index + 1}T00:00:00.000Z"
        store.library_path.write_text(json.dumps(raw))
    assert [row["title"] for row in store.list_works()] == ["C", "B", "A"]


def test_an_unknown_field_is_refused_by_name(studio, artifact):
    store, _ = studio
    with pytest.raises(StudioError) as caught:
        store.add_work({"path": str(artifact), "title": "Poster", "module": "web", "colour": "#fff"})
    assert caught.value.code == "unknown_field"
    assert "colour" in str(caught.value)
    assert store.list_works() == []


@pytest.mark.parametrize(
    "input,code",
    [
        ({"path": "", "title": "x", "module": "web"}, "missing_field"),
        ({"path": "/tmp/x.html", "title": "", "module": "web"}, "missing_field"),
        # "Web Page" is normalised to web-page, which is a legal token; a module that
        # starts with a digit or carries a dot is not.
        ({"path": "/tmp/x.html", "title": "x", "module": "9lives"}, "invalid_module"),
        ({"path": "/tmp/x.html", "title": "x", "module": "web.page"}, "invalid_module"),
        ({"path": "/tmp/x.html", "title": "x", "module": "web", "thumb": "../etc/passwd"}, "unknown_field"),
        ({"path": "/tmp/x.html", "title": "x" * 201, "module": "web"}, "field_too_long"),
    ],
)
def test_bad_input_is_refused_with_a_stable_code(studio, input, code):
    store, _ = studio
    with pytest.raises(StudioError) as caught:
        store.add_work(input)
    assert caught.value.code == code


def test_a_module_name_is_normalised(studio, artifact):
    store, _ = studio
    work, _ = store.add_work({"path": str(artifact), "title": "Poster", "module": "Social Set"})
    assert work["module"] == "social-set"
    underscored, _ = store.add_work({"path": str(artifact), "title": "Poster", "module": "social_set"})
    assert underscored["module"] == "social-set"


def test_a_row_edited_by_hand_is_reported_by_position(studio, artifact):
    store, _ = studio
    store.add_work({"path": str(artifact), "title": "Poster", "module": "poster"})
    raw = json.loads(store.library_path.read_text())
    raw[0]["module"] = "9 not a module"
    store.library_path.write_text(json.dumps(raw))
    with pytest.raises(StudioError) as caught:
        store.list_works()
    assert "work 1" in str(caught.value)


def test_a_corrupt_file_is_a_sentence_not_a_traceback(studio):
    store, _ = studio
    store.library_path.write_text("{ not json")
    with pytest.raises(StudioError) as caught:
        store.list_works()
    assert caught.value.code == "store_corrupt"
    assert caught.value.status == 500


def test_remove_takes_the_row_and_leaves_the_rest(studio, tmp_path):
    store, _ = studio
    kept = tmp_path / "kept.html"
    kept.write_text("<p>x</p>", encoding="utf-8")
    store.add_work({"path": str(kept), "title": "Kept", "module": "web"})
    doomed = tmp_path / "doomed.html"
    doomed.write_text("<p>x</p>", encoding="utf-8")
    work, _ = store.add_work({"path": str(doomed), "title": "Doomed", "module": "web"})
    removed = store.remove_work(work["id"])
    assert removed["id"] == work["id"]
    assert [row["title"] for row in store.list_works()] == ["Kept"]
    with pytest.raises(StudioError) as caught:
        store.remove_work(work["id"])
    assert caught.value.status == 404


def test_a_brand_kit_saves_and_reports_every_pair(studio):
    store, _ = studio
    saved = store.save_brand(GOOD_KIT)
    assert saved["kit"]["name"] == "Sprig & Soil"
    pairs = {(row["role"], row["groundHex"]) for row in saved["report"]}
    assert pairs == {("text", "#f6f3ec"), ("accent", "#f6f3ec")}
    assert all(row["aa"] for row in saved["report"])
    assert store.get_brand()["kit"]["tone"] == "Dry, unhurried."


def test_a_kit_that_cannot_be_read_is_refused_and_nothing_is_written(studio):
    store, _ = studio
    bad = {
        "name": "Mud",
        "colors": [{"role": "text", "hex": "#cccccc"}, {"role": "ground", "hex": "#ffffff"}],
        "fonts": {},
        "tone": "",
        "logo": "",
    }
    with pytest.raises(StudioError) as caught:
        store.save_brand(bad)
    assert caught.value.code == "contrast_failed"
    assert "1.6:1" in str(caught.value)
    assert not store.brand_path.exists()


def test_a_kit_needs_a_text_and_a_ground(studio):
    store, _ = studio
    # Enough swatches, but no text and no ground among them.
    with pytest.raises(StudioError) as caught:
        store.save_brand(
            {
                **GOOD_KIT,
                "colors": [{"role": "accent", "hex": "#2f6f4e"}, {"role": "primary", "hex": "#b4552f"}],
            }
        )
    assert caught.value.code == "missing_role"
    assert "text color" in str(caught.value)


def test_a_kit_has_a_floor_and_a_ceiling_on_colours(studio):
    store, _ = studio
    with pytest.raises(StudioError) as caught:
        store.save_brand({**GOOD_KIT, "colors": [{"role": "text", "hex": "#111111"}]})
    assert caught.value.code == "invalid_colors"


def test_a_logo_must_be_a_real_regular_file(studio, tmp_path):
    store, _ = studio
    with pytest.raises(StudioError) as caught:
        store.save_brand({**GOOD_KIT, "logo": str(tmp_path / "nope.png")})
    assert caught.value.code == "invalid_logo"
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"\x89PNG\r\n\x1a\n")
    saved = store.save_brand({**GOOD_KIT, "logo": str(logo)})
    assert saved["kit"]["logo"] == str(logo)


def test_the_library_file_is_private_and_written_atomically(studio, artifact):
    store, _ = studio
    store.add_work({"path": str(artifact), "title": "Poster", "module": "poster"})
    mode = stat.S_IMODE(store.library_path.stat().st_mode)
    assert mode == 0o600
    assert stat.S_IMODE(store.dir.stat().st_mode) == 0o700
    assert not list(store.dir.glob("*.tmp"))


def test_nothing_outside_the_studio_directory_is_opened(studio):
    """A path is recorded as text: a device, a system file, a missing one — all just strings."""
    store, _ = studio
    for path in ["/etc/passwd", "/dev/null", "/tmp/does-not-exist.html"]:
        work, _ = store.add_work({"path": path, "title": path, "module": "web"})
        assert work["path"] == path


def test_a_relative_path_is_resolved_against_the_working_directory(monkeypatch, studio, tmp_path):
    """The store never opens the path, so it resolves it and keeps the string."""
    store, _ = studio
    monkeypatch.chdir(tmp_path)
    work, _ = store.add_work({"path": "drafts/poster.html", "title": "Poster", "module": "web"})
    assert work["path"] == str(tmp_path / "drafts" / "poster.html")
