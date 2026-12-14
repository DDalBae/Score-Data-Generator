"""Optional grouped bar metrics for the explicit procedural strategy.

The common meter owner validates values and Fraction time. The existing actual
section/reference graph supplies context; it is not a second grammar authority.
"""
from copy import deepcopy
from .meter_timeline import CONTEXT_POLICY, GROUPS, normalize_timeline, metric_context
from .rule_sampling import choose
from score_data_generator.contracts.meter_timeline import GroupedMeterChange, GroupedMeterTimelinePolicy
from score_data_generator.contracts.composition_strategy import plan_mapping


def normalize_selection(value):
    result = deepcopy(value)
    if 'meter_timeline' in result and 'meter_timeline_auto' in result:
        raise ValueError('PROCEDURAL_METER_DUAL_AUTHORITY')
    if result.get('meter_timeline') == 'auto':
        result.pop('meter_timeline')
        result['meter_timeline_auto'] = True
    if 'meter_timeline_auto' in result and result['meter_timeline_auto'] is not True:
        raise ValueError('PROCEDURAL_METER_AUTO_SELECTION')
    if 'meter_timeline' in result:
        timeline = result['meter_timeline']
        if type(timeline) is not dict or timeline.get('policy_id') != CONTEXT_POLICY:
            raise ValueError('PROCEDURAL_METER_TIMELINE_POLICY')
        result['meter_timeline'] = normalize_timeline(timeline)
    return result


def section_form(seed, sections, lines, materials=None):
    """Exact view of the actual graph already planned by the common strategy."""
    if materials:
        # The metric owner consumes resolved material values. Earlier slices
        # and ordered transforms remain authoritative in the typed material
        # graph; the older form wire need not pretend it supports those slices.
        by_section = {m.section_id: m for m in materials}
        rows = []
        for section in sections:
            material = by_section[section.section_id]
            rows.append(dict(section_id=section.section_id, start_measure=section.start_measure,
                measure_count=section.end_measure-section.start_measure+1, function=section.function,
                voices=[dict(voice_id=line.voice_id,
                    motive_ref=dict(kind='motive',ref=material.material_id),
                    operations=[],repeat_policy='repeat-and-cut',silent_measures=[]) for line in lines],
                cadence=dict(kind='open',harmony_refs=[])))
        return dict(policy_id='sectional-form-plan-v2',variation_seed=seed%16,
            motives={m.material_id:[a.rank_offset for a in m.atoms if a.rank_offset is not None]
                for m in materials},sections=rows)
    rows = []
    for section in sections:
        operation = {'kind': section.transformation}
        if section.transformation == 'inversion': operation['axis'] = 0
        if section.transformation == 'rotate': operation['index'] = 1
        rows.append(dict(section_id=section.section_id, start_measure=section.start_measure,
            measure_count=section.end_measure-section.start_measure+1, function=section.function,
            voices=[dict(voice_id=line.voice_id,
                motive_ref=dict(kind='section' if section.reference is not None else 'motive',
                    ref=sections[section.reference].section_id if section.reference is not None else 'motive_'+str(i)),
                operations=[deepcopy(operation)], repeat_policy='repeat-and-cut', silent_measures=[])
                for i,line in enumerate(lines)], cadence=dict(kind='open',harmony_refs=[])))
    return dict(policy_id='sectional-form-plan-v2', variation_seed=seed%16,
        motives={'motive_'+str(i):list(line.material) for i,line in enumerate(lines)}, sections=rows)


def typed_timeline(value):
    if value is None: return None
    return GroupedMeterTimelinePolicy(value['policy_id'], tuple(GroupedMeterChange(
        c['measure_index'],tuple(c['meter']),tuple(c['beat_groups'])) for c in value['changes']))


def resolve_timeline(selection, seed, sections, lines, count, meter):
    if 'meter_timeline' not in selection and 'meter_timeline_auto' not in selection:
        return None
    timeline = selection.get('meter_timeline')
    if selection.get('meter_timeline_auto'):
        address = [selection['policy_id'],seed,'section_meter']
        start = choose([*address,'section'], tuple(s.start_measure for s in sections[1:]))
        # One numeric change at an actual section start, before any events.
        domain = tuple((m,g) for m,groups in GROUPS.items() if tuple(m)!=tuple(meter) for g in groups)
        changed_meter, groups = choose([*address,'value'],domain)
        timeline = dict(policy_id=CONTEXT_POLICY, changes=[dict(measure_index=start,
            meter=list(changed_meter),beat_groups=list(groups))])
    timeline = normalize_timeline(timeline, initial_meter=meter,
        initial_groups=selection['beat_groups'], measure_count=count,
        section_form=section_form(seed,sections,lines))
    return typed_timeline(timeline)


def metrics(plan, count):
    if count != plan.sections[-1].end_measure:
        raise ValueError('PROCEDURAL_METRIC_SOURCE_LENGTH')
    timeline = plan_mapping(plan.meter_timeline) if plan.meter_timeline is not None else dict(
        policy_id=CONTEXT_POLICY,changes=[])
    return metric_context(timeline, (plan.meter_count,plan.meter_unit),
        plan.selection.beat_groups, count,
        section_form=section_form(plan.component_seed,plan.sections,plan.lines,getattr(plan,'materials',None)))
