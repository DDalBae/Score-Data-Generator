"""Plan weak passing and neighbor tones between two fixed structural attacks."""
from dataclasses import replace
from functools import lru_cache

from .authority_boundaries import tonal_at
from .selection_law import draw
from .tonal_grammar import scale_spell
from score_data_generator.contracts.composition_strategy import StrategyPlacement


def _written_steps_match(pitches, key, part, spelling_key):
    from .composition_strategy import spell_sounding_pitch
    degrees = [spell_sounding_pitch(pitch, spelling_key[0], part.transposition_semitones,
        mode=spelling_key[1], minor_policy=spelling_key[2])[1] + part.transposition_diatonic
        for pitch in pitches]
    for i in (0, 1):
        ascending = pitches[i+1] > pitches[i]
        if degrees[i+1]-degrees[i] != (1 if ascending else -1):
            return False
        if any(scale_spell(degrees[j], *key, ascending)[0] != pitches[j] for j in (i, i+1)):
            return False
    return True


@lru_cache(maxsize=128)
def _scale(fifths, mode, minor, ascending):
    return tuple(scale_spell(index, fifths, mode, minor, ascending)[0]
                 for index in range(70))


def step_candidates(before, after, key):
    """One ticket per distinct sounding middle pitch and musical function."""
    result = []
    for direction in (1, -1):
        scale = _scale(*key, direction > 0)
        if before not in scale:
            continue
        start = scale.index(before)
        middle = start + direction
        end = middle + direction
        if not 0 <= middle < len(scale):
            continue
        if before == after:
            # A melodic-minor neighbor must also be legal on its return.
            reverse = _scale(*key, direction < 0)
            if reverse[start] == after and reverse[middle] == scale[middle]:
                result.append(('neighbor', scale[middle]))
        elif 0 <= end < len(scale) and scale[end] == after:
            result.append(('passing', scale[middle]))
    return tuple(result)


def decorate_episodes(plan, episodes, placement_domain):
    """Choose the surface while building the plan, before any Score event exists."""
    if plan.selection.surface_policy != 'tonal_steps':
        return episodes
    from .strategy_meter import metrics
    metric = metrics(plan, plan.sections[-1].end_measure)
    slots = {(s.voice_id, s.measure_index, s.onset): s for s in plan.rhythm_slots}
    lines = {line.voice_id: line for line in plan.lines}
    parts = {p.part_id: p for p in plan.topology.parts}
    voice_parts = {v.voice_id: parts[v.part_id] for v in plan.topology.voices}
    targets = {target.section_id: target for target in plan.section_targets}
    result = []
    for episode in episodes:
        if (episode.relation != 'independent' or len(episode.members) < 3 or
                episode.voice_id in plan.chord_voices and targets[episode.section_id].vertical_mode == 'chord'):
            result.append(episode)
            continue
        members = list(episode.members)
        voice = episode.voice_id
        line = lines[voice]
        last_resolution = -1
        for i in range(1, len(members)-1):
            left, middle, right = members[i-1:i+2]
            bar = middle.measure_index
            if i-1 < last_resolution or bar != left.measure_index or bar != right.measure_index:
                continue
            a, b, c = (slots[voice, bar, member.onset] for member in (left, middle, right))
            if a.onset+a.duration != b.onset or b.onset+b.duration != c.onset:
                continue
            if any(b.onset == start for start, _ in metric[bar-1].group_intervals):
                continue
            def backbone(j):
                domain = placement_domain(plan, StrategyPlacement('', '', voice, bar, members[j].onset, 0))
                return domain[episode.anchor_rank+episode.rank_offsets[j]]
            before, after = backbone(i-1), backbone(i+1)
            field = next((f.pitch_classes for f in plan.fields if f.start_measure <= bar <= f.end_measure), ())
            interval = next((h for h in plan.harmonic_intervals or ()
                if h.measure_index == bar and h.onset <= b.onset < h.onset+h.duration), None)
            harmony = interval.pitch_classes if interval else ()
            part = voice_parts[voice]
            key = tonal_at(plan.selection, plan.concert_fifths, bar)
            written_key = key[0] - (7*part.transposition_semitones-12*part.transposition_diatonic)
            spelling_key = (written_key, key[1], 'harmonic' if interval and interval.mode == 'minor'
                and (interval.degree in (5,7) or interval.minor_policy != 'natural') else key[2])
            window = next(w for w in plan.windows if w.voice_id == voice and w.start_measure <= bar <= w.end_measure)
            available = [(kind, pitch) for kind, pitch in step_candidates(before, after, key)
                if line.sounding_min <= pitch <= line.sounding_max and abs(pitch-window.center) <= 12
                and (line.allowed_pitches is None or pitch in line.allowed_pitches)
                and pitch % 12 not in field and pitch % 12 not in harmony
                and _written_steps_match((before, pitch, after), key, part, spelling_key)]
            if not available:
                continue
            address = ['weak_phrase_tone', plan.component_seed, voice, bar, str(b.onset)]
            kinds = tuple(dict.fromkeys(kind for kind, _ in available))
            kind = draw(episode.selection_law, address+['function'], ('structural', *kinds))
            if kind != 'structural':
                pitch = draw(episode.selection_law, address+[kind], tuple(p for k, p in available if k == kind))
                members[i] = replace(middle, surface_kind=kind, surface_pitch=pitch)
                last_resolution = i+1
        result.append(replace(episode, members=tuple(members)))
    return tuple(result)
