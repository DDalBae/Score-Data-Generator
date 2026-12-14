"""Local-time allocation using common Cell, tonal pitch and Score owners.

Each voice is planned in its own bars before creating shared event objects.
Render windows and views cannot change this plan or create another source.
"""
from fractions import Fraction
from hashlib import sha256
import random
from score_data_generator.contracts import canonical_sha256
from score_data_generator.core.music_types import Note, Relation, binary_durations
from score_data_generator.core.score import Score
from score_data_generator.core.temporal import (LocalBarAnchor, LocalEvent, LocalBar,
    LocalState, MetricalRegion, LocalTimeDomain, document_for)
from score_data_generator.core.wire import _wire_value
from .general_grammar import Cell, quarter_cell, tonal_pitch


def compose_local_time(request):
    from score_data_generator.notation.local_time import normalize
    from .general import _family
    if (set(request) != {"family", "seed", "split", "temporal_domain"} or request["family"] not in ("chamber_score", "piano_grand_staff")
            or type(request["seed"]) is not int or not 0 <= request["seed"] < 2**63
            or request["split"] not in {"train", "validation", "test"}):
        raise ValueError("LOCAL_TIME_REQUEST_FIELDS")
    selection = normalize(request["temporal_domain"])
    if selection['policy_id'] == 'metrical-free-metrical-v1':
        return compose_cadenza(request, selection)
    if request['family'] != 'chamber_score':
        raise ValueError('LOCAL_TIME_REQUEST_TOPOLOGY')
    identity = "localtime-" + canonical_sha256(request)[:24]
    parts, staves, voices = _family(request["family"])
    sync = tuple("sync_" + identity + "_" + str(n) for n in range(3))
    duration = _wire_value(Fraction, selection["span_duration"], "span_duration")
    regions = tuple(MetricalRegion("region_" + identity + "_" + str(n), sync[n], sync[n + 1], duration) for n in range(2))
    bars, states, events, relations = [], [], [], []
    for index, (part, staff, voice, spec) in enumerate(zip(parts, staves, voices, selection["parts"])):
        rng = random.Random(int.from_bytes(sha256(f'{request["seed"]}:music:{voice.voice_id}'.encode()).digest()[:8], "big"))
        number = 0
        fifths = 2 if part.instrument_id == "clarinet_bb" else 0
        center = (34, 32, 23)[index]
        for region in regions:
            tie_pitch, tie_event = None, None
            for local in range(spec["bars_per_span"]):
                number += 1
                bar_id = f"bar_{identity}_{part.part_id}_{number}"
                bar_duration = Fraction(*spec["meter"])
                bar = LocalBar(bar_id, part.part_id, number, region.region_id,
                    local * bar_duration, bar_duration, *spec["meter"], tuple(spec["groups"]))
                bars.append(bar)
                if number == 1:
                    states.append(LocalState("state_" + identity + "_" + staff.staff_id, LocalBarAnchor(bar_id, Fraction(0)),
                        staff.staff_id, "F" if index == 2 else "G", 4 if index == 2 else 2, fifths,
                        part.transposition_semitones, part.transposition_diatonic))
                cells = []
                for group, width in enumerate(spec["groups"]):
                    if index == 0 and local == 0 and group == 0 and selection["flat_tuplet_first_group"]:
                        cells.append(quarter_cell(8, (3, 2)))
                    else:
                        ds = binary_durations(Fraction(width, spec["meter"][1]))
                        cells.append(Cell(ds, beam=len(ds) > 1 and all(d.base >= 8 for d in ds)))
                onset, ordinal = Fraction(0), 0
                for cell_no, cell in enumerate(cells):
                    beam = f"beam_{identity}_{part.part_id}_{number}_{cell_no}" if cell.beam else None
                    ratio = cell.durations[0].tuplet_ratio
                    tuplet = f"tuplet_{identity}_{part.part_id}_{number}_{cell_no}" if ratio else None
                    members = []
                    for note_no, written in enumerate(cell.durations):
                        ordinal += 1
                        eid = f"ev_{identity}_{part.part_id}_{number}_{ordinal}"
                        # A real rest is planned away from the reserved q6
                        # attack and from either endpoint of the local-bar tie.
                        rest = local == 1 and cell_no == len(cells) - 1 and onset > 0
                        pitch = tie_pitch if local == 1 and onset == 0 else tonal_pitch(rng,
                            fifths=fifths, center=center, ordinal=ordinal, measure=number,
                            strong=written.effective >= Fraction(1, 4), contour=1 if index % 2 == 0 else -1)
                        notes = () if rest else (Note(eid, pitch, pitch.midi + part.transposition_semitones),)
                        event = LocalEvent(eid, eid, LocalBarAnchor(bar_id, onset), written.effective, written,
                            "rest" if rest else "note", notes, staff.staff_id, staff.staff_id, voice.voice_id, beam, tuplet)
                        events.append(event);members.append(eid)
                        if local == 1 and onset == 0:
                            relations.append(Relation(f"tie_{identity}_{part.part_id}_{region.region_id}", "tie",
                                (tie_event.event_id, eid), (tie_event.notes[0].note_id, eid), staff.staff_id, voice.voice_id))
                        if local == 0 and onset + written.effective == bar_duration:
                            tie_pitch, tie_event = pitch, event
                        onset += written.effective
                    if beam:
                        relations.append(Relation(beam, "beam", tuple(members), staff_id=staff.staff_id, voice_id=voice.voice_id,
                            beam_levels=tuple(d.beam_level for d in cell.durations)))
                    if tuplet:
                        relations.append(Relation(tuplet, "tuplet", tuple(members), staff_id=staff.staff_id, voice_id=voice.voice_id, ratio=ratio))
    domain = LocalTimeDomain(selection["policy_id"], regions, tuple(bars), sync, selection["quarter_bpm"])
    score = Score(identity, identity, "local-request-" + canonical_sha256(request), request["seed"], request["family"], request["split"],
        parts, staves, voices, (), tuple(events), tuple(states), tuple(relations), temporal_domain=domain)
    score.validate()
    return score, document_for(score)


