"""Small recorded-evidence filters and actual-image atlas; no image decoding."""
from __future__ import annotations

from collections import Counter
from html import escape
import json
from hashlib import sha256


def atlas_anchor(name, identity):
    return "notation-" + sha256((name + "\n" + identity).encode("utf-8")).hexdigest()[:20]


def _text(value):
    return escape(str(value), quote=True)


def _register(octave):
    return "below C3" if octave < 3 else f"C{octave}–B{octave}" if octave < 7 else "C7+"


def music_facets(semantic, *, density=None, observations=()):
    profile = semantic.get('polyphony') or {}
    policy = profile.get('policy', {})
    requested = {str(density if density is not None else semantic.get('complexity', 'not recorded'))}
    if policy:
        requested.add(policy['policy_id'])
    voices = {f"{len(semantic['voices'])} semantic voices"} if 'voices' in semantic else {'not recorded'}
    for actual in observations:
        if actual:
            voices.add(str(actual['page_window']['max_simultaneously_active_voices']) + ' simultaneously active on page')
    return {'density': requested, 'texture': {policy.get('texture', (semantic.get('phrase_plan') or {}).get('texture', 'not recorded'))}, 'tuplet': {':'.join(map(str, r['ratio'])) for r in semantic.get('relations', []) if r.get('kind') == 'tuplet' and r.get('ratio')} or {'none recorded'}, 'voice': voices}


