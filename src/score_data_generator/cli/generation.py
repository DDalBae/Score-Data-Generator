"""JSON-configured product planning; no pilot defaults or native imports."""
import argparse
from pathlib import Path


def _fill_template(request):
    """Resolve omitted random inputs before validating an explicit plan.

    Only the opt-in CLI template path may fill these fields. The batch schema
    and the on-disk plan still require concrete, validated integers.
    """
    from copy import deepcopy
    from secrets import randbits

    if (type(request) is not dict or request.get("schema_version") != "sdg_generation_request"
            or type(request.get("families")) is not list):
        raise ValueError("Expected an sdg_generation_request template")
    result = deepcopy(request)

    def supply(obj, name, bits):
        if name not in obj:
            obj[name] = randbits(bits)

    supply(result, "root_seed", 63)
    for family in result["families"]:
        if type(family) is not dict or type(family.get("music")) is not dict:
            raise ValueError("Expected family music in the template")
        music = family["music"]
        variation = music.get("score_variation")
        if type(variation) is dict and variation.get("policy_id") == "controlled-score-variation-v1":
            supply(variation, "variation_seed", 16)
            supply(variation, "register_seed", 16)
        grammar = music.get("grammar")
        phrase = grammar.get("phrase_variation") if type(grammar) is dict else None
        if type(phrase) is dict and phrase.get("policy_id") == "phrase-variation-v1":
            supply(phrase, "variation_seed", 32)
        percussion = music.get("percussion")
        pattern = percussion.get("phrase_distribution") if type(percussion) is dict else None
        if type(pattern) is dict and pattern.get("policy_id") == "role-aware-phrase-distribution-v1":
            supply(pattern, "variation_seed", 4)
    return result


def plan_request(argv):
    from score_data_generator.cli.general import _repository, _new_output, _protected, _emit
    parser = argparse.ArgumentParser(prog="score-data-generator plan --request", description=(
        "Compile a current GenerationRequest into a bounded plan, without rendering. "
        "JSON config specifies family counts, music constraints, fonts, zero/explicit/balanced capture, "
        "split and execution budgets. No model/OCR/training. Other pilot options are rejected."))
    _repository(parser)
    parser.add_argument("--request", type=Path, required=True, help="sdg_generation_request JSON")
    parser.add_argument("--example-template", action="store_true",
        help="draw omitted random inputs in an explicit generation template locally")
    parser.add_argument("--output", type=Path, help="new immutable plan path; default stdout")
    args = parser.parse_args(argv)
    from score_data_generator.filesystem.records import read_json, safe_mkdir_chain, write_json
    from score_data_generator.resources.profile import load_profile
    from score_data_generator.planning.generation_plan import compile_generation_plan, parent_chunks
    profile = load_profile(args.repository_root)
    raw = read_json(args.request)
    if args.example_template:
        raw = _fill_template(raw)
    from score_data_generator.planning.diverse_batch import SCHEMA, MusicBatchPlan
    if raw.get('schema_version') == SCHEMA:
        plan = MusicBatchPlan.compile(profile.execution_binding(), raw)
        if args.output is not None:
            destination = _new_output(args.output, _protected(profile.repository))
            safe_mkdir_chain(destination.parent); write_json(destination, plan.as_mapping())
        _emit(plan.as_mapping() if args.output is None else plan.explain())
        return 0
    plan = compile_generation_plan(profile.execution_binding(), raw)
    plan.validate()
    if args.output is None:
        _emit(plan.as_mapping())
    else:
        destination = _new_output(args.output, _protected(profile.repository))
        safe_mkdir_chain(destination.parent)
        write_json(destination, plan.as_mapping())
        _emit({"plan_id": plan.plan_id, "generation_request_id": plan.content["generation_request_id"],
            "output": str(destination), "projected_counts": plan.content["projected_counts"],
            "metadata_chunks": sum(1 for _ in parent_chunks(plan)), "native_invocations": 0})
    return 0


def support(argv):
    from score_data_generator.cli.general import _emit
    parser = argparse.ArgumentParser(prog="score-data-generator support", description="Live bounded generator owners plus optional recorded accepted coverage; no native execution.")
    parser.add_argument("--work-root", type=Path, help="optional existing run whose observations are joined")
    parser.add_argument("--request", type=Path, help="public raw request for pure selection explanation")
    parser.add_argument("--capability-route", type=Path, help="explicit capability-routing-v2 JSON; no music or native generation")
    parser.add_argument("--explain", action="store_true", help="explain normalized selections and dependencies without generation")
    parser.add_argument("--output", type=Path, help="new explanation path; default stdout")
    args = parser.parse_args(argv)
    if args.capability_route is not None:
        if args.request is not None or args.explain or args.output is not None or args.work_root is not None:
            parser.error("--capability-route is an independent pure query")
        from score_data_generator.filesystem.records import read_json
        from score_data_generator.notation.capability_routing import explain
        _emit(explain(read_json(args.capability_route)))
        return 0
    if args.explain or args.request is not None or args.output is not None:
        if not args.explain or args.request is None or args.work_root is not None:
            parser.error("--request and --explain must be selected together without --work-root")
        from score_data_generator.filesystem.records import read_json, write_json, safe_mkdir_chain
        from score_data_generator.planning.music_explain import explain_request
        raw = read_json(args.request)
        from score_data_generator.planning.diverse_batch import SCHEMA, MusicBatchPlan
        explanation = MusicBatchPlan.compile({},raw).explain() if raw.get('schema_version') == SCHEMA else explain_request(raw)
        if args.output is not None:
            from score_data_generator.cli.general import _new_output, _protected
            destination = _new_output(args.output, _protected(Path.cwd()))
            safe_mkdir_chain(destination.parent)
            write_json(destination, explanation)
        _emit(explanation)
        return 0 if explanation["status"] != "REJECTED" else 2
    from score_data_generator.planning.product_support import support_report
    from score_data_generator.operations.run_records import run_observations
    result, options = run_observations(args.work_root) if args.work_root else (None, {})
    _emit(support_report(result, **options))
    return 0
