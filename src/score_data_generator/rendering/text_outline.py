"""Bounded Latin text outlines from the verified bundle's embedded font faces.

This is a simple horizontal Latin profile, not a general text shaping engine.
Native anchor/size/style are retained; advance widths are taken from the actual
Liberation Serif WOFF2 face. No system fonts, downloads, disk font caches,
ligature substitution or complex-script support are involved. The four fonts
and at most 95 glyphs per face are cached once in their worker context.
"""
from __future__ import annotations

import base64
import hashlib
import io
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from score_data_generator.resources.text_policy import TEXT_POLICY
from score_data_generator.filesystem.safety import IntegrityError

SVG = "{http://www.w3.org/2000/svg}"
TEXT_CLASS = "omr-text-outline"
ROLE_CLASSES = {"multiRest", "harm", "label", "labelAbbr", "mNum", "repeatMark", "ending", "dir", "tempo", "reh", "syl", "fing", "dynam"}


def _latin_requirements(labels, numbers, music):
    strings = labels + numbers + music
    codepoints = sorted({ord(char) for value in strings for char in value})
    if any(not 32 <= cp <= 126 for cp in codepoints) or any(len(value) > 128 for value in strings):
        raise ValueError('UNSUPPORTED_TEXT_PROFILE:bounded_basic_latin_only')
    return {'profile': TEXT_POLICY['profile'], 'labels': labels, 'measure_numbers': numbers,
            'codepoints': [f'U+{cp:04X}' for cp in codepoints],
            'shaping': 'horizontal_cmap_hmtx_no_ligature_or_kerning_substitution'}


