"""R5 publication extensions: all clean gates first; exact child product inventory."""
import hashlib
from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from score_data_generator.execution.quality_io import payload, record, require, same
from score_data_generator.execution.capture_products import build_child, staff_view_rows, target_payloads
from score_data_generator.visual.continuity import document_continuity
from score_data_generator.planning.capture_plan import capture_slot_id


def clean_preflight(root, score, parent, contexts, renders, budgets):
    from score_data_generator.execution.clean_page_quality import validate_page
    from score_data_generator.planning.breadth import observe_breadth

    qualification = contexts["text_outliner"].qualify(score.as_mapping(), parent.get('print_page_layout', parent.get("intent", {}).get("page_layout")))
    from .page_memory import capture_working_bytes
    working_estimate = 0
    largest_capture = 0
    for render in renders:
        font = render["font_id"]
        for page in render["pages"]:
            number = page["page_no"]
            width, height = page["raster_size"]
            require(width * height <= budgets["max_image_pixels"], "R5_ACTUAL_IMAGE_PIXEL_BUDGET")
            working_estimate += width * height * 22
            largest_capture = max(largest_capture, capture_working_bytes(width, height, parent.get("capture_specs", ())))
            require(working_estimate + largest_capture <= budgets["max_worker_buffer_bytes"],
                "R5_WORKER_BUFFER_ESTIMATE_BUDGET")
            context = {**contexts["pages"][(font, number)], "text_outliner": contexts["text_outliner"],
                "text_qualification": qualification, "text_page_audit": render["text_audit"]["pages"][number - 1]}
            validate_page(root / "fonts" / font, number, score, contexts["engraving_by_font"][font], context,
                page, render["provider_audit"]["pages"][number - 1], register_intent=parent["intent"].get("registers", []))
    breadth = observe_breadth(score, parent, {font: [contexts["pages"][(font, n)]
        for n in range(1, parent["page_count"] + 1)] for font in parent["fonts"]},
        engravings=contexts["engraving_by_font"])
    require(breadth["status"] == "PASSED", "REQUESTED_NOTATION_TARGET_UNSATISFIED",
        ",".join(breadth["missing_targets"] + breadth["register_failures"]))


