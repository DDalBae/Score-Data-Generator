"""Compose one automatic request and write its typed score and all requested views."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from .general import _emit, _new_output, _protected, _repository
from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.filesystem.records import read_json, safe_mkdir_chain, write_json
from score_data_generator.filesystem.safety import directory, read_regular, safe_parts


def _documents(plan):
    from score_data_generator.composition.general import compose_general
    from score_data_generator.core.engraving import EngravingPlan
    from score_data_generator.core.score import Score
    from score_data_generator.execution.score_view_products import source_projection
    from score_data_generator.mei.general import write_general_mei

    if len(plan.parents) != 1:
        raise ValueError("One automatic source is required")
    parent = plan.parents[0]
    score, layout = compose_general(plan.request(parent))
    views = [("full_score", score, layout)]
    for spec in parent.get("score_views", []):
        projected, engraving, _ = source_projection(score, layout, parent, spec)
        views.append((spec["view_id"], projected, engraving))
    for name, typed, engraving in views:
        if len(safe_parts(name, "view id")) != 1:
            raise ValueError("Invalid view identifier")
        source = typed.as_mapping()
        layout_data = engraving.as_mapping()
        if (Score.from_mapping(source).as_mapping() != source
                or EngravingPlan.from_mapping(layout_data, typed) != engraving):
            raise ValueError("Source or engraving did not round trip")
        yield name, source, layout_data, write_general_mei(typed, engraving)


def _write_midi(source, mode, save, root):
    from score_data_generator.notation.source_performance import (
        ENSEMBLE_PROFILE, KIT_PROFILE, REFERENCE_PROFILE, preview,
    )
    from score_data_generator.dataset.source_performance import validate_bytes

    profiles = {"notes": None, "ensemble": ENSEMBLE_PROFILE,
                "reference": REFERENCE_PROFILE, "kit": KIT_PROFILE}
    midi, timing = preview(source, profile=profiles[mode])
    save("preview.mid", midi)
    save("timing.json", timing)
    return validate_bytes(source, read_regular(root / "preview.mid", "MIDI file")[0],
                          read_json(root / "timing.json"))


def main(argv):
    from score_data_generator.dataset.validation_session import source_validation_scope
    from score_data_generator.planning.automatic_music import compile_automatic_plan, resolve_request
    from score_data_generator.resources.profile import load_profile

    parser = argparse.ArgumentParser(prog="score-data-generator compose", description=__doc__)
    _repository(parser, select_host=True)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="fresh directory outside the checkout")
    parser.add_argument("--options", type=Path, help="optional sibling_pages and candidates JSON")
    parser.add_argument("--midi", choices=("notes", "ensemble", "reference", "kit"),
                        help="explicit performance scope, checked against the source")
    args = parser.parse_args(argv)
    profile = load_profile(args.repository_root, host_profile=args.host_profile)
    inputs = [path.absolute() for path in (args.request, args.options) if path is not None]
    root = _new_output(args.output, (*_protected(profile.repository), *inputs))
    options = read_json(args.options.absolute()) if args.options else {}
    if type(options) is not dict or set(options) - {"sibling_pages", "candidates"}:
        parser.error("Options accept only sibling_pages and candidates")
    request = read_json(args.request.absolute())
    resolved = resolve_request(request)
    safe_mkdir_chain(root.parent)
    root.mkdir()
    owner = directory(root, "source output")[1]
    hashes = {}

    def save(relative, value):
        payload = value if type(value) is bytes else canonical_json_bytes(value)
        if directory(root, "source output")[1] != owner:
            raise ValueError("Output directory identity changed")
        path = root.joinpath(*safe_parts(relative, "output file"))
        safe_mkdir_chain(path.parent)
        with path.open("xb") as stream:
            stream.write(payload)
        if read_regular(path, "source readback")[0] != payload:
            raise ValueError("Output readback differs")
        hashes[relative] = sha256(payload).hexdigest()

    save("request.json", request)
    save("options.json", options)
    save("resolved.json", resolved.as_mapping())
    views = []
    with source_validation_scope(fresh=True):
        plan, selection = compile_automatic_plan(profile.execution_binding(), resolved, **options)
        save("plan.json", plan.as_mapping())
        save("selection.json", selection)
        for name, source, engraving, mei in _documents(plan):
            prefix = "" if name == "full_score" else f"views/{name}/"
            save(prefix + "source.json", source)
            save(prefix + "engraving.json", engraving)
            save(prefix + "score.mei", mei)
            views.append(name)
    source = read_json(root / "source.json")
    midi = _write_midi(source, args.midi, save, root) if args.midi else None
    result = dict(status="SOURCE_AND_MEI", native_invocations=0, source_id=source["score_id"],
                  plan_id=plan.plan_id, views=views, midi=midi, sha256=hashes)
    write_json(root / "composition.json", result)
    _emit(dict(status=result["status"], output=str(root), views=views, midi=bool(midi)))
    return 0
