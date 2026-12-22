"""Conditional organization and harmonic hand-offs use the declared choice law."""
from itertools import product

import pytest

from score_data_generator.notation.authority_boundaries import _episode_pick, _functional_route
from score_data_generator.notation.instrumental_strategy import sample_organization
from score_data_generator.notation.tonal_grammar import TRANSITIONS
from score_data_generator.planning.strategy_request import resolve_request


def test_free_boundary_is_insensitive_to_voice_preference_cost():
    for seed in range(24):
        def choose(costs):
            return _episode_pick('free', seed, 's1', 'entry', values=(1, 6), costs=costs)
        assert choose([0, 20]) == choose([20, 0]) == choose(None)


def test_independent_entry_and_exit_respect_both_tendency_tones():
    choices = dict(selection_mode='free', development_scope='independent')
    goals = set()
    for n, seed in product(range(2, 7), range(32)):
        steps = _functional_route(choices, seed, 's2', n, incoming=True,
                                  outgoing=True, previous=None)
        assert len(steps) == n
        assert steps[0] in (1, 6) and steps[-1] in (5, 7)
        assert all(b in TRANSITIONS[a] for a, b in zip(steps, steps[1:]))
        goals.add((steps[0], steps[-1]))
    assert goals == set(product((1, 6), (5, 7)))


def test_auto_sequence_has_more_than_a_small_bank_and_audible_lead_harmony():
    paths = {tuple(sample_organization(['test', seed], 16, 'mixed', seed, lead_sheet=True))
             for seed in range(48)}
    assert len(paths) > 20
    assert all(p[0] != p[1] and 'functional' in p[:2] for p in paths)


def test_organization_stream_is_decorrelated_without_using_presentation():
    def request(family, seed, **options):
        return resolve_request(dict(policy_id='shared-music-request', root_seed=seed,
            family=family, body_measures=12, difficulty='D3', **options))
    def strategy(result):
        return next(c['selected'] for c in result.choices if c['field']=='composition_strategy')
    pairs = [(strategy(request('grouped_piano', seed)), strategy(request('string_quartet', seed)))
             for seed in range(12)]
    assert any(a != b for a, b in pairs)
    assert request('grouped_piano', 9).request == request(
        'grouped_piano', 9, presentation={'labels':'none'}, presentation_seed=43).request
    with pytest.raises(ValueError, match='MUSIC_DEVELOPMENT_SCOPE'):
        request('grouped_piano', 1, development_scope=True)