def text_requirements(score: dict, page_layout: dict | None=None) -> dict:
    labels = sorted({str(part[key]) for part in score['parts'] for key in ('label', 'abbreviation') if part.get(key)})
    if score.get('score_kind') == 'grouped_score':
        part_labels = (page_layout or {}).get('part_labels')
        if part_labels is not None:
            from score_data_generator.notation.part_labels import resolve_part_labels
            display_by_group = {row['group_id']: row for row in resolve_part_labels(part_labels, score).values()}
        else:
            display_by_group = {}
        labels = sorted({str(display_by_group.get(group['group_id'], group)[key]) for group in score['staff_groups'] for key in ('label', 'abbreviation') if display_by_group.get(group['group_id'], group).get(key)})
    if 'part_label_display' in (page_layout or {}):
        from score_data_generator.notation.document_presentation import label_groups, label_kind, label_text
        groups = label_groups(score, page_layout)
        labels = sorted({label_text(row, label_kind(page_layout['part_label_display'], first)) for row in groups.values() for first in (True, False)}.union((str(group[key]) for group in score.get('staff_groups', ()) if not group['staff_ids'] or group['child_group_ids'] for key in ('label', 'abbreviation') if group.get(key))) - {''})
    numbers = sorted({str(row['local_number']) for row in score['temporal_domain']['local_bars']}) if 'temporal_domain' in score else sorted({str(row.get('display_number', row['number'])) for row in score['measures']})
    navigation = score.get('navigation', {})
    from score_data_generator.mei.navigation import NAVIGATION_TEXT
    from score_data_generator.notation.registry import control_spec
    music = [NAVIGATION_TEXT[mark['kind']] for mark in navigation.get('marks', ()) if mark['kind'] in NAVIGATION_TEXT]
    from score_data_generator.notation.ensemble_display import labels as ensemble_labels
    music.extend((r['text'] for r in ensemble_labels(score)))
    if 'temporal_domain' in score:
        music.extend([*numbers, *([] if score['temporal_domain']['policy_id'] == 'part-clock-local-bars-v1' else ['Moderato ', ' = ' + str(score['temporal_domain']['quarter_bpm'])]), *('S' + str(n) for n in range(len(score['temporal_domain']['sync_ids'])))])
        if score['temporal_domain']['policy_id'] == 'part-clock-local-bars-v1':
            from score_data_generator.core.temporal_codec import decode
            from score_data_generator.notation.part_tempo import print_controls
            typed = decode(score)
            music.append('Sync points only')
            for part in typed.parts:
                for region in typed.temporal_domain.regions:
                    for row in print_controls(typed, part.part_id, region.region_id):
                        music.extend([row['prefix'], row['suffix']])
        if score['temporal_domain']['policy_id'] == 'metrical-free-metrical-v1':
            music.extend(['Cadenza (senza misura)', 'wait until S2'])
            if score['temporal_domain']['tempo_beat_dots']:
                music.append(' = 64')
    for control in score.get('time_controls', ()):
        from score_data_generator.notation.document_presentation import tempo_projection
        projection = tempo_projection(control, page_layout or {})
        if projection is not None:
            music.extend(projection['expected_texts'])
            if projection['word_printed']:
                music.append(control['text'] + ' ')
            if projection['metronome_printed']:
                music.append(' = ' + str(control['metronome_bpm']))
            if projection['metronome_printed'] and control.get('metric_relation'):
                music.extend((' = ' + str(control['metronome_bpm']) + ' ; ', ' = '))
            continue
        if 'metronome_bpm' in control:
            music.append(control['text'])
            if control['metronome_bpm'] is not None:
                music.extend((control['text'] + ' ', ' = ' + str(control['metronome_bpm']), control['text'] + ' = ' + str(control['metronome_bpm'])))
                if control.get('metric_relation'):
                    music.extend((' = ' + str(control['metronome_bpm']) + ' ; ', ' = '))
        else:
            music.append(control['text'] + (f" quarter = {control['metronome_quarter_bpm']}" if control['metronome_quarter_bpm'] is not None else ''))
    if score.get('harmonies'):
        from types import SimpleNamespace
        from score_data_generator.core.musical import harmony_text
        displays = {d['harmony_id']: d for d in score.get('harmony_displays', ())}
        for harmony in score['harmonies']:
            overlay = displays.get(harmony['harmony_id'], {})
            if overlay.get('display', harmony['display']):
                music.append(harmony_text(SimpleNamespace(**harmony | {k: overlay[k] for k in ('root_step', 'root_alter', 'bass_step', 'bass_alter') if k in overlay})))
    music.extend((str(len(t['source_measure_ids'])) for t in (score.get('view_projection') or {}).get('printed_tokens', ()) if t['kind'] == 'multi_rest'))
    from score_data_generator.notation.document_presentation import curve_selected
    if curve_selected(score):
        music.extend((row['marking'] for row in score['tempo_timeline']['ramps']))
    from score_data_generator.mei.piano_hand import printed_labels
    music.extend((row['text'] for row in printed_labels(score, (page_layout or {}).get('piano_hands'))))
    cue = (score.get('view_projection') or {}).get('cue_overlay')
    if cue is not None:
        music.extend((window['label'] for window in cue['windows']))
    from score_data_generator.notation.ossia import printed_windows
    music.extend((row['alternative']['label'] for row in printed_windows(score)))
    for control in score.get('notation_controls', ()):
        if score.get('fingering_plan') is not None and control['kind'] == 'fingering':
            from score_data_generator.notation.fingering_plan import control_selection
            selection = control_selection(score, control['control_id'], (page_layout or {}).get('fingering'))
            if selection is not None and (not selection['printed']):
                continue
        text = control_spec(control['kind'], control['value']).mei_text
        if control.get('occurrence') is not None:
            text = control['occurrence']['text']
            if control['occurrence']['modifiers']:
                music.append(' '.join(control['occurrence']['modifiers']) + ' ')
                music.append(' '.join(control['occurrence']['modifiers']))
        if text:
            music.append(text)
    music.extend((control['span']['label'] for control in score.get('notation_controls', ()) if control.get('span') and control['span']['label'] is not None))
    if (score.get('tablature') or {}).get('view_kind') == 'tablature':
        part_ids = {p['part_id'] for p in score['parts']}
        music.extend((str(r['fret']) for r in score['tablature']['assignments'] if r['part_id'] in part_ids))
        music.extend((str(r['first_fret']) + 'fr' for r in score['tablature']['diagrams'] if r['part_id'] in part_ids))
    music.extend((','.join(map(str, ending['passes'])) for ending in navigation.get('endings', ())))
    music.extend(('(' + ','.join(map(str, ending['passes'])) + ')' for ending in navigation.get('endings', ())))
    if any((repeat['times'] == 3 for repeat in navigation.get('repeats', ()))):
        music.append('3 times')
    music.extend((str(n) + ' times' for n in sorted({r['times'] for r in navigation.get('repeats', ()) if r['times'] > 3})))
    tab_techniques = (score.get('tablature') or {}).get('techniques', ())
    if tab_techniques:
        music.extend(({'slide': 'sl.', 'hammer_on': 'H', 'pull_off': 'P'}[r['kind']] for r in tab_techniques))
    tab_bends = (score.get('tablature') or {}).get('bends', ())
    if tab_bends:
        music.extend((('pre ' if r['kind'] == 'prebend_release' else '') + ('1/2' if r['amount_semitones'] == 1 else 'full') for r in tab_bends))
    instructions = (score.get('tablature') or {}).get('instructions', ())
    if instructions:
        from .guitar_instructions import label
        music.extend((label(r) for r in instructions))
    chart = (score.get('tablature') or {}).get('harmony_chart')
    if chart is not None:
        music.extend((r['printed_label'] for r in chart['diagrams']))
        music.extend((str(r['first_fret']) + 'fr' for r in chart['diagrams']))
    result = _latin_requirements(labels, numbers, music)
    if 'part_label_display' in (page_layout or {}):
        result['label_slot_projection'] = {key: {'first': label_text(row, label_kind(page_layout['part_label_display'], True)), 'subsequent': label_text(row, label_kind(page_layout['part_label_display'], False))} for key, row in groups.items()}
    if 'navigation' in score or 'temporal_domain' in score:
        result['music_text'] = sorted(set(music))
    if 'temporal_domain' in score:
        result['empty_render_window_numbers'] = [f"window_{score['score_id']}_{n}_nonmusical_number" for n in range(1, len(score['temporal_domain']['regions']) + 1)]
    if (score.get('tablature') or {}).get('view_kind') == 'tablature':
        result['tablature_digits'] = True
    if tab_techniques:
        result['tablature_techniques'] = True
    if tab_bends:
        result['tablature_bends'] = True
    if instructions:
        result['guitar_instructions'] = True
    if chart is not None:
        result['guitar_chart'] = True
    return result


