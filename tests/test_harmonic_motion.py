"""The live public route, the independent musical axes and locked inputs."""
from score_data_generator.planning.strategy_request import resolve_request
from score_data_generator.notation import rule_music, role_motion


def resolved(seed, family='grouped_piano', **kwargs):
    row = resolve_request(dict(policy_id='shared-music-request', root_seed=seed,
        family=family, body_measures=12, difficulty='D3', **kwargs))
    return row.request['families'][0]['music']


def test_two_destinations_do_not_imply_an_exposition():
    music = resolved(0, composition_strategy='functional', selection_mode='free',
                     phrase_form='evolving', advanced_harmony=None)
    p = rule_music.normalize(music['score_variation'], root_seed=0, canonical=False)
    starts = set()
    for seed in range(96):
        route = role_motion.purposes(dict(p, root_seed=seed), 8)
        if len(route)==2:
            starts.add(route[0])
            if route[0]!='exposition':
                assert route[1] in ('closure','contrast')
    assert starts == {'transition','exposition','development','introduction'}


def test_independent_signature_and_metre_ignore_presentation():
    constraints = dict(composition_strategy='line_first', development_scope='independent')
    pairs = set()
    for seed in range(8):
        a,b = [resolved(seed, family, **constraints)
               for family in ('wind_string_trio','string_quartet')]
        c = resolved(seed, 'wind_string_trio', presentation_seed=812, **constraints)
        assert a == c
        pairs.add((a['meters']==b['meters'], a['concert_fifths']==b['concert_fifths']))
    assert (False, False) in pairs
    fixed = resolved(3, 'string_quartet', meter=[7,8], beat_groups=[3,2,2],
                     concert_fifths=-2, **constraints)
    assert fixed['meters']==[[7,8]] and fixed['concert_fifths']==[-2]
    assert fixed['composition_strategy']['beat_groups']==[3,2,2]


def test_pivot_and_staying_in_key_are_both_reachable_without_changing_locks():
    fixed = dict(composition_strategy='functional', phrase_form='evolving',
                 concert_fifths=0, mode='major', selection_mode='mixed')
    kinds = set()
    for seed in range(48):
        plan = resolved(seed, **fixed)['score_variation']
        kinds.add((plan.get('advanced_harmony') or {}).get('modulation'))
    assert {None, 'none', 'common_chord_pivot', 'chromatic_pivot'} <= kinds
    assert resolved(2, advanced_harmony=None, **fixed)['score_variation'].get('advanced_harmony') is None


def test_internal_resolution_is_not_the_phrase_destination():
    from score_data_generator.notation.music_development import section_arrival
    theory = dict(intervals=[dict(section_ref='a', harmony_ref=h) for h in ('h1','h2','h3')],
                  cadences=[dict(kind='IAC', section_ref='a', to_harmony='h2')])
    assert section_arrival(theory,'a') is None
    theory['cadences'].append(dict(kind='HC', section_ref='a', to_harmony='h3'))
    assert section_arrival(theory,'a') == 'HC'


def test_small_packets_cannot_churn_both_voicing_proofs_within_one_operation():
    from score_data_generator.dataset.validation_session import (
        ValidationSession, operation_computation_result, source_validation_scope)
    session = ValidationSession(max_entries=8, max_bytes=65536)
    def evaluate(owner, note):
        return operation_computation_result(owner, 'trial', dict(note=note),
                                            lambda: [owner,note])
    graphs=('producer_constrained_voicing_graph','reader_constrained_voicing_graph',
            'dataset.tonal_grammar.melody_path','producer.tonal_melody.path')
    with source_validation_scope(session):
        for g in graphs:
            assert evaluate(g,72) == ([g,72],False)
        for n in range(64):
            evaluate('notation.reference_packet',n)
        for g in graphs:
            assert evaluate(g,72) == ([g,72],True)
            assert evaluate(g,73) == ([g,73],False)
        assert len(session.entries)<=8 and session.retained_bytes<=65536
    with source_validation_scope(fresh=True):
        assert evaluate(graphs[1],72)==([graphs[1],72],False)