def compose_cadenza(request, selection):
    """Allocate metric cells, one solo sequence and waits before any events."""
    from .general import _family
    from score_data_generator.core.temporal import FreeRegionAnchor, FreeEvent, FreeRegion, WaitUntilSync, CadenzaTimeDomain
    from score_data_generator.core.music_types import NotatedDuration
    piano = request['family'] == 'piano_grand_staff'
    if piano != (selection['solo_role'] == 'right_hand_melody'):
        raise ValueError('CADENZA_SOLO_TOPOLOGY')
    identity = 'localtime-' + canonical_sha256(request)[:24]
    parts, staves, voices = _family(request['family'])
    solo = voices[0] if piano else voices[1]
    sync = tuple(f'sync_{identity}_{i}' for i in range(4))
    width = Fraction(*selection['meter'])
    regions = (MetricalRegion(f'region_{identity}_0', sync[0], sync[1], 4*width),
        FreeRegion(f'region_{identity}_1', sync[1], sync[2], solo.voice_id),
        MetricalRegion(f'region_{identity}_2', sync[2], sync[3], 4*width))
    bars, states, events, relations = [], [], [], []
    for part in parts:
        for ri in (0,2):
            for i in range(4):
                number = i+1+(4 if ri==2 else 0)
                bars.append(LocalBar(f'bar_{identity}_{part.part_id}_{number}',part.part_id,number,
                    regions[ri].region_id,i*width,width,*selection['meter'],tuple(selection['groups'])))
    staff_by_id = {s.staff_id:s for s in staves};part_by_id = {p.part_id:p for p in parts}
    for staff in staves:
        part=part_by_id[staff.part_id];first=next(b for b in bars if b.part_id==part.part_id)
        bass=part.instrument_id=='cello' or piano and staff.number==2
        states.append(LocalState(f'state_{identity}_{staff.staff_id}',LocalBarAnchor(first.local_bar_id,Fraction(0)),
            staff.staff_id,'F' if bass else 'G',4 if bass else 2,2 if part.instrument_id=='clarinet_bb' else 0,
            part.transposition_semitones,part.transposition_diatonic))
    # Plans contain actual durations and rests before pitch/event allocation.
    plan=[]
    for vi, voice in enumerate(voices):
        staff=staff_by_id[voice.semantic_staff_id];part=part_by_id[staff.part_id]
        for bar in (b for b in bars if b.part_id==part.part_id):
            cell = Cell(binary_durations(width/2),beam=False)
            durations=cell.durations+cell.durations
            onset=Fraction(0)
            for i,d in enumerate(durations):
                rest=bar.local_number in (3,7) and i==len(durations)-1
                plan.append((voice,bar,LocalBarAnchor(bar.local_bar_id,onset),d,rest,None))
                onset+=d.effective
    free_rng=random.Random(request['seed'])
    count=free_rng.randrange(12,25)
    free_durations=[NotatedDuration(8 if i%4!=3 else 16) for i in range(count)]
    for i,d in enumerate(free_durations):
        beam=f'beam_{identity}_free_{i//4}' if i//4*4+4<=count else None
        plan.append((solo,None,FreeRegionAnchor(regions[1].region_id,i),d,i==5,beam))
    randoms={v.voice_id:random.Random(int.from_bytes(sha256(f'{request["seed"]}:music:{v.voice_id}'.encode()).digest()[:8],'big')) for v in voices}
    tie_origins={}
    for ordinal,(voice,bar,anchor,d,rest,beam) in enumerate(plan):
        staff=staff_by_id[voice.semantic_staff_id];part=part_by_id[staff.part_id];vi=voices.index(voice)
        center=(34,30,22)[vi] if piano else (34,32,23)[vi]
        pitch=tonal_pitch(randoms[voice.voice_id],fifths=2 if part.instrument_id=='clarinet_bb' else 0,
            center=center,ordinal=ordinal,measure=bar.local_number if bar else anchor.sequence_index+1,
            strong=d.effective>=Fraction(1,4),contour=1 if vi%2==0 else -1)
        tied=bar is not None and bar.local_number in (2,6) and anchor.onset==0
        if tied:pitch=tie_origins[voice.voice_id].notes[0].written_pitch
        eid=f'ev_{identity}_{voice.voice_id}_{ordinal}'
        notes=() if rest else (Note(eid,pitch,pitch.midi+part.transposition_semitones),)
        cls=LocalEvent if bar else FreeEvent
        events.append(cls(eid,eid,anchor,d.effective,d,'rest' if rest else 'note',notes,
            staff.staff_id,staff.staff_id,voice.voice_id,beam))
        if tied:
            first=tie_origins[voice.voice_id]
            relations.append(Relation(f'tie_{identity}_{voice.voice_id}_{bar.local_number}','tie',
                (first.event_id,eid),(first.notes[0].note_id,eid),staff.staff_id,voice.voice_id))
        if bar is not None and bar.local_number in (1,5) and anchor.onset+d.effective==bar.duration:
            tie_origins[voice.voice_id]=events[-1]
    # Standard slur endpoints retain the intervening real rest and timing.
    free=[e for e in events if isinstance(e,FreeEvent)]
    for beam in dict.fromkeys(e.beam_group_id for e in free if e.beam_group_id):
        members=[e for e in free if e.beam_group_id==beam]
        relations.append(Relation(beam,'beam',tuple(e.event_id for e in members),staff_id=solo.semantic_staff_id,
            voice_id=solo.voice_id,beam_levels=tuple(e.notated_duration.beam_level for e in members)))
    endpoints=(free[0],free[-1])
    relations.append(Relation(f'slur_{identity}_free','slur',tuple(e.event_id for e in endpoints),
        tuple(e.notes[0].note_id for e in endpoints),solo.semantic_staff_id,solo.voice_id))
    waits=tuple(WaitUntilSync(f'wait_{identity}_{v.voice_id}',regions[1].region_id,v.voice_id,v.semantic_staff_id,sync[2])
        for v in voices if v!=solo)
    domain=CadenzaTimeDomain(selection['policy_id'],regions,tuple(bars),sync,96,waits,
        selection['tempo_beat_unit'],selection['tempo_beat_dots'])
    score=Score(identity,identity,'local-request-'+canonical_sha256(request),request['seed'],request['family'],request['split'],
        parts,staves,voices,(),tuple(events),tuple(states),tuple(relations),temporal_domain=domain)
    score.validate()
    return score,document_for(score)
