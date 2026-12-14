"""Recover the staffless view from external semantic and optional final SVG bytes."""
from fractions import Fraction
from hashlib import sha256
from math import isfinite
import re
from xml.etree import ElementTree as ET

from .contract import canonical_digest, require
from .harmony_display import display_text
from .grouped_graph import _ratio


def performance_authority(source, parent):
    """A chart orders harmony. Complete note-on/off timing belongs to its bound source."""
    if not isinstance(source, dict):
        raise ValueError('PERFORMANCE_SOURCE_MAPPING')
    from score_data_generator.contracts.harmony_chart import HarmonyChart, SCHEMA
    if source.get('schema_version') == SCHEMA:
        chart = HarmonyChart.from_mapping(source)
        if not isinstance(parent, dict) or not parent.get('events') or chart.realization_sha256 is None:
            raise ValueError('CHORD_GRID_COMPLETE_MIDI_REQUIRES_CONCRETE_PARENT')
        require(canonical_digest(parent) == chart.realization_sha256, 'CHORD_GRID_REALIZATION_DIGEST')
        durations = [m['duration'] for m in parent.get('measures', ())]
        require(durations == [m['duration'] for m in source['measures']], 'CHORD_GRID_REALIZATION_BARS')
        def harmonic_time(chord):
            anchor = chord['anchor']
            return (anchor['measure_index'], anchor['onset'], chord['duration'],
                chord['quality'], chord['root_step'], chord['root_alter'], chord['bass_step'], chord['bass_alter'])
        from score_data_generator.notation.structured_harmony import extension
        for h in parent.get('harmonies', ()):
            kind = 'no_chord' if h['quality'] == 'none' else 'chord'
            recipe = dict(kind=kind, quality=h['quality'], degrees=[])
            require(not h.get('degrees') and h.get('harmony_kind', kind) == kind
                and h.get('extension') == extension(recipe), 'CHORD_GRID_REALIZATION_HARMONY')
        performed = [harmonic_time(h) for h in parent.get('harmonies', ())]
        required = [harmonic_time(h) for h in source['harmonies']]
        require(performed == required, 'CHORD_GRID_REALIZATION_HARMONY')
        return parent
    if source.get('view_kind') != 'chord_grid':
        if parent is not None:
            raise ValueError('PERFORMANCE_PARENT_REQUIRES_CHORD_GRID')
        return source
    if not isinstance(parent, dict) or not parent.get('events'):
        raise ValueError('CHORD_GRID_COMPLETE_MIDI_REQUIRES_CONCRETE_PARENT')
    validate_chord_grid(parent, source)
    return parent


