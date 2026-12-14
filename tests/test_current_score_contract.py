"""Current musical feature profiles share one wire; old wires never fallback."""
import pytest

from score_data_generator.composition.general import compose_general
from score_data_generator.contracts.score_schema import SCHEMA, REVISION, score_profile
from score_data_generator.core.score import Score


@pytest.mark.parametrize('family', ['piano_grand_staff', 'chamber_score', 'vocal_solo', 'percussion_single_line', 'drumset', 'ensemble_score_bounded', 'choir_satb_open'])
def test_current_music_profile_roundtrip(family):
    from score_data_generator.composition.intent import build_intent
    from score_data_generator.composition.percussion import build_percussion_intent
    from score_data_generator.composition.grouped import build_grouped_intent
    builder = (build_percussion_intent if family in {'percussion_single_line','drumset'} else
        build_grouped_intent if family in {'ensemble_score_bounded','choir_satb_open'} else build_intent)
    score, _ = compose_general({'family':family, 'seed':1729,
        'score_id':'current_'+family,'input_plan_id':'current_contract',
        'split':'train','complexity':'medium','page_count':1,'engraving_seed':17,
        'intent':builder(family)})
    graph=score.as_mapping()
    assert graph['schema_version']==SCHEMA and graph['contract_revision']==REVISION
    assert score_profile(graph)==score.profile.value
    assert Score.from_mapping(graph)==score


@pytest.mark.parametrize('schema', ['unknown', '', None, 1, {}])
def test_unknown_wire_rejected_before_payload_interpretation(schema):
    with pytest.raises(ValueError, match='UNSUPPORTED_CURRENT_SCORE_CONTRACT'):
        Score.from_mapping({'schema_version': schema})


@pytest.mark.parametrize('patch', [
    {'contract_revision':True}, {'contract_revision':0},
    {'feature_profile':'legacy'}, {'feature_profile':None},
])
def test_current_contract_metadata_is_not_coerced(patch):
    graph={'schema_version':SCHEMA,'contract_revision':REVISION,'feature_profile':'polyphonic'}
    graph.update(patch)
    with pytest.raises(ValueError):Score.from_mapping(graph)
