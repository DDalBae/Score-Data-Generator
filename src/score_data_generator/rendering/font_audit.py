"""Strict actual-use audit against the verified materialized resource tree."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

from .svg_index import SvgIndex, local_name

_FAMILIES = ("Gootville", "Leipzig", "Bravura", "Leland", "Petaluma")
_TAGS = frozenset({"path", "polygon", "polyline", "line", "rect", "circle", "ellipse"})
_ATTRIBUTES = ("d", "points", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "width", "height", "transform")


def _fretted_page_measures(source, layout, page_no):
    """Use the explicit partition, never absence of SVG ink, as authority."""
    if (source.get('tablature') or {}).get('policy_id') != 'modern-string-tab-v2':
        return None
    partitions = layout.get('page_layout', {}).get('exact_breaks')
    systems = layout.get('systems', [])
    if not partitions or not 1 <= page_no <= len(partitions):
        return None
    declared = []
    expected = []
    cursor = 1
    for page, counts in enumerate(partitions, 1):
        for count in counts:
            if type(count) is not int or count <= 0:
                return None
            numbers = list(range(cursor, cursor + count))
            expected.append((page, numbers))
            declared.extend(numbers)
            cursor += count
    if ([(s.get('page_number'), s.get('measure_numbers')) for s in systems] != expected
            or declared != [m['number'] for m in source['measures']]):
        return None
    return {n for p, ns in expected if p == page_no for n in ns}


def _off_page_point_tempos(source, bars):
    # An initial metronome on page one does not require a glyph on page two.
    # Unknown anchors, spanning instructions and local controls stay closed.
    for control in source.get('time_controls', ()):
        anchor = control.get('anchor') or {}
        if (control.get('kind') != 'tempo' or anchor.get('kind') != 'musical_time'
                or type(anchor.get('measure_index')) is not int
                or anchor['measure_index'] < 1 or anchor['measure_index'] in bars):
            return False
    return True


def _primitive_tab_carriers(index, events, event_carriers):
    """Prove short durations use owned beams/dots, not missing font flags."""
    from score_data_generator.notation.sustain_carriers import printed_event
    from score_data_generator.visual.tablature import tab_augmentation_dots
    expected = {}
    for event in events:
        carrier = event_carriers.get(event['event_id'])
        if carrier and event['event_id'] != carrier['carrier_id']:
            continue
        printed = printed_event(event, carrier)
        expected[printed['event_id'] + '_tab_group'] = (printed, carrier)
    actual = {node.get('data-id'): node for node in index.elements
              if node.get('class') == 'tabGrp' and not index.hidden[node] and not index.in_defs[node]}
    if len(actual) != sum(node.get('class') == 'tabGrp' and not index.hidden[node]
            and not index.in_defs[node] for node in index.elements) or set(actual) != set(expected):
        return False
    for identity, (event, carrier) in expected.items():
        node = actual[identity]
        notation = event['notated_duration']
        measure = index.ancestor(node, 'measure')
        if (node.get('data-dur') != str(notation['base'])
                or node.get('data-dots', '0') != str(notation['dots'])
                or measure is None or measure.get('data-n') != str(event['measure_index'])):
            return False
        beam = index.ancestor(node, 'beam')
        if (beam.get('data-id') if beam is not None else None) != event.get('beam_group_id'):
            return False
        if notation['base'] > 4:
            if beam is None or not any(s.visible and index.ancestor(s.element, 'tabGrp') is None
                    for s in index.descendant_shapes(beam)):
                return False
        # Stem and augmentation dots are native paths/circles, not SMuFL.
        durations = [n for n in node.iter() if n.get('class') == 'tabDurSym' and not index.hidden[n]]
        if len(durations) != 1:
            return False
        stems = [n for n in durations[0].iter() if n.get('class') == 'stem' and not index.hidden[n]]
        if len(stems) != int(notation['base'] > 1) or any(
                not any(s.visible for s in index.descendant_shapes(stem)) for stem in stems):
            return False
        try:
            tab_augmentation_dots(index, node, event,
                source_event_ids=carrier['event_ids'] if carrier else None)
        except ValueError:
            return False
    return True


def text_only_tab_page(index, score, engraving, page_no):
    """Prove the narrow document page whose notation needs no SMuFL glyph.

    Fret digits remain audited against the text font. Missing pitched/rest/
    flag/ornament glyphs cannot enter this case by deleting their SVG uses.
    """
    from score_data_generator.notation.document_context import page_measures
    if score is None or engraving is None or type(page_no) is not int or page_no<=1:
        return None
    source=score.as_mapping() if hasattr(score,'as_mapping') else score
    layout=engraving.as_mapping() if hasattr(engraving,'as_mapping') else engraving
    bars=page_measures(layout,page_no)
    tab=source.get('tablature') or {}
    policy = 'document-tab-text-only-page-v1'
    if bars is None:
        bars = _fretted_page_measures(source, layout, page_no)
        policy = 'fretted-tab-text-only-page-v2'
    if bars is None or tab.get('view_kind')!='tablature':return None
    events=[e for e in source['events'] if e['measure_index'] in bars]
    if (not events or source.get('grace_groups') or source.get('notation_controls')
        or not _off_page_point_tempos(source, bars)
        or any(e['kind'] not in {'note','chord'} or not e['notes']
            or e['notated_duration']['base'] not in {1,2,4,8,16,32,64}
            or e['notated_duration']['tuplet_ratio'] is not None for e in events)
        or any(s['measure_index'] in bars for s in source['state_timeline'])):
        return None
    if tab.get('policy_id') == 'modern-string-tab-v2':
        # Harmonic diamonds require music outlines even though their fret
        # carrier is text. A missing diamond cannot open the empty-use path.
        local = {e['event_id'] for e in events}
        if any(h['event_id'] in local for h in (source.get('instrument_techniques') or {}).get('harmonics', [])):
            return None
    notes={n['note_id'] for e in events for n in e['notes']}
    assignments={a['note_id']:a for a in tab['assignments'] if a['note_id'] in notes}
    if set(assignments)!=notes:return None
    from score_data_generator.notation.sustain_carriers import allocate, carrier_maps
    event_carriers, note_carriers = carrier_maps(allocate(source, layout))
    primitive = bool(event_carriers) or any(e['notated_duration']['base'] > 4
        or e['notated_duration']['dots'] for e in events)
    if primitive and (tab.get('policy_id') != 'modern-string-tab-v2'
            or not _primitive_tab_carriers(index, events, event_carriers)):
        return None
    printed_notes = {note_carriers[n]['carrier_id'] if n in note_carriers else n for n in notes}
    note_owners = {n['note_id']:event_carriers[e['event_id']]['carrier_id']
        if e.get('event_id') in event_carriers else e.get('event_id') for e in events for n in e['notes']}
    observed={}
    for node in index.elements:
        if index.hidden[node] or index.in_defs[node] or node.get('class')!='note':continue
        identity=node.get('data-id');assignment=assignments.get(identity)
        if assignment is None or identity not in printed_notes or identity in observed:return None
        if primitive:
            group = index.ancestor(node, 'tabGrp')
            if group is None or group.get('data-id') != note_owners[identity] + '_tab_group':return None
        outlines=[n for n in node.iter() if n.get('class')=='omr-text-outline' and not index.hidden[n]]
        if (node.get('data-tab.course')!=str(assignment['string_number'])
            or node.get('data-tab.fret')!=str(assignment['fret']) or len(outlines)!=1
            or outlines[0].get('data-text')!=str(assignment['fret'])
            or not index.descendant_shapes(outlines[0])):return None
        observed[identity]=assignment['fret']
    if set(observed)!=printed_notes:return None
    return {'policy_id':policy,'page_no':page_no,
        'measure_numbers':sorted(bars),'actual_fret_count':len(printed_notes),
        **({'source_note_count':len(notes), 'primitive_rhythm_and_sustain_owners':'CHECKED'} if primitive else {}),
        'music_glyph_use':'NOT_APPLICABLE_SOURCE_REQUIRES_NO_MUSIC_GLYPH',
        'text_provider_audit':'REQUIRED_SEPARATELY'}


def glyph_fingerprint(element: ET.Element) -> str:
    tokens = []
    for node in element.iter():
        if local_name(node) not in _TAGS:
            continue
        attrs = [key + "=" + re.sub(r"[\s,]+", " ", node.get(key, "").strip())
                 for key in _ATTRIBUTES if node.get(key)]
        if attrs:
            tokens.append(local_name(node) + "|" + "|".join(attrs))
    if not tokens:
        raise ValueError("font glyph has no declared geometry")
    return hashlib.sha256(json.dumps(sorted(tokens), ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


class FontUseAuditor:
    def __init__(self, resource_root: Path, *, reader=None):
        self.resource_root = Path(resource_root)
        self.reader = reader
        self._fingerprints: dict[tuple[str, str], str | None] = {}

    def _fingerprint(self, family: str, codepoint: str) -> str | None:
        key = family, codepoint
        if key not in self._fingerprints:
            relative = family + "/" + codepoint + ".xml"
            source = self.resource_root / relative
            if self.reader is None:
                payload = source.read_bytes() if source.is_file() else None
            else:
                payload = self.reader.snapshot(relative) if self.reader.contains(relative) else None
            self._fingerprints[key] = glyph_fingerprint(ET.fromstring(payload)) if payload is not None else None
        return self._fingerprints[key]

    def audit(self, index: SvgIndex) -> dict[str, object]:
        uses = 0
        fingerprints = set()
        for element in index.elements:
            if local_name(element) != "use" or index.in_defs[element]:
                continue
            href = element.get("href") or element.get("{http://www.w3.org/1999/xlink}href", "")
            match = re.fullmatch(r"#(E[0-9A-Fa-f]{3,5})(?:-[A-Za-z0-9_-]+)?", href)
            if match is None or href[1:] not in index.by_id:
                raise ValueError("UNRESOLVED_FONT_GLYPH_REFERENCE")
            codepoint = match[1].upper()
            observed = glyph_fingerprint(index.by_id[href[1:]])
            matches = [family for family in _FAMILIES if self._fingerprint(family, codepoint) == observed]
            if matches != ["Gootville"]:
                raise ValueError(f"NON_PRIMARY_OR_AMBIGUOUS_FONT_USE:{codepoint}:{matches}")
            uses += 1
            fingerprints.add((codepoint, observed))
        if not uses:
            raise ValueError("NO_AUDITABLE_FONT_USES")
        return {"method": "actual_svg_geometry_vs_verified_resource_glyphs",
                "primary_font_id": "gootville", "referenced_use_count": uses,
                "primary_use_count": uses, "provider_use_count": 0,
                "non_provider_use_count": 0, "ambiguous_use_count": 0,
                "undeclared_use_count": 0, "unresolved_reference_count": 0,
                "unique_glyph_fingerprint_count": len(fingerprints),
                "fingerprints": [{"codepoint": cp, "sha256": digest}
                                 for cp, digest in sorted(fingerprints)]}

    def audit_selected(self, index: SvgIndex, selected_font: str,
                       effective_options: dict, *, score=None, engraving=None, page_no=None) -> dict[str, object]:
        """Qualify selected resources and actual use without false attribution.

        An outline identical in two fonts cannot prove its physical origin.
        Such uses are accepted only with the selected effective configuration
        AND an existing identical selected-font glyph, and retain the explicit
        attribution limit. A distinguishably foreign or absent glyph rejects.
        The immutable migration audit above remains deliberately unchanged.
        """
        from .general_options import FONT_FAMILIES

        family = FONT_FAMILIES[selected_font]
        if effective_options.get("font") != family:
            raise ValueError("EFFECTIVE_FONT_CONFIGURATION_MISMATCH")
        uses = 0
        shared = 0
        fingerprints = {}
        checked_codepoints = set()
        for element in index.elements:
            if element.get("data-music-codepoint") and element.get("data-music-family") != family:
                raise ValueError("NON_SELECTED_NATIVE_MUSIC_TEXT_FONT")
        if self.reader is not None:
            self.reader.check([family + ".xml", "Liberation.css"])
        for element in index.elements:
            if local_name(element) != "use" or index.in_defs[element] or index.hidden[element]:
                continue
            href = element.get("href") or element.get("{http://www.w3.org/1999/xlink}href", "")
            match = re.fullmatch(r"#(E[0-9A-Fa-f]{3,5})(?:-[A-Za-z0-9_-]+)?", href)
            if match is None or href[1:] not in index.by_id:
                raise ValueError("UNRESOLVED_FONT_GLYPH_REFERENCE")
            codepoint = match[1].upper()
            if self.reader is not None and codepoint not in checked_codepoints:
                # A native read of a changed source is an integrity failure,
                # not an ordinary foreign-outline/domain rejection.
                self.reader.check([family + "/" + codepoint + ".xml"])
                checked_codepoints.add(codepoint)
            observed = glyph_fingerprint(index.by_id[href[1:]])
            if self._fingerprint(family, codepoint) != observed:
                raise ValueError(f"NON_SELECTED_FONT_USE:{selected_font}:{codepoint}")
            matches = [name for name in _FAMILIES if self._fingerprint(name, codepoint) == observed]
            shared += int(len(matches) > 1)
            uses += 1
            fingerprints[codepoint, observed] = matches
        empty_scope = text_only_tab_page(index,score,engraving,page_no) if not uses else None
        if not uses and empty_scope is None:
            raise ValueError("NO_AUDITABLE_FONT_USES")
        if self.reader is not None:
            self.reader.check([family + ".xml", "Liberation.css"]
                + [family + "/" + codepoint + ".xml" for codepoint, _ in fingerprints])
        return {**({'empty_music_scope':empty_scope} if empty_scope else {}),
                "method": "selected_effective_config_plus_resource_and_actual_geometry",
                "primary_font_id": selected_font, "referenced_use_count": uses,
                "primary_use_count": uses, "provider_use_count": 0,
                "non_provider_use_count": 0, "undeclared_use_count": 0,
                "unresolved_reference_count": 0, "ambiguous_use_count": 0,
                "shared_outline_use_count": shared,
                "physical_origin_observability": "unique_outline_or_config_corroborated_shared_outline",
                "attribution_limit": "identical outlines alone do not establish physical font origin",
                "effective_font": family, "configured_provider": effective_options.get("fontFallback"),
                "unique_glyph_fingerprint_count": len(fingerprints),
                "fingerprints": [{"codepoint": cp, "sha256": digest, "matching_resource_families": matches}
                                 for (cp, digest), matches in sorted(fingerprints.items())]}