def _number(value: str) -> float:
    if not re.fullmatch(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:px)?", value):
        raise ValueError("UNSUPPORTED_TEXT_COORDINATE:" + value)
    return float(value.removesuffix("px"))


def _style(node: ET.Element, inherited: dict) -> dict:
    result = dict(inherited)
    for key in ("font-size", "font-weight", "font-style", "font-family"):
        if key in node.attrib:
            result[key] = node.get(key)
    if node.get("style"):
        for item in node.get("style", "").split(";"):
            if not item.strip():
                continue
            key, _, value = item.partition(":")
            if key.strip() in result:
                result[key.strip()] = value.strip()
    return result


class TextOutliner:

    def __init__(self, resource_root: Path, *, reader=None):
        from fontTools.ttLib import TTFont
        from .music_text_outline import MusicTextOutliner
        self.music_text = MusicTextOutliner(Path(resource_root), reader)
        payload = reader.read('Liberation.css') if reader is not None else (Path(resource_root) / 'Liberation.css').read_bytes()
        self.css_sha256 = hashlib.sha256(payload).hexdigest()
        if self.css_sha256 != TEXT_POLICY['sha256']:
            raise IntegrityError('BUNDLED_TEXT_CSS_IDENTITY_MISMATCH')
        self.css_normalized = payload.decode('utf-8').replace('\r\n', '\n').strip()
        blocks = re.findall('@font-face\\s*\\{([^}]+)\\}', payload.decode('utf-8'))
        self.faces = {}
        self.glyphs = {}
        for block in blocks:
            encoded = re.search('base64,([A-Za-z0-9+/=\\s]+)\\)', block)
            weight = re.search('font-weight:\\s*(normal|bold)\\s*;', block)
            style = re.search('font-style:\\s*(normal|italic)\\s*;', block)
            if not encoded or not weight or (not style) or ('font-family: "Liberation";' not in block):
                raise ValueError('UNSUPPORTED_BUNDLED_TEXT_FONT_CSS')
            font_bytes = base64.b64decode(re.sub('\\s', '', encoded[1]), validate=True)
            font = TTFont(io.BytesIO(font_bytes), lazy=False)
            if font['name'].getDebugName(1) != 'Liberation Serif':
                raise ValueError('UNEXPECTED_BUNDLED_TEXT_FONT_FAMILY')
            key = weight[1] + '-' + style[1]
            if key in self.faces:
                raise ValueError('DUPLICATE_BUNDLED_TEXT_FONT_FACE')
            self.faces[key] = {'font': font, 'glyph_set': font.getGlyphSet(), 'cmap': font.getBestCmap(), 'units': font['head'].unitsPerEm, 'sha256': hashlib.sha256(font_bytes).hexdigest()}
        if set(self.faces) != {'normal-normal', 'normal-italic', 'bold-normal', 'bold-italic'}:
            raise ValueError('INCOMPLETE_BUNDLED_TEXT_FONT_FACES')

    def _glyph(self, face_id: str, cp: int) -> tuple[str, float, str]:
        if not 32 <= cp <= 126 or face_id not in self.faces:
            raise ValueError('UNSUPPORTED_TEXT_GLYPH_OR_FACE')
        key = (face_id, cp)
        if key not in self.glyphs:
            from fontTools.pens.svgPathPen import SVGPathPen
            face = self.faces[face_id]
            name = face['cmap'].get(cp)
            if name is None:
                raise ValueError(f'MISSING_REQUIRED_TEXT_GLYPH:{face_id}:U+{cp:04X}')
            pen = SVGPathPen(face['glyph_set'])
            face['glyph_set'][name].draw(pen)
            path = pen.getCommands()
            self.glyphs[key] = (path, face['font']['hmtx'].metrics[name][0], hashlib.sha256(path.encode()).hexdigest())
        return self.glyphs[key]

    def text_height_ratio(self, value: str, face_id: str, qualification: dict):
        """Actual qualified, same-baseline outline height per unit font size.

        Reuse the provider's exact glyph paths and the final SVG geometry
        owner; do not estimate a digit's height from the em or native box.
        """
        from fractions import Fraction
        from math import isfinite
        from .svg_index import path_points
        if not isinstance(value, str) or not value or face_id not in self.faces or (not isinstance(qualification, dict)) or (qualification.get('css_sha256') != self.css_sha256) or (qualification.get('faces', {}).get(face_id) != self.faces[face_id]['sha256']) or (value not in qualification.get('requirements', {}).get('music_text', ())):
            raise ValueError('TEXT_HEIGHT_QUALIFIED_VALUE_REQUIRED')
        units = self.faces[face_id]['units']
        if type(units) is not int or units <= 0:
            raise ValueError('TEXT_HEIGHT_FINITE_FONT_UNITS')
        ys = []
        for char in value:
            if f'U+{ord(char):04X}' not in qualification['requirements'].get('codepoints', ()):
                raise ValueError('TEXT_HEIGHT_QUALIFIED_CODEPOINT_REQUIRED')
            path, _, _ = self._glyph(face_id, ord(char))
            ys.extend((p[1] for p in path_points(path)))
        if not ys or any((not isfinite(y) for y in ys)) or min(ys) >= max(ys):
            raise ValueError('TEXT_HEIGHT_VISIBLE_OUTLINE_REQUIRED')
        return (Fraction(str(max(ys))) - Fraction(str(min(ys)))) / units

    def _qualify_required_text(self, requirement):
        for face_id in self.faces:
            for cp in requirement['codepoints']:
                self._glyph(face_id, int(cp[2:], 16))
        return {'requirements': requirement, 'css_sha256': self.css_sha256, 'faces': {key: value['sha256'] for key, value in sorted(self.faces.items())}, 'system_font_access': 'FORBIDDEN', 'disposition': 'RESOURCE_QUALIFIED'}

    def qualify_chord_grid(self, grid):
        numbers = sorted({m['display_number'] for m in grid['measures']})
        symbols = sorted({h['text'] for m in grid['measures'] for h in m['harmonies']})
        requirements = _latin_requirements([], numbers, symbols)
        requirements['music_text'] = symbols
        return self._qualify_required_text(requirements)

    def qualify(self, score: dict, page_layout: dict | None=None) -> dict:
        result = self._qualify_required_text(text_requirements(score, page_layout))
        if 'temporal_domain' in score:
            from score_data_generator.notation.metronome import glyphs_for
            glyphs = list(glyphs_for({'beat_unit': 4, 'beat_dots': score['temporal_domain'].get('tempo_beat_dots', 0)}))
            result['music_symbols'] = [{'control_id': 'tempo_' + s['staff_id'], 'codepoint': glyphs[0], 'codepoints': glyphs} for s in score['staves']]
            if score['temporal_domain']['policy_id'] == 'part-clock-local-bars-v1':
                result['music_symbols'] = [{'control_id': p['control_id'], 'codepoint': glyphs[0], 'codepoints': glyphs} for p in score['temporal_domain']['time_controls']]
        if any((c.get('metronome_bpm') is not None for c in score.get('time_controls', ()))):
            from score_data_generator.notation.metronome import DISPLAY_POLICY, all_glyphs_for as glyphs_for
            from score_data_generator.notation.document_presentation import tempo_projection
            result['music_symbols'] = [{'control_id': c['control_id'], 'codepoint': glyphs_for(c)[0], **({'codepoints': list(glyphs_for(c))} if c['display_policy'] == DISPLAY_POLICY else {})} for c in score['time_controls'] if c.get('metronome_bpm') is not None and ((projection := tempo_projection(c, page_layout or {})) is None or projection['metronome_printed'])]
        if 'tempo_presentation' in (page_layout or {}):
            result['tempo_presentation'] = page_layout['tempo_presentation']
        mixed = [c for c in score.get('notation_controls', ()) if c.get('occurrence', {}).get('modifiers')]
        from score_data_generator.notation.tab_controls import binding
        mixed.extend((c for c in score.get('notation_controls', ()) if binding(score, c) is not None))
        if mixed:
            from score_data_generator.notation.registry import control_spec
            result['notation_symbols'] = [{'control_id': c['control_id'], 'codepoints': list(control_spec(c['kind'], c['value']).glyphs(c['placement']))} for c in mixed]
        return result

    def outline(self, root: ET.Element, qualification: dict) -> None:
        parents = {child: node for node in root.iter() for child in node}
        for node in tuple(root.iter(SVG + 'style')):
            if '@font-face' in (node.text or ''):
                if (node.text or '').replace('\r\n', '\n').strip() != self.css_normalized:
                    if not qualification.get('music_symbols') and (not qualification.get('notation_symbols')) and ('tempo_presentation' not in qualification):
                        raise ValueError('UNBOUND_EMBEDDED_TEXT_FONT_CSS')
                    self.music_text.accept_css(node.text or '')
                parents[node].remove(node)
        if qualification.get('music_symbols') or qualification.get('notation_symbols'):
            self.music_text.split_native_text(root, self, qualification)
            parents = {child: node for node in root.iter() for child in node}
        for text in tuple(root.iter(SVG + 'text')):
            parent = parents[text]
            ancestors = []
            cursor = text
            role = None
            while cursor is not None:
                ancestors.append(cursor)
                classes = set(cursor.get('class', '').split())
                role = role or next(iter(classes & ROLE_CLASSES), None)
                if role is None and qualification['requirements'].get('tablature_digits') and ('note' in classes):
                    role = 'tab_fret'
                if role is None and qualification['requirements'].get('tablature_digits') and ('tab-chord-diagram' in classes):
                    role = 'tab_diagram'
                if role is None and qualification['requirements'].get('tablature_techniques') and ('tab-technique' in classes):
                    role = 'tab_technique'
                if role is None and qualification['requirements'].get('tablature_bends') and ('tab-bend' in classes):
                    role = 'tab_bend'
                if role is None and qualification['requirements'].get('guitar_instructions') and ('guitar-instruction' in classes):
                    role = 'guitar_instruction'
                if role is None and qualification['requirements'].get('guitar_chart') and ('guitar-chart-diagram' in classes):
                    role = 'guitar_chart'
                cursor = parents.get(cursor)
            if role is None:
                if ''.join(text.itertext()).strip():
                    raise ValueError('UNSUPPORTED_REQUIRED_TEXT_ROLE')
                if any((node.tag not in {SVG + 'text', SVG + 'tspan'} for node in text.iter())):
                    raise ValueError('UNSUPPORTED_MIXED_MUSIC_TEXT')
                parent.remove(text)
                continue
            style = {'font-size': '0', 'font-weight': 'normal', 'font-style': 'normal', 'font-family': 'Liberation'}
            for ancestor in reversed(ancestors):
                style = _style(ancestor, style)
            runs = []

            def collect(node, inherited):
                actual = _style(node, inherited)
                if node is not text and any((key in node.attrib for key in ('x', 'y', 'dx', 'dy', 'rotate', 'transform'))):
                    same_harmony_anchor = role == 'harm' and (not any((k in node.attrib for k in ('dx', 'dy', 'rotate', 'transform')))) and all((k not in node.attrib or _number(node.get(k)) == _number(text.get(k, '0')) for k in ('x', 'y')))
                    if not same_harmony_anchor:
                        raise ValueError('UNSUPPORTED_POSITIONED_TEXT_RUN')
                if any((key in node.attrib for key in ('textLength', 'lengthAdjust', 'letter-spacing', 'word-spacing', 'direction'))):
                    raise ValueError('UNSUPPORTED_TEXT_SHAPING_ATTRIBUTE')
                if node.text and node.text.strip():
                    runs.append((node.text, actual))
                for child in node:
                    if child.tag != SVG + 'tspan':
                        raise ValueError('UNSUPPORTED_TEXT_CHILD')
                    collect(child, actual)
                    if child.tail and child.tail.strip():
                        runs.append((child.tail, actual))
            collect(text, style)
            value = ''.join((content for content, _ in runs))
            key = 'lyrics' if role == 'syl' else 'measure_numbers' if role == 'mNum' else 'labels' if role in {'label', 'labelAbbr'} else 'music_text'
            allowed = qualification['requirements'].get(key, ())
            if not value and role == 'mNum' and ('empty_render_window_numbers' in qualification['requirements']):
                carrier = next((n for n in ancestors if n.get('class') == 'mNum'), None)
                identity = carrier.get('data-id', carrier.get('id')) if carrier is not None else None
                if identity not in qualification['requirements']['empty_render_window_numbers']:
                    raise ValueError('UNDECLARED_EMPTY_RENDER_WINDOW_NUMBER')
                parent.remove(text)
                continue
            if not value and role in {'label', 'labelAbbr'} and ('label_slot_projection' in qualification['requirements']):
                carrier = next((n for n in ancestors if n.get('class') in {'label', 'labelAbbr'}), None)
                systems = [n for n in root.iter() if n.get('class') == 'system']
                system = next((n for n in ancestors if n in systems), None)
                identity = carrier.get('data-corresp', '').removeprefix('#') if carrier is not None else ''
                slots = qualification['requirements']['label_slot_projection']
                if system is None or identity not in slots or slots[identity]['first' if system is systems[0] else 'subsequent'] or any((n.tag not in {SVG + 'text', SVG + 'tspan'} for n in text.iter())):
                    raise ValueError('PART_LABEL_DISPLAY_UNKNOWN_EMPTY_CARRIER')
                parent.remove(text)
                continue
            if not value or value not in allowed:
                raise ValueError('UNPLANNED_ACTUAL_TEXT:' + value)
            if any((key in text.attrib for key in ('dx', 'dy', 'rotate'))):
                raise ValueError('UNSUPPORTED_POSITIONED_TEXT')
            x, y = (_number(text.get('x', '0')), _number(text.get('y', '0')))
            pieces = []
            advance = 0.0
            for content, run_style in runs:
                if run_style['font-family'].strip('"\'') not in {'Liberation', 'Liberation, serif'}:
                    raise ValueError('UNBOUND_ACTUAL_TEXT_FAMILY:' + run_style['font-family'])
                face_id = run_style['font-weight'] + '-' + run_style['font-style']
                if face_id not in self.faces:
                    raise ValueError('UNSUPPORTED_ACTUAL_TEXT_FACE:' + face_id)
                size = _number(run_style['font-size'])
                if not 0 < size <= 1000:
                    raise ValueError('UNSUPPORTED_TEXT_SIZE')
                scale = size / self.faces[face_id]['units']
                for char in content:
                    path, width, digest = self._glyph(face_id, ord(char))
                    pieces.append((path, advance, scale, face_id, ord(char), digest))
                    advance += width * scale
            anchor = text.get('text-anchor', 'start')
            if anchor not in {'start', 'middle', 'end'}:
                raise ValueError('UNSUPPORTED_TEXT_ANCHOR')
            start = x - advance * {'start': 0, 'middle': 0.5, 'end': 1}[anchor]
            group = ET.Element(SVG + 'g', {'class': TEXT_CLASS, 'data-text': value, 'data-text-profile': qualification['requirements']['profile'], 'data-text-css-sha256': self.css_sha256, 'data-baseline': f'{start:.12g} {y:.12g} {start + advance:.12g} {y:.12g}', 'fill': 'black', 'stroke': 'none'})
            if text.get('transform'):
                group.set('transform', text.get('transform'))
            for path, offset, scale, face_id, cp, digest in pieces:
                if not path:
                    continue
                ET.SubElement(group, SVG + 'path', {'d': path, 'stroke': 'none', 'transform': f'translate({start + offset:.12g},{y:.12g}) scale({scale:.12g},{-scale:.12g})', 'data-text-codepoint': f'U+{cp:04X}', 'data-text-face': face_id, 'data-text-glyph-sha256': digest})
            position = list(parent).index(text)
            parent.remove(text)
            parent.insert(position, group)

    def audit(self, index) -> dict:
        rows, regions = ([], 0)
        for node in index.elements:
            if node.tag == SVG + 'text' and (not index.hidden[node]):
                raise ValueError('UNOUTLINED_ACTUAL_TEXT')
            if TEXT_CLASS in node.get('class', '').split():
                regions += 1
                if node.get('data-text-css-sha256') != self.css_sha256:
                    raise ValueError('ACTUAL_TEXT_CSS_AUTHORITY_MISMATCH')
            if not node.get('data-text-codepoint'):
                continue
            if index.ancestor(node, TEXT_CLASS) is None:
                raise ValueError('UNOWNED_TEXT_OUTLINE')
            cp = int(node.get('data-text-codepoint')[2:], 16)
            face_id = node.get('data-text-face')
            path, _, digest = self._glyph(face_id, cp)
            if node.get('d') != path or node.get('data-text-glyph-sha256') != digest:
                raise ValueError('ACTUAL_TEXT_OUTLINE_PROVIDER_MISMATCH')
            rows.append({'codepoint': f'U+{cp:04X}', 'face_id': face_id, 'glyph_sha256': digest, 'face_sha256': self.faces[face_id]['sha256']})
        result = {'disposition': 'ACTUAL_BUNDLED_OUTLINES_VERIFIED', 'css_sha256': self.css_sha256, 'region_count': regions, 'glyph_count': len(rows), 'fingerprints': rows, 'system_font_access': 'FORBIDDEN', 'fallback_count': 0}
        music = self.music_text.audit(index) if any((n.get('data-music-codepoint') for n in index.elements)) else []
        if music:
            result['music_text_glyphs'] = music
        return result