def facets(semantic, metadata):
    """Filter only recorded semantic facts; absence is never labeled major/4/4."""
    notes = [note for event in semantic.get('events', ()) for note in event.get('notes', ())]
    notes += [note for group in semantic.get('grace_groups', ()) for note in group.get('notes', ())]
    pitched = [note for note in notes if 'written_pitch' in note]
    unpitched = any((note.get('sound_kind') == 'unpitched' for note in notes))
    declared_sounds = {staff.get('sound_kind') for staff in semantic.get('staves', ())}
    sound_kind = 'mixed' if {'pitched', 'unpitched'} <= declared_sounds else 'unpitched' if 'unpitched' in declared_sounds else 'mixed' if pitched and unpitched else 'unpitched' if unpitched else 'pitched'
    states = semantic.get('state_timeline', ())
    keys = {f"{row.get('key_fifths', 'not recorded')} / {row.get('key_mode', 'mode not recorded')}" for row in states}
    meters = {('+'.join(map(str, row['beat_groups'])) if 'beat_groups' in row else 'groups not recorded') + f" / {row.get('meter_unit', '?')} ({row.get('meter_count', '?')}/{row.get('meter_unit', '?')})" for row in states}
    navigation = semantic.get('navigation', {})
    nav = {row['kind'] for row in navigation.get('marks', ())}
    if navigation.get('repeats'):
        nav.add('repeat')
    if navigation.get('endings'):
        nav.add('ending')
    products = [metadata, *(row['metadata'] for row in metadata.get('score_views', ()))]
    children = [child for product in products for child in product.get('children', ())]
    instruments = semantic.get('instrumentation', {}).get('parts', semantic.get('parts', ()))
    tab = semantic.get('tablature')
    return {**music_facets(semantic, observations=[page.get('music_density') for product in products for render in product.get('renders', []) for page in render.get('pages', [])]), 'family': {semantic.get('family', metadata.get('family', 'not recorded'))}, 'split': {semantic.get('split', metadata.get('split', 'not recorded'))}, 'font': {row['font_id'] for row in metadata.get('renders', ())}, 'key_mode': {'unpitched / not applicable'} if unpitched and (not pitched) else keys or {'not recorded'}, 'meter_groups': meters or {'not recorded'}, 'written_register': {_register(note['written_pitch']['octave']) for note in pitched} or {'unpitched / not applicable' if unpitched else 'not recorded'}, 'sounding_register': {_register(note['sounding_midi'] // 12 - 1) for note in pitched} or {'unpitched / not applicable' if unpitched else 'not recorded'}, 'navigation': nav or {'none recorded'}, 'symbol': set(), 'part_count': {str(len(semantic.get('parts', ())))}, 'staff_group': {g['role'] + ':' + g['symbol'] for g in semantic.get('staff_groups', ())} or {'legacy topology'}, 'sound_kind': {sound_kind}, 'instrument': {row['instrument_id'] for row in instruments if 'instrument_id' in row} or {'not recorded'}, 'instrumentation': {semantic.get('instrumentation', {}).get('preset', 'legacy topology')}, 'notation_view': {tab['view_kind'] if tab else 'standard'} | {'tablature' if row['view_id'].startswith('tab_') else 'standard' for row in metadata.get('score_views', ())}, 'string_count': {str(len(row['open_midi'])) for row in (tab or {}).get('setups', ())} or {'not applicable'}, 'liquid_effect': {effect for child in children for effect, observation in child.get('paper_geometry_quality', {}).get('source_uv_actual_ink_intersections', {}).items() if observation['support_pixels'] > 0} or {'none observed'}, 'supervision': {child['supervision_disposition'] for child in children if 'supervision_disposition' in child} or {'historical / clean'}, 'capture_profile': {c['preset'] + ':' + c.get('severity', 'legacy') + ':' + c.get('view', 'legacy') for c in children} or {'clean_only'}}


def facet_attribute(values):
    return _text(json.dumps({key: sorted(value) for key, value in values.items()}, ensure_ascii=False))


def filters(all_facets):
    labels = {'family': 'Family', 'split': 'Split', 'font': 'Font', 'key_mode': 'Printed key / mode', 'density': 'Requested density', 'texture': 'Texture', 'tuplet': 'Source tuplet ratio', 'voice': 'Voices / actual page overlap', 'meter_groups': 'Beat groups / meter', 'written_register': 'Written spelling register', 'sounding_register': 'Sounding MIDI register', 'navigation': 'Navigation', 'symbol': 'Actual symbol', 'part_count': 'Part count', 'staff_group': 'Group / role', 'sound_kind': 'Sound kind', 'instrument': 'Instrument', 'instrumentation': 'Declared ensemble', 'notation_view': 'Standard / TAB products', 'string_count': 'TAB string count', 'liquid_effect': 'Observed liquid effect', 'supervision': 'Supervision disposition', 'capture_profile': 'Capture / severity / view'}
    controls = []
    for key, label in labels.items():
        options = sorted({value for values in all_facets for value in values[key]})
        controls.append(f'<label>{label}<select data-filter="{key}"><option value="">All</option>' + ''.join((f'<option value="{_text(value)}">{_text(value)}</option>' for value in options)) + '</select></label>')
    return '<div class="filters">' + ''.join(controls) + '</div><p id="filter-count" aria-live="polite"></p>'


FILTER_SCRIPT = """<script type="module">
const selectors = [...document.querySelectorAll('[data-filter]')];
function applyFilters(){
  let count=0;
  for(const sample of document.querySelectorAll('section[data-facets]')){
    const values=JSON.parse(sample.dataset.facets);
    sample.hidden=selectors.some(s=>s.value && !values[s.dataset.filter].includes(s.value));
    if(!sample.hidden) count++;
  }
  document.getElementById('filter-count').textContent=count+' recorded parent(s) match';
}
selectors.forEach(s=>s.addEventListener('change',applyFilters));applyFilters();
function revealAnchor(){
  const target=document.getElementById(decodeURIComponent(location.hash.slice(1)));
  if(!target) return;
  selectors.forEach(s=>s.value='');applyFilters();
  for(let p=target.parentElement;p;p=p.parentElement){if(p.tagName==='DETAILS') p.open=true;p.hidden=false;}
  target.scrollIntoView({block:'start'});
}
window.addEventListener('hashchange',revealAnchor);revealAnchor();
</script>"""


def support_matrix(result, table):
    """Keep declared implementation scope distinct from observed parent quotas."""
    from score_data_generator.notation.registry import control_vocabulary, REGISTRY_VERSION
    coverage = result.get('coverage', {})
    recorded = coverage.get('notation')
    notation = recorded or {}
    counts = notation.get('parent_target_counts', {})
    quotas = notation.get('target_quotas', {})
    debt = notation.get('coverage_debt', {})
    catalog = []
    for spec in control_vocabulary(include_percussion=True, include_piano_marks=True, include_opt_in=True):
        count = counts.get(spec.feature_key, 0) if recorded is not None else 'not recorded'
        observed = 'ZERO ACCEPTED PARENTS — not observed verification' if count == 0 else 'recorded accepted parents' if type(count) is int else 'historical observation not recorded'
        catalog.append((spec.feature_key, 'common request' if spec.common_request else 'specialized request', spec.request_scope + ' / ' + ', '.join(spec.attachments), spec.mei_tag, spec.native_class + ' / ' + spec.geometry_role, spec.performance_policy, count, observed))
    targets = sorted(set(quotas) | set(counts) | set(debt))
    rows = [(key, quotas.get(key, 'no quota'), counts.get(key, 0), debt.get(key, {}).get('missing_parents', 0), 'DEBT REMAINING' if key in debt else 'recorded quota met' if key in quotas else 'observed without quota') for key in targets]
    count_keys = ('distinct_composition_parents', 'composition_pages', 'font_render_variants', 'clean_page_images', 'degraded_images', 'auxiliary_masks', 'total_images')
    summary = [(key, coverage[key]) for key in count_keys if key in coverage]
    passed = [row['metadata'] for row in result.get('outcomes', {}).values() if row['status'] == 'PASSED']
    for label, values in (('unique metrical semantic notes', [p.get('music', {}).get('note_count') for p in passed]), ('unique grace semantic notes', [p.get('breadth', {}).get('semantic', {}).get('grace_note_count') for p in passed]), ('rendered noteheads (fonts/pages; includes grace)', [page.get('noteheads') for p in passed for r in p.get('renders', ()) for page in r['pages']]), ('actual relation fragments (fonts/pages)', [page.get('relation_fragment_count') for p in passed for r in p.get('renders', ()) for page in r['pages']])):
        summary.append((label, sum(values) if values and all((type(v) is int for v in values)) else 'not recorded'))
    return f'<details><summary>Bounded notation support matrix, accepted counts, and quota debt</summary><p>Current registry: {_text(REGISTRY_VERSION)}. This is a bounded CMN implementation catalog, not all SMuFL. Semantic / MEI / native-gate columns describe the registered implementation surface; only the separate accepted-parent count is recorded observation. Zero accepted parents must not be read as native/font verification. Performance NOT_COMPUTED remains explicit.</p>' + table(('Feature', 'Request surface', 'Applicability / attachment', 'MEI tag', 'Actual-gate class / geometry', 'Performance policy', 'Accepted distinct parents', 'Observation status'), catalog) + '<h3>All measured targets, including navigation, rhythm, register, and layout</h3>' + table(('Target', 'Required parents', 'Accepted distinct parents', 'Missing parents', 'Recorded disposition'), rows) + '<h3>Separate recorded counts</h3>' + table(('Count unit', 'Value'), summary) + '</details>'


def breadth_table(metadata, table):
    breadth = metadata.get("breadth", {})
    rows = []
    for target, state in sorted(breadth.get("targets", {}).items()):
        if not isinstance(state, dict):
            continue
        rows.append((target, *(state.get(key, "not recorded") for key in
            ("requested", "emitted", "aligned", "accepted", "coverage_debt"))))
    if not rows and breadth.get("requested_targets"):
        accepted = set(breadth.get("accepted_feature_keys", ()))
        missing = set(breadth.get("missing_targets", ()))
        semantic = set(breadth.get("semantic", {}).get("feature_keys", ()))
        fonts = breadth.get("fonts", {})
        rows = [(target, True, target in semantic,
                 ", ".join(font + ":" + str(target in value.get("feature_keys", ())) for font, value in sorted(fonts.items()))
                 or "not recorded", target in accepted, target in missing) for target in breadth["requested_targets"]]
    if not rows:
        return '<p>Requested / emitted / aligned / accepted / coverage debt: not recorded in this historical metadata.</p>'
    result = '<p>Emitted means derived semantic-score features, not requested flags. Aligned is selected-font evidence from the shared actual SVG state/note join and strict control-glyph checks. Accepted requires all selected fonts. This view does not re-run those checks.</p>'
    result += table(("Target", "Requested", "Emitted (semantic)", "Aligned (per font)", "Accepted", "Coverage debt"), rows)
    semantic = breadth.get("semantic", {})
    selected = ("written_min", "written_max", "sounding_min", "sounding_max", "written_bins", "sounding_bins",
                "metrical_note_count", "grace_note_count", "chord_cardinalities", "rest_bases", "grace_group_sizes", "tremolo_strokes")
    result += '<details><summary>Recorded notation and register breadth / traversal</summary>' + table(
        ("Semantic recorded measure", "Value"), [(key, semantic[key]) for key in selected if key in semantic])
    traversal = semantic.get("traversal", breadth.get("traversal"))
    if traversal is not None:
        result += '<pre>' + _text(json.dumps(traversal, indent=2, ensure_ascii=False)) + '</pre>'
    for font, evidence in sorted(breadth.get("fonts", {}).items()):
        result += f'<h4>{_text(font)} actual recorded geometry / alignment</h4>' + table(
            ("Measure", "Value"), sorted(evidence.items()))
    return result + '</details>'


def ledger_table(staff, table):
    ledger = staff.get("ledger_alignment")
    if ledger is None:
        return '<p>Explicit ledger ink-to-note linkage: not recorded in this historical staff truth.</p>'
    rows = [(row["visual_id"], row.get("ink_role", "not recorded"), row.get("side"), row.get("ledger_depth"), row.get("staff_step"),
             ", ".join(row["tone_ids"]), ", ".join(row.get("event_ids", ())),
             row["geometry"].get("kind"), row["geometry"].get("frame")) for row in ledger["unique_ink"]]
    summary = table(("Ledger recorded count", "Value"), sorted(ledger["summary"].items()))
    return summary + table(("Unique ink ID", "Ink role", "Side", "Depth", "Staff step", "Tone links", "Event links", "Geometry", "Frame"), rows)


def relation_counts(visual):
    rows = Counter(row["kind"] for row in visual["relations"])
    fragments = Counter()
    for relation in visual["relations"]:
        fragments[relation["kind"]] += len(relation["fragments"])
    return [(kind, count, fragments[kind]) for kind, count in sorted(rows.items())]


def atlas_candidates(visual, staff=None):
    """One visible primitive/fragment per emitted feature; no requested-only cells."""
    found = set()
    ledger_roles = {row['visual_id']: row.get('ink_role', 'not recorded') for row in (staff or {}).get('ledger_alignment', {}).get('unique_ink', ())}
    for obj in visual['objects']:
        name = obj.get('class_key', obj.get('ontology_id', 'unknown'))
        if obj['visual_id'] in ledger_roles:
            name += ' / ' + ledger_roles[obj['visual_id']]
        if name in found:
            continue
        found.add(name)
        yield (name, 'object', obj['visual_id'], obj['geometry'])
    for relation in visual['relations']:
        name = 'relation / ' + relation.get('notation_feature_key', relation['kind'])
        if relation['kind'] == 'fingering':
            name += ' / ' + str(relation.get('piano_mark_owner', {}).get('hand', 'hand not recorded'))
        if relation.get('span') is not None:
            span = relation['span']
            name += ' / ' + str(span.get('direction') or 'ornament')
            for fragment in relation['fragments']:
                detailed = name + ' / ' + str(fragment.get('boundary_role', fragment.get('role', fragment.get('continuation_role', 'fragment'))))
                detailed += ' / page ' + str(fragment.get('page_no')) + ' / ' + str(fragment.get('system_id'))
                yield (detailed, 'fragment', fragment['fragment_id'], fragment['geometry'])
            continue
        if name in found or not relation['fragments']:
            continue
        found.add(name)
        fragment = relation['fragments'][0]
        yield (name, 'fragment', fragment['fragment_id'], fragment['geometry'])
    for field in ('time_controls', 'staff_groups', 'harmonies', 'printed_tokens'):
        for row in visual.get(field, ()):
            if field == 'time_controls':
                name = 'time / ' + row['kind'] + ' / ' + row['displayed_text']
                metronome = row.get('metronome_glyph', {})
                if metronome.get('status') == 'PASSED':
                    name += ' / beat 1/' + str(metronome['beat_unit']) + ' dots=' + str(metronome['beat_dots'])
            elif field == 'staff_groups':
                name = 'group / ' + row['role'] + ' / ' + row['symbol']
            elif field == 'harmonies':
                name = 'harmony / ' + row['displayed_text']
            else:
                name = 'printed / ' + row['kind'] + ' / ' + str(row['measure_count']) + ' measures'
            if name in found or row.get('source_alignment') != 'PASSED':
                continue
            fragment = next((f for f in row['fragments'] if f['geometry'].get('kind') != 'NOT_COMPUTED'), None)
            if fragment is not None:
                found.add(name)
                yield (name, field, fragment['fragment_id'], fragment['geometry'])


def atlas_card(name, kind, identity, variants, destination, link, geometry, number, *, sources=()):
    """SVG viewBox cropping references the existing page, not copied crop pixels."""
    panels = []
    for label, image, visual in variants:
        if kind == "object":
            matches = [(row, row) for row in visual["objects"] if row["visual_id"] == identity]
        elif kind in {"time_controls", "staff_groups", "harmonies", "printed_tokens"}:
            matches = [(row, fragment) for row in visual.get(kind, ()) for fragment in row["fragments"]
                       if fragment["fragment_id"] == identity]
        else:
            matches = [(relation, row) for relation in visual["relations"] for row in relation["fragments"] if row["fragment_id"] == identity]
        if len(matches) != 1 or matches[0][1]["geometry"].get("kind") == "NOT_COMPUTED":
            panels.append(f'<p>{_text(label)}: actual geometry not recorded.</p>')
            continue
        source, fragment = matches[0]
        shape = fragment["geometry"]
        width, height = visual["raster_size"]
        x0, y0, x1, y1 = shape["bbox_xyxy"]
        left, top = max(0, x0 - 6), max(0, y0 - 6)
        right, bottom = min(width, x1 + 6), min(height, y1 + 6)
        if right <= left or bottom <= top:
            panels.append(f'<p>{_text(label)}: geometry outside page.</p>')
            continue
        href = _text(link(image, destination))
        owner = {**source, **fragment, **source.get("piano_mark_owner", {})}
        ownership = "; ".join(key + ": " + str(owner[key]) for key in (
            "relation_id", "harmony_id", "token_id", "source_svg_id", "kind", "value", "displayed_text",
            "part_id", "semantic_staff_id", "display_staff_id", "voice_id", "hand", "event_ids", "note_ids",
            "semantic_event_ids", "tone_ids", "source_measure_ids", "source_event_ids", "performance_policy",
            "actual_direction", "actual_arrow", "observed_glyphs", "shape_numbers", "span", "span_owner",
            "expression_owner", "boundary_role", "span_components", "endpoint_pitch", "label_region_ids",
            "continuation_role", "role", "system_id", "page_no") if key in owner and owner[key] is not None)
        metronome = source.get("metronome_glyph", {})
        if metronome.get("status") == "PASSED":
            beat = {k: metronome[k] for k in ("beat_unit", "beat_dots", "codepoint", "source_control_id", "quarter_equivalent_bpm") if k in metronome}
            beat["actual_dot_codepoints"] = [dot["codepoint"] for dot in metronome.get("dot_glyphs", ())]
            ownership += "; actual metronome: " + str(beat)
        if "display_spelling" in source:
            concert = {k: source[k] for k in ("root_step", "root_alter", "bass_step", "bass_alter") if k in source}
            ownership += "; source harmony spelling: " + str(concert) + "; printed harmony spelling: " + str(source["display_spelling"])
        panels.append(f'<div><a href="{href}">{_text(label)} source page</a>'
            f'<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{_text(name)} {_text(label)} actual crop" '
            f'viewBox="{number(left)} {number(top)} {number(right-left)} {number(bottom-top)}">'
            f'<image href="{href}" width="{number(width)}" height="{number(height)}"/>'
            + geometry(shape, "#175cd3", identity) + '</svg>'
            f'<small>{_text(shape.get("kind"))} / {_text(shape.get("frame"))} / {_text(shape.get("scope", "not recorded"))}</small>'
            f'<p><small>{_text(ownership)}</small></p></div>')
    links = ' · '.join(f'<a href="{_text(link(path, destination))}">{_text(label)}</a>' for label, path in sources)
    anchor = atlas_anchor(name, identity)
    return (f'<article class="atlas-card" id="{anchor}"><h4><a href="#{anchor}">{_text(name)}</a></h4><code>{_text(identity)}</code><p>{links}</p><div class="atlas-variants">'
        + ''.join(panels) + '</div></article>')