def validate_chord_grid(semantic, view, svg_bytes=None):
    from score_data_generator.contracts.harmony_chart import HarmonyChart, SCHEMA, symbol_text
    eventless = semantic.get('schema_version') == SCHEMA
    if eventless:
        HarmonyChart.from_mapping(semantic)
    else:
        require(semantic.get('family') == 'lead_sheet' and not semantic.get('view_projection')
            and semantic.get('harmonies'), 'CHORD_GRID_SOURCE')
    harmonies = {}
    for chord in semantic['harmonies']:
        harmonies.setdefault(chord['anchor']['measure_index'], []).append(chord)
    start = Fraction()
    bars = []
    for measure in semantic['measures']:
        index = measure['number']
        entries = [dict(harmony_id=h['harmony_id'], onset=h['anchor']['onset'],
            duration=h['duration'], text=symbol_text(h) if eventless else display_text(h))
            for h in sorted(harmonies.get(index, ()), key=lambda h: _ratio(h['anchor']['onset']))]
        bars.append(dict(measure_id=measure['measure_id'], measure_index=index,
            display_number=str(measure.get('display_number', index)),
            start=dict(numerator=start.numerator, denominator=start.denominator),
            duration=measure['duration'], harmonies=entries))
        start += _ratio(measure['duration'])
    expected = dict(view_kind='chord_grid', parent_score_id=semantic['score_id'],
        source_semantic_sha256=canonical_digest(semantic), measures=bars)
    require(view == expected, 'CHORD_GRID_SOURCE_BINDING')
    if svg_bytes is None:
        return
    require(isinstance(svg_bytes, bytes) and 0 < len(svg_bytes) < 8 * 1024 * 1024
        and b'<!' not in svg_bytes and b'<?' not in svg_bytes[svg_bytes.find(b'?>') + 2:],
        'CHORD_GRID_UNSAFE_XML')
    root = ET.fromstring(svg_bytes)
    ns = '{http://www.w3.org/2000/svg}'
    columns, margin, width = min(4, len(bars)), 28, 180
    row_heights = [42 + 34 * max(1, max(len(b['harmonies']) for b in bars[i:i + columns]))
                   for i in range(0, len(bars), columns)]
    w, h = 2 * margin + columns * width, 2 * margin + sum(row_heights)
    require(root.tag == ns + 'svg' and root.attrib == {'data-view-kind': 'chord_grid',
        'data-source-sha256': expected['source_semantic_sha256'], 'width': str(w), 'height': str(h),
        'viewBox': f'0 0 {w} {h}'} and len(root) == 1 + len(bars)
        and root[0].tag == ns + 'rect' and not len(root[0])
        and root[0].attrib == dict(x='0', y='0', width=str(w), height=str(h), fill='white')
        and all(not (n.text or '').strip() and not (n.tail or '').strip() for n in root.iter()),
        'CHORD_GRID_FRAME')
    groups = list(root)[1:]
    require([g.get('id') for g in groups] == [b['measure_id'] for b in bars], 'CHORD_GRID_BAR_OWNERS')
    from score_data_generator.contracts.host_profile import BUNDLED_TEXT_CSS_SHA256
    for index, (group, bar) in enumerate(zip(groups, bars, strict=True)):
        row, col = divmod(index, columns)
        x, y = margin + col * width, margin + sum(row_heights[:row])
        require(group.tag == ns + 'g' and group.attrib == {'class':'chord-grid-measure','id':bar['measure_id']}
            and len(group) >= 2 and group[0].tag == ns + 'rect' and not len(group[0])
            and group[0].attrib == dict(x=str(x), y=str(y), width=str(width),
                height=str(row_heights[row]), stroke='black', fill='none'), 'CHORD_GRID_BAR_FRAME')
        labels = list(group)[1:]
        targets = [(None, bar['display_number']), *((h['harmony_id'], h['text']) for h in bar['harmonies'])]
        require([g.get('id') for g in labels] == [i for i, _ in targets]
            and [g.get('class') for g in labels] == ['mNum'] + ['harm'] * len(bar['harmonies']),
            'CHORD_GRID_LABEL_OWNERS')
        for j, (label, (owner, text)) in enumerate(zip(labels, targets, strict=True)):
            attrs = {'class': 'mNum'} if owner is None else {'class': 'harm', 'id': owner}
            require(label.tag == ns + 'g' and label.attrib == attrs and len(label) == 1
                and label[0].tag == ns + 'g' and label[0].get('data-text') == text,
                'CHORD_GRID_LABEL_TEXT')
            run = label[0]
            baseline = [float(n) for n in run.get('data-baseline','').split()]
            label_y = y + (23 if j == 0 else 53 + 34 * (j - 1))
            require(len(baseline) == 4 and baseline[0] == x + 10 and baseline[1] == baseline[3] == label_y
                and baseline[0] < baseline[2] < x + width and run.attrib == {
                    'class':'omr-text-outline','data-text':text,'data-text-profile':'bundled-liberation-latin-outlines-v1',
                    'data-text-css-sha256':BUNDLED_TEXT_CSS_SHA256,'data-baseline':run.get('data-baseline'),
                    'fill':'black','stroke':'none'}, 'CHORD_GRID_LABEL_POSITION')
            paths = list(run)
            require([p.get('data-text-codepoint') for p in paths] ==
                [f'U+{ord(ch):04X}' for ch in text if ch != ' '], 'CHORD_GRID_LABEL_OUTLINES')
            last_x = x
            for path in paths:
                transform = re.fullmatch(r'translate\(([-\d.eE+]+),([-\d.eE+]+)\) scale\(([-\d.eE+]+),([-\d.eE+]+)\)',
                    path.get('transform', ''))
                require(path.tag == ns + 'path' and not len(path) and path.get('d') and transform
                    and set(path.attrib) == {'d','stroke','transform','data-text-codepoint','data-text-face',
                        'data-text-glyph-sha256'} and path.get('stroke') == 'none'
                    and path.get('data-text-face') == 'normal-normal'
                    and sha256(path.get('d').encode('utf-8')).hexdigest() == path.get('data-text-glyph-sha256'),
                    'CHORD_GRID_GLYPH_PATH')
                gx, gy, sx, sy = map(float, transform.groups())
                require(all(map(isfinite, (gx, gy, sx, sy))) and last_x < gx < baseline[2]
                    and gy == label_y and sx == -sy and sx == (16 if j == 0 else 26) / 2048,
                    'CHORD_GRID_GLYPH_TRANSFORM')
                last_x = gx
