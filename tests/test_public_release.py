"""Contracts exercised by the public checkout. No native imports or network."""
from pathlib import Path
import json
import subprocess
import sys

import pytest

from score_data_generator.filesystem.records import read_json
from score_data_generator.filesystem.safety import IntegrityError, PathSafetyError, validate_external_root
from score_data_generator.planning.automatic_music import resolve_request
from score_data_generator.resources.profile import load_profile, _locked_json

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def test_resource_identity():
    profile = load_profile(ROOT)
    assert len(profile.rows) == 2656
    assert len({row["sha256"] for row in profile.rows}) == 2632
    assert profile.declaration["text_policy"]["system_fonts"] == "FORBID"
    with pytest.raises(IntegrityError):
        _locked_json(ROOT, "assets/TOOLCHAIN_LOCK.json", "0" * 64)


def test_checkout_and_store_are_protected():
    for path in (ROOT, ROOT / "score", ROOT.parent / "omr_assets" / "scratch"):
        with pytest.raises(PathSafetyError):
            validate_external_root(path, (ROOT,))


@pytest.mark.parametrize("path", sorted(EXAMPLES.glob("*.json")), ids=lambda p: p.stem)
def test_public_auto_selection(path, monkeypatch):
    from score_data_generator.planning.music_explain import explain_request
    raw = read_json(path)
    # Repeat one local draw so explanation and construction see the same piece.
    from unittest.mock import Mock
    draw = Mock(return_value=17)
    monkeypatch.setattr("secrets.randbits", draw)
    resolved = resolve_request(raw)
    assert raw["policy_id"] == "shared-music-request"
    assert resolved.request["schema_version"] == "sdg_generation_request"
    assert "root_seed" not in raw
    draw.assert_called_once_with(63)
    assert resolved.request["root_seed"] == draw.return_value
    explanation = explain_request(raw)
    assert explanation["status"] == "VALIDATED_SELECTIONS_ONLY", explanation.get("reason")
    assert explanation["automatic_selection"]["request"] == resolved.request
    for parent in explanation["parents"]:
        for component in parent["selections"]:
            if component["component"] == "instrumentation":
                assert component["handlers"]
                assert all(handler in parent["resolved_music"]["stages"] for handler in component["handlers"])


@pytest.mark.parametrize("path", sorted((EXAMPLES / "advanced").glob("*.json")), ids=lambda p: p.stem)
def test_public_explicit_request(path):
    from score_data_generator.planning.generation_request import GenerationRequest
    from score_data_generator.contracts.harmony_chart import HarmonyChart
    raw = read_json(path)
    if path.name == "harmony-chart.json":
        assert HarmonyChart.from_mapping(raw).as_mapping() == raw
    else:
        from score_data_generator.cli.generation import _fill_template
        prepared = _fill_template(raw)
        assert GenerationRequest.from_mapping(prepared).content["root_seed"] == prepared["root_seed"]


@pytest.mark.parametrize("request_name, layout, mode", [
    ("piano", "two-pages", "notes"),
    ("piano-d4", "two-pages", "notes"),
    ("trio", "two-pages", "ensemble"),
    ("guitar", "guitar", "ensemble"),
])
def test_documented_composition(request_name, layout, mode):
    """The README walkthrough and input index must agree on usable files."""
    request_path = f"examples/{request_name}.json"
    options_path = f"examples/options/{layout}.json"
    request = read_json(ROOT / request_path)
    options = read_json(ROOT / options_path)
    counts = {"full_score": request["primary_pages"], **options.get("sibling_pages", {})}
    assert set(counts) == set(options["candidates"])
    for view, candidates in options["candidates"].items():
        assert candidates
        for pages in candidates:
            assert len(pages) == counts[view]
            assert sum(sum(systems) for systems in pages) == request["body_measures"]
    calls = []
    docs = ["examples/README.md"]
    if request_name in {"piano", "guitar"}:
        docs.extend(["README.md", "README.ko.md"])
    for doc in docs:
        text = (ROOT / doc).read_text(encoding="utf-8")
        lines = [line for line in text.splitlines() if line.startswith(
            f"python -B tools/source_python.py compose --request {request_path} ")]
        assert len(lines) == 1
        assert f" --options {options_path} --midi {mode} --output ../" in lines[0]
        calls.append(lines[0])
    assert len(set(calls)) == 1


def test_public_examples_contain_no_fixed_random_inputs():
    def check(value):
        if isinstance(value, dict):
            for name, child in value.items():
                assert "seed" not in name.casefold()
                check(child)
        elif isinstance(value, list):
            for child in value:
                check(child)

    for path in EXAMPLES.rglob("*.json"):
        check(read_json(path))


def test_template_only_resolves_missing_fields(monkeypatch):
    from score_data_generator.cli.generation import _fill_template
    from score_data_generator.planning.generation_request import GenerationRequest

    raw = read_json(EXAMPLES / "advanced" / "fingering.json")
    draws = []
    monkeypatch.setattr("secrets.randbits", lambda bits: draws.append(bits) or (1 << bits) - 1)
    filled = _fill_template(raw)
    assert draws == [63, 16, 16]
    assert _fill_template(filled) == filled
    assert draws == [63, 16, 16]
    assert raw == read_json(EXAMPLES / "advanced" / "fingering.json")
    assert GenerationRequest.from_mapping(filled).content["root_seed"] == (1 << 63) - 1
    with pytest.raises(ValueError):
        GenerationRequest.from_mapping(raw)
    with pytest.raises(ValueError):
        GenerationRequest.from_mapping(_fill_template(dict(raw, root_seed=False)))
    with pytest.raises(ValueError):
        _fill_template(read_json(EXAMPLES / "advanced" / "harmony-chart.json"))


def test_bilingual_walkthrough_and_gallery():
    import re
    pages = set()
    for filename in ("README.md", "README.ko.md"):
        text = (ROOT / filename).read_text(encoding="utf-8")
        other = "README.md" if filename == "README.ko.md" else "README.ko.md"
        assert f"]({other})" in text
        assert "seed" not in text.lower() and "시드" not in text
        images = re.findall(r"!\[[^\]]+\]\((docs/images/[^)]+\.png)\)", text)
        assert sorted(images) == sorted("docs/images/" + x + ".png"
                                        for x in ("piano", "trio", "guitar", "guitar-tab"))
        for path in images:
            assert (ROOT / path).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        pages.add(tuple(line for line in text.splitlines() if line.startswith("python ")))
    assert len(pages) == 1


def test_standard_library_entry():
    result = subprocess.run([sys.executable, "-B", "tools/source_python.py", "-S", "-m",
                             "score_data_generator.cli.main", "support", "--explain",
                             "--request", "examples/piano.json"], cwd=ROOT, capture_output=True)
    assert result.returncode == 0, result.stderr.decode("utf-8")
    assert json.loads(result.stdout)["status"] == "VALIDATED_SELECTIONS_ONLY"


def test_no_overwrite():
    from score_data_generator.cli.general import _new_output
    with pytest.raises(FileExistsError):
        _new_output(EXAMPLES / "piano.json", ())
