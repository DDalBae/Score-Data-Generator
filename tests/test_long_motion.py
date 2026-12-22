"""Small musical witnesses for non-local latent-material realization."""
from copy import deepcopy
from fractions import Fraction

import pytest

from score_data_generator.dataset.tonal_grammar import _observed_return, _sampled_melody_receipt
from score_data_generator.notation.advanced_tonality import VOCABULARY
from score_data_generator.notation.long_motion import reserve_return
from score_data_generator.notation.musical_variety import FUNCTIONAL_POLICY
from score_data_generator.notation.tonal_grammar import melody_domains, melody_edge


def _phrase(mode='mixed'):
    value = dict(policy=dict(root_seed=29, difficulty='D3', policy_id=FUNCTIONAL_POLICY,
        sampling=dict(logical_family='grouped_piano', harmony_mode='auto', body_measures=16,
            primary_pages=2, seed_index=0, candidate_index=0, stream_offsets={'motive': 0},
            music_style='chromatic-instrumental-v1',
            variety=dict(selection_mode=mode, development=True, phrase_form='evolving'))),
        bars=[dict(voice_id='top', measure_index=11,
                   development=dict(material_voice='top', material_measure=2))],
        theory=dict(policy_id='advanced-contextual-tonal-grammar-v1', cadences=[]))
    rows = []
    for bar, grid in ((2, 8), (11, 16)):
        harmony = dict(harmony_id=str(bar), harmony_ref=str(bar), section_ref='theme',
            measure_index=bar, root_step='c', root_alter=0, degree=1, function='tonic',
            recipe=dict(kind='chord', quality='major', degrees=[]))
        for i in range(3):
            rows.append(dict(harmony=harmony, low=60, high=72, center=65, target=28,
                onset=Fraction(i, grid), duration=Fraction(1, grid),
                structural=i == 0, intentional_repetition=False))
    return rows, melody_domains(rows, value['theory']), value


@pytest.mark.parametrize('mode', ['context_weighted', 'free', 'mixed'])
@pytest.mark.parametrize('family', ['grouped_piano', 'wind_string_trio', 'string_quartet'])
def test_melody_path_binds_actual_distant_attacks(mode, family):
    rows, domains, value = _phrase(mode)
    if family != 'grouped_piano':
        # The later tonic is a different key. Preserve the interval pair,
        # not the original pitches, even with shortened attack spacing.
        pivot, step, alter = (('common_chord_pivot', 'g', 0) if family == 'string_quartet'
                              else ('chromatic_pivot', 'e', -1))
        value['policy']['sampling'].update(logical_family=family, advanced_harmony=dict(
            policy_id=VOCABULARY, development=True, modulation=pivot, modal_collection='none',
            productions=['applied_V7'], nonchords=[]))
        for row in rows[3:]:
            row['harmony'].update(root_step=step, root_alter=alter)
            row['high'] = 76
        domains = melody_domains(rows, value['theory'])
    prepared = deepcopy(rows)
    link = reserve_return(prepared, domains, value, 'top')
    assert (link['statement'], link['answer']) == (0, 3)
    assert all(link['steps'])
    assert melody_edge(domains[0][0], domains[1][0], prepared[0], prepared[1]) is None
    receipt = _sampled_melody_receipt(rows, domains, value, 'top', varied=True)
    assert link == receipt['material_return']
    assert all('material_step' not in r for r in rows)
    local = [dict(measure_index=row['harmony']['measure_index'], event_id=str(k), voice_id='top',
        onset=dict(numerator=row['onset'].numerator, denominator=row['onset'].denominator),
        notes=[dict(note_id=str(k), sounding_midi=domains[k][index][0])])
        for k, (row, index) in enumerate(zip(rows, receipt['path'], strict=True))]
    assert _observed_return(local, [], link)['time_scale'] == [1, 2]
    with pytest.raises(ValueError, match='FRESH_ATTACKS'):
        _observed_return(local, [dict(kind='tie', note_ids=['2', '3'])], link)
    local[4]['notes'][0]['sounding_midi'] += 1
    with pytest.raises(ValueError, match='SOUNDING_INTERVALS'):
        _observed_return(local, [], link)
    local[4]['notes'][0]['sounding_midi'] -= 1
    local[4]['onset']['denominator'] = 32
    with pytest.raises(ValueError, match='ONSET_RELATION'):
        _observed_return(local, [], link)


def test_eligible_reply_after_a_locally_impossible_window():
    rows, _, value = _phrase()
    value['policy']['sampling']['logical_family'] = 'string_quartet'
    rows.append(dict(rows[-1], onset=Fraction(3, 16)))
    for row in rows[3:5]:
        row['high'] = row['low']  # same pitch twice precludes the first window
    link = reserve_return(rows, melody_domains(rows, value['theory']), value, 'top')
    assert (link['statement'], link['answer']) == (0, 4)
    assert 'material_step' not in rows[4]
    assert [r['material_step'] for r in rows[5:]] == [link['direction'] * x for x in link['steps']]


def test_variation_of_a_variation_follows_only_earlier_same_voice_links():
    rows, domains, value = _phrase()
    value['bars'][0]['development']['material_measure'] = 9
    value['bars'].append(dict(voice_id='top', measure_index=9,
        development=dict(material_voice='top', material_measure=2)))
    link = reserve_return(deepcopy(rows), domains, value, 'top')
    assert (link['statement_bar'],link['answer_bar']) == (2,11)
    value['bars'][1]['development']['material_voice'] = 'inner'
    assert reserve_return(deepcopy(rows), domains, value, 'top') is None
    value['bars'][1]['development'].update(material_voice='top', material_measure=11)
    assert reserve_return(rows, domains, value, 'top') is None


def test_rhythmic_packet_and_melodic_return_can_share_a_phrase_not_a_measure():
    rows, domains, value = _phrase()
    value['bars'][0]['development'].update(material_measure=1, material_phrase_id='s')
    phrase = dict(phrase_id='s', voice_id='top',start_measure=1,end_measure=2)
    value['development'] = dict(phrases=[phrase])
    link = reserve_return(deepcopy(rows), domains, value, 'top')
    assert (link['statement_bar'],link['answer_bar']) == (2,11)
    phrase.update(voice_id='inner')
    assert reserve_return(deepcopy(rows), domains, value, 'top') is None
    phrase.update(voice_id='top', end_measure=1)
    assert reserve_return(rows, domains, value, 'top') is None


@pytest.mark.parametrize('issue', ['duration', 'pedal', 'distance', 'owner', 'repeat', 'frets', 'locked'])
def test_no_witness_from_unrelated_or_ineligible_material(issue):
    rows, domains, value = _phrase()
    if issue == 'duration':
        rows[4]['onset'] = Fraction(1, 32)
    if issue == 'pedal':
        rows[4]['nonchord'] = 'pedal'
    if issue == 'distance':
        value['bars'][0]['development']['material_measure'] = 10
    if issue == 'owner':
        value['bars'][0]['development']['material_voice'] = 'inner'
    if issue == 'repeat':
        value['policy']['sampling']['variety']['phrase_interaction'] = 'ostinato'
    if issue == 'frets':
        value['policy']['sampling']['logical_family'] = 'fretted_guitar'
    if issue == 'locked':
        value['policy']['sampling'].update(logical_family='wind_string_trio', harmony_mode='explicit')
    assert reserve_return(rows, domains, value, 'top') is None
    assert all('material_step' not in r for r in rows)
