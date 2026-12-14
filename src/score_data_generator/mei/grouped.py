"""Typed topology and musical-time controls; never inferred event anchors."""
from decimal import Decimal, localcontext

from score_data_generator.core.notation import active_state


def time_stamp(anchor, score):
    state = active_state(score, anchor.staff_id, anchor.measure_index, anchor.onset)
    value = anchor.onset * state.meter_unit + 1
    denominator = value.denominator
    for prime in (2, 5):
        while denominator % prime == 0:
            denominator //= prime
    if denominator != 1:
        from score_data_generator.notation.document_presentation import curve_selected
        if not curve_selected(score):raise ValueError("UNSUPPORTED_NONTERMINATING_MUSICAL_TIMESTAMP")
        with localcontext() as context:
            context.prec=40
            exact=Decimal(value.numerator)/Decimal(value.denominator)
            rendered=exact.quantize(Decimal('0.000000000001'))
            if abs(rendered-exact)>Decimal('0.000000001'):raise ValueError('TEMPO_CURVE_NATIVE_TIMESTAMP_TOLERANCE')
            return format(rendered,'f')
    return format(Decimal(value.numerator) / Decimal(value.denominator), "f")


def score_groups(definition, score, node, staff_definition, engraving=None):
    from score_data_generator.core.compact_satb import typed_display_staves, typed_display_groups
    page = (engraving.layout.page_layout if engraving is not None and engraving.layout is not None else None)
    label_policy = page.part_label_display if page is not None else None
    groups = {g.group_id: g for g in typed_display_groups(score, part_label_display=label_policy)}
    staves = {s.staff_id: s for s in typed_display_staves(score)}
    policy = (engraving.layout.page_layout.part_labels if engraving is not None
        and engraving.layout is not None and engraving.layout.page_layout is not None else None)
    if policy is not None:
        from score_data_generator.notation.part_labels import resolve_part_labels
        display_by_group = {row["group_id"]: row for row in resolve_part_labels(policy, score).values()}
    else:
        display_by_group = {}
    def emit(parent, group):
        current = node(parent, "staffGrp", group.group_id,
            {"bar.thru": str(group.bar_thru).lower()})
        node(current, "grpSym", group.group_id + "_symbol", {"symbol": group.symbol, "type": group.group_id})
        display = display_by_group.get(group.group_id)
        label = display["label"] if display is not None else group.label
        abbreviation = display["abbreviation"] if display is not None else group.abbreviation
        visibility = label_policy
        if group.child_group_ids:visibility=None
        if visibility is not None:
            from score_data_generator.notation.document_presentation import label_text
            identity={"label":label,"abbreviation":abbreviation}
            label=label_text(identity,visibility.first_system)
            abbreviation=label_text(identity,visibility.subsequent_systems)
        if label or visibility is not None:
            node(current, "label", group.group_id + "_label", {"corresp": "#" + group.group_id}, label)
        if abbreviation or visibility is not None:
            node(current, "labelAbbr", group.group_id + "_abbr", {"corresp": "#" + group.group_id}, abbreviation)
        for identity in group.staff_ids:
            staff = staves[identity]
            staff_definition(current, score, staff, active_state(score, identity, 1), initial=True)
        for identity in group.child_group_ids:
            emit(current, groups[identity])
    emit(definition, next(g for g in groups.values() if g.parent_group_id is None))


def time_controls(measure, score, number, node, engraving=None, *, source=None):
    from score_data_generator.notation.score_display import staff_numbers
    source = score.as_mapping() if source is None else source
    staves = staff_numbers(source)
    for control in score.time_controls:
        if control.anchor.measure_index != number:
            continue
        attrs = {"tstamp": time_stamp(control.anchor, score),
            "staff": staves[control.anchor.staff_id], "place": control.placement}
        if control.metronome_quarter_bpm is not None:
            attrs.update({"midi.bpm": control.metronome_quarter_bpm,
                "mm": control.metronome_quarter_bpm, "mm.unit": 4})
        if hasattr(control, "metronome_bpm"):
            from .musical import musical_time_control
            musical_time_control(measure, score, control, attrs, node, engraving=engraving)
            continue
        node(measure, {"tempo": "tempo", "expression": "dir", "rehearsal": "reh"}[control.kind],
            control.control_id, attrs, displayed_time_text(control))
    from .tempo_curve import curve_controls
    curve_controls(measure,score,number,node,engraving=engraving,source=source)


def displayed_time_text(control):
    if hasattr(control, "metronome_bpm"):
        return control.text + (f" = {control.metronome_bpm}" if control.metronome_bpm is not None else "")
    return control.text + (f" quarter = {control.metronome_quarter_bpm}" if control.metronome_quarter_bpm is not None else "")
