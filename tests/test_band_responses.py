"""Section references and response attacks in the public full-kit line plan."""
from fractions import Fraction

import pytest

from score_data_generator.notation.rhythm_section import (
    PHRASE_POLICY, RhythmSectionPolicy, beat_cells, band_line_materials, phrase_section,
)


@pytest.mark.parametrize('groove,ticks', [('straight_backbeat', 8), ('compound_backbeat', 6)])
@pytest.mark.parametrize('density', ['sparse', 'medium', 'dense'])
def test_fullkit_response_preserves_anchors_and_metric_time(groove, ticks, density):
    signatures = {role: set() for role in ('guitar', 'bass', 'kit_lower')}
    for seed in range(12):
        policy = RhythmSectionPolicy(PHRASE_POLICY, groove, 4, True, 'auto', seed, 8, 'line_first')
        assert len(band_line_materials(policy, density)) == 8
        for bar in range(1, 9):
            for role in signatures:
                rows = beat_cells(policy, density, role, bar)
                pos = Fraction()
                attacks = set()
                for start, duration, rest, hits, link in rows:
                    assert start == pos
                    pos += duration
                    if not rest:
                        attacks.add(start*8)
                        assert duration*8 in (1, 2, 3, 4)
                        assert bool(hits) == (role == 'kit_lower')
                assert pos == Fraction(ticks, 8)
                if phrase_section(policy, bar) == 'break':
                    assert not attacks
                    continue
                if role != 'guitar':
                    assert {0, ticks//2} <= attacks
                if role == 'bass' and density != 'sparse':
                    assert rows[-1][0]*8 == ticks-1 and rows[-1][-1]
                signatures[role].add(tuple(sorted(attacks)))
    assert len(signatures['guitar']) >= 3
    if density != 'sparse':
        assert min(map(len, signatures.values())) >= 3


def test_named_band_form_does_not_resample_an_explicit_groove():
    fixed = RhythmSectionPolicy(PHRASE_POLICY, 'straight_backbeat', 4, True, 'binary', 73, 8)
    with_line = RhythmSectionPolicy(PHRASE_POLICY, 'straight_backbeat', 4, True, 'binary', 73, 8, 'line_first')
    for role in ('guitar', 'bass', 'kit_lower', 'kit_upper'):
        for bar in range(1, 9):
            assert beat_cells(fixed, 'medium', role, bar) == beat_cells(with_line, 'medium', role, bar)


@pytest.mark.parametrize('meter', [[4,4],[6,8]])
@pytest.mark.parametrize('grades,limit', [(('D2','D3'),4),(('D4','D5'),6)])
def test_shared_grid_changes_line_domain_without_reseeding_the_section(meter, grades, limit):
    from score_data_generator.planning.automatic_music import resolve_request
    from score_data_generator.notation.rhythm_section import normalize_rhythm_section
    def resolve(g):
        resolved = resolve_request(dict(family='mixed_ensemble', preset='rock_pop_fullkit',
            composition_strategy='line_first', meter=meter, body_measures=8, expression=True,
            difficulty=g, root_seed=17, all_parts=False))
        music = resolved.request['families'][0]['music']
        return music['densities'][0], normalize_rhythm_section(music['rhythm_section'])
    density, quiet = resolve(grades[0])
    other, active = resolve(grades[1])
    assert density == other
    assert quiet['form_seed'] == active['form_seed'] == 17
    assert quiet['phrase_activity'] == 'reduced' and 'phrase_activity' not in active
    assert active['bass_connecting_notes'] and not quiet['bass_connecting_notes']
    reduced = RhythmSectionPolicy(**quiet)
    base = RhythmSectionPolicy(**active)
    lines = band_line_materials(reduced,density)
    assert all(sum(a.rank_offset is not None for a in atoms) <= limit for _,atoms in lines)
    assert set(who for who,_ in lines)=={'piano','voice_soprano'}
    assert any(beat_cells(reduced,density,role,m)!=beat_cells(base,density,role,m)
               for role in ('guitar','kit_lower') for m in range(1,9))
    with pytest.raises(ValueError, match='BAND_PHRASE_ACTIVITY'):
        normalize_rhythm_section(dict(quiet,phrase_activity='unknown'))
