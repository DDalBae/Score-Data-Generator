"""Public exact-primary-page planning CLI; all native work stays in run."""
import argparse
from pathlib import Path


def main(argv):
    from .general import _repository, _new_output, _protected, _emit
    parser = argparse.ArgumentParser(prog='score-data-generator plan-pages')
    _repository(parser)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--source-plan', type=Path, help='fixed_music_reflow of an immutable musical plan')
    mode.add_argument('--family', help='compose_to_pages: one of the capability-routing logical families')
    parser.add_argument('--pages', type=int, required=True, help='Exact PRIMARY pages; siblings are separate')
    parser.add_argument('--root-seed', type=int)
    parser.add_argument('--difficulty')
    parser.add_argument('--body-measures', type=int)
    parser.add_argument('--seed-index', type=int)
    parser.add_argument('--candidate-index', type=int)
    parser.add_argument('--music-style', choices=('tonal-instrumental-v1', 'guitar-pop-v1',
        'chromatic-instrumental-v1','strict-four-part-v1','modal-extended-v1'))
    parser.add_argument('--advanced-harmony',type=Path,help='Explicit advanced-functional-vocabulary-v1 JSON')
    parser.add_argument('--development-policy', choices=('purpose-driven-development-v1',))
    parser.add_argument('--concert-fifths', type=int)
    parser.add_argument('--mode', choices=('major', 'minor'))
    parser.add_argument('--minor-policy', choices=('natural', 'harmonic', 'melodic'))
    parser.add_argument('--meter', choices=('3/4', '4/4', '6/8'))
    parser.add_argument('--all-parts', action='store_true')
    parser.add_argument('--sibling-pages', type=Path, help='JSON object keyed by actual view ID')
    parser.add_argument('--candidates', type=Path, help='Optional frozen document candidates keyed by view ID')
    parser.add_argument('--capture', type=Path, help='Existing capture request JSON, unchanged schema')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    from score_data_generator.resources.profile import load_profile
    from score_data_generator.filesystem.records import read_json, write_json, safe_mkdir_chain
    from score_data_generator.planning.factory import FactoryPlan
    from score_data_generator.planning.page_target import compose_to_pages, fixed_music_reflow
    profile = load_profile(args.repository_root)
    common = {key: read_json(value) if value is not None else None
        for key, value in (('sibling_pages', args.sibling_pages), ('candidates', args.candidates))}
    if args.source_plan is not None:
        if (any(v is not None for v in (args.root_seed, args.body_measures, args.difficulty,
                args.seed_index, args.candidate_index, args.capture, args.music_style,
                args.concert_fifths, args.mode, args.minor_policy, args.meter,args.development_policy,args.advanced_harmony)) or args.all_parts):
            parser.error('fixed_music_reflow cannot alter music, views or capture')
        source = FactoryPlan.load(args.source_plan)
        if source.content['resource_binding'] != profile.execution_binding():
            raise ValueError('PAGE_TARGET_RESOURCE_BINDING')
        plan = fixed_music_reflow(source, args.pages, **common)
        mode_name = 'fixed_music_reflow'
    else:
        if args.root_seed is None:
            parser.error('compose_to_pages requires --root-seed')
        plan = compose_to_pages(profile.execution_binding(), args.family, args.pages,
            root_seed=args.root_seed, difficulty=args.difficulty or 'D3', body_measures=args.body_measures,
            seed_index=args.seed_index if args.seed_index is not None else 0,
            candidate_index=args.candidate_index if args.candidate_index is not None else 0, all_parts=args.all_parts,
            music_style=args.music_style, concert_fifths=args.concert_fifths if args.concert_fifths is not None else 0,
            mode=args.mode or 'major', minor_policy=args.minor_policy or 'natural',development_policy=args.development_policy,
            advanced_harmony=read_json(args.advanced_harmony) if args.advanced_harmony else None,
            meter=[int(n) for n in args.meter.split('/')] if args.meter else None,
            capture=read_json(args.capture) if args.capture else None, **common)
        mode_name = 'compose_to_pages'
    protected = [p.absolute() for p in (args.source_plan, args.sibling_pages, args.candidates, args.capture,args.advanced_harmony) if p is not None]
    destination = _new_output(args.output, (*_protected(profile.repository), *protected))
    safe_mkdir_chain(destination.parent)
    write_json(destination, plan.as_mapping())
    _emit({'plan_id': plan.plan_id, 'mode': mode_name, 'requested_primary_pages': args.pages,
        'planned_primary_pages': plan.parents[0]['page_count'], 'output': str(destination),
        'projected_counts': plan.content['projected_counts'], 'native_invocations': 0,
        'actual_page_qualification': 'NOT_RUN'})
    return 0