def validate_products(stage, metadata, parent, score, plan, pages_by_font, engravings, contexts=None):
    from score_data_generator.supervision.staff_targets import clean_staff_targets
    from score_data_generator.execution.readability_quality import validate_clean_text_readability
    from score_data_generator.supervision.loader import load_staff_sample
    expected_paths, audits, documents, lyrics = ({'staff_view.jsonl'}, [], {}, {})
    children = {(r['font_id'], r['page_no'], capture_slot_id(r)): r for r in metadata['children']}
    consumed = set()
    for render in metadata['renders']:
        font, pages = (render['font_id'], pages_by_font[render['font_id']])
        document = document_continuity(score, engravings[font], pages)
        documents[font] = document
        doc_path = f'fonts/{font}/document.json'
        same(record(stage / doc_path), document, 'DOCUMENT_CONTINUITY_RECORD_MISMATCH')
        expected_paths.add(doc_path)
        for context, page in zip(pages, render['pages'], strict=True):
            number = page['page_no']
            require(page['raster_size'][0] * page['raster_size'][1] <= plan.content['budgets']['max_image_pixels'], 'R5_ACTUAL_IMAGE_PIXEL_BUDGET')
            audit = validate_clean_text_readability(context['index'])
            same(page.get('text_readability'), audit, 'R5_TEXT_READABILITY_MISMATCH')
            audits.append({'font_id': font, 'page_no': number, 'text_readability': audit})
            targets = context.get('staff_targets') or clean_staff_targets(context['index'], context['staff_truth'])
            prefix = f'fonts/{font}/page_{number:03d}.staff_targets'
            for name, data in target_payloads(targets).items():
                path = prefix + '/' + name
                require(payload(stage / path) == data, 'CLEAN_ACTUAL_STAFF_TARGET_MISMATCH')
                expected_paths.add(path)
            for slot in parent['capture_specs']:
                key = (font, number, capture_slot_id(slot))
                require(key in children, 'R5_MISSING_PLANNED_CAPTURE_CHILD')
                cached = contexts.get('capture_payloads', {}).get(key) if contexts else None
                if cached is None:
                    budget = {}
                    if slot.get('profile') == 'single-page-optics-v1':
                        from .page_memory import retained_clean_bytes
                        budget['max_working_bytes'] = plan.content['budgets']['max_worker_buffer_bytes'] - retained_clean_bytes(metadata['renders'])
                    row, values = build_child(payload(stage / f'fonts/{font}/raster/page_{number:03d}.png'), context['staff_truth'], context['visual_truth'], targets, parent, slot, font, number, plan.content['resource_binding'], document, **budget)
                    hashes = {name: hashlib.sha256(value).hexdigest() for name, value in values.items()}
                else:
                    row, hashes = cached
                same(children[key], row, 'R5_CAPTURE_ROLE_OR_LINEAGE_MISMATCH')
                for name, digest in hashes.items():
                    path = row['directory'] + '/' + name
                    require(hashlib.sha256(payload(stage / path)).hexdigest() == digest, 'R5_CAPTURE_PRODUCT_MISMATCH')
                    expected_paths.add(path)
                consumed.add(key)
    require(consumed == set(children), 'R5_UNPLANNED_CAPTURE_CHILD')
    rows = staff_view_rows(stage, metadata, parent)
    require(payload(stage / 'staff_view.jsonl') == b''.join((canonical_json_bytes(r) + b'\n' for r in rows)), 'R5_STAFF_VIEW_BINDING_MISMATCH')
    for row in rows:
        sample = load_staff_sample(stage, row)
        require(sample['training_admitted'] is False and sample['recognition_prediction'] is False, 'R5_INVALID_MODEL_OR_ADMISSION_CLAIM')
    require(sum(((stage / path).stat().st_size for path in expected_paths)) <= plan.content['budgets']['max_payload_bytes'], 'R5_PAYLOAD_BYTE_BUDGET')
    evidence = {'schema_version': 'omr_capture_staff_quality_v3', 'status': 'PASSED', 'staff_view_rows': len(rows), 'clean_targets': sum((len(p) for p in pages_by_font.values())), 'checked_capture_children': len(children), 'isolated_passes_per_clean': 2, 'validated_children_sha256': canonical_sha256(metadata['children']), 'text_readability': audits, 'document_sha256': {font: canonical_sha256(record(stage / f'fonts/{font}/document.json')) for font in parent['fonts']}, 'layout_attempts': sum((len(r.get('page_fit', r.get('layout'))['attempts']) for r in metadata['renders'])) if 'layout_candidates' in parent else 1, 'continuity': {font: {'chain_counts': doc['observed_chain_counts'], 'middle_page_chains': [c['relation_id'] for c in doc['chains'] if any((f['boundary_role'] == 'CONTINUE' and f['page_no'] == 2 for f in c['fragments'])) and max((f['page_no'] for f in c['fragments'])) >= 3]} for font, doc in documents.items()}, 'visible_staff_ink': 'NOT_COMPUTED', 'rendered_staff_contribution': 'NOT_COMPUTED', 'training_admitted': False, 'recognition_prediction': False}
    return (expected_paths, evidence)


def verify_capture_binding(metadata, parent):
    if "capture_specs" not in parent:
        return
    evidence = metadata.get("capture_quality", {})
    require(evidence.get("status") == "PASSED"
        and evidence.get("staff_view_rows") == sum(r["page_count"] for r in metadata["renders"]) + len(metadata["children"])
        and evidence.get("checked_capture_children") == len(metadata["children"])
        and evidence.get("validated_children_sha256") == canonical_sha256(metadata["children"])
        and metadata.get("quality", {}).get("validated_capture_sha256") == canonical_sha256(evidence),
        "PREPUBLICATION_CAPTURE_STAFF_BINDING_MISMATCH")
    current = [{"font_id": r["font_id"], "page_no": p["page_no"], "text_readability": p.get("text_readability")}
               for r in metadata["renders"] for p in r["pages"]]
    same(evidence["text_readability"], current, "PREPUBLICATION_R5_TEXT_GATE_BINDING")
