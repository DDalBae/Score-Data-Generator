"""Read-only accepted run-store adapter; no generator or native imports."""
from __future__ import annotations
from score_data_generator.contracts.score_schema import score_profile
from copy import deepcopy

from .contract import (MASK_ROLES, canonical_digest, digest, portable_text,
                       read_file, read_json, relative, require, root_directory)
from score_data_generator.filesystem.safety import files as tree_files, safe_parts


class RunSource:
    def __init__(self, root, parent_ids=None):
        self.root = root_directory(root)
        from score_data_generator.contracts.json_codec import parse_json_strict
        self.snapshots = {}
        def metadata(name):
            value = read_file(self.root, name)
            self.snapshots[name] = digest(value)
            if name == "RUN.json":
                self._owner_payload_utf8 = value.decode("utf8")
            return parse_json_strict(value)
        owner = metadata("RUN.json")
        self.plan = owner["plan"]
        if "print_allocation" in self.plan:
            from .print_allocation import validate_run_allocation
            validate_run_allocation(self.plan)
        self.result = metadata("run_result.json")
        from score_data_generator.contracts.host_profile import validate_host_runtime
        binding = self.result.get("execution_binding", {})
        validate_host_runtime(self.plan.get("resource_binding", {}), binding.get("runtime_identity", {}))
        require(self.result["plan_id"] == self.plan["plan_id"], "SOURCE_PLAN_BINDING")
        journal = metadata("OUTCOMES.json")
        require(journal.get("journal_sha256") == canonical_digest({k: v for k, v in journal.items()
                if k != "journal_sha256"}), "SOURCE_JOURNAL_DIGEST")
        require(journal["plan_id"] == self.plan["plan_id"] and journal["outcomes"] == self.result["outcomes"],
                "SOURCE_JOURNAL_RESULT_MISMATCH")
        from .quartet_authority import validate_run_owner
        validate_run_owner(owner, self.result, journal)
        from .instrumental_authority import validate_run_owner as validate_instrumental_owner
        validate_instrumental_owner(owner, self.result, journal)
        from .harmony_source_authority import validate_run_owner as validate_harmony_run_owner
        validate_harmony_run_owner(owner, self.result, journal)
        from .composition_source_authority import validate_run_owner as validate_composition_run_owner
        validate_composition_run_owner(owner, self.result, journal)
        from .document_authority import validate_run_owner as validate_document_owner
        validate_document_owner(owner, self.result, journal)
        accepted = [p for p in self.plan["parents"] if self.result["outcomes"].get(p["score_id"], {}).get("status") == "PASSED"]
        if parent_ids is not None:
            require(len(parent_ids) == len(set(parent_ids)), "DUPLICATE_REQUESTED_PARENT")
            require(set(parent_ids) <= {p["score_id"] for p in accepted}, "REQUESTED_PARENT_NOT_ACCEPTED")
            accepted = [p for p in accepted if p["score_id"] in parent_ids]
        require(bool(accepted), "NO_ACCEPTED_PARENTS")
        self.selected = accepted
        self.files, self.parents, self.rows = {}, [], []

    def add(self, base, path, inventory):
        safe_parts(path, "source product role")
        require(path in inventory, "MISSING_ACCEPTED_ROLE")
        logical = base + "/" + path
        item = inventory[path]
        extension = path.rsplit(".", 1)[-1]
        require(extension in {"json", "mei", "png"}, "FORBIDDEN_PAYLOAD_TYPE")
        media = {"json": "application/json", "mei": "application/mei+xml", "png": "image/png"}[extension]
        existing = self.files.get(logical)
        descriptor = {"path": logical, "size_bytes": item["size_bytes"], "sha256": item["sha256"], "media_type": media}
        require(existing is None or existing == descriptor, "DUPLICATE_PAYLOAD_BINDING")
        self.files[logical] = descriptor
        return logical

    def read_payload(self, path):
        return read_file(self.root, path)

    def collect(self, *, _capture_calculations=None):
        from .validation_session import ValidationSession, source_validation_scope
        fingerprints = {}
        for parent in self.selected:
            identity = parent["score_id"]
            require(len(safe_parts(identity, "source parent")) == 1, "PARENT_ID")
            base = "samples/" + identity
            record = read_json(self.root, base + "/SUCCESS.json")
            require(record.get("schema_version") == "omr_active_sample_success_v1", "SOURCE_SUCCESS_SCHEMA")
            require(record.get("sample_id") == identity and record.get("plan_id") == self.plan["plan_id"], "SOURCE_SUCCESS_IDENTITY")
            require(record["record_sha256"] == canonical_digest({k: v for k, v in record.items() if k != "record_sha256"}), "SOURCE_SUCCESS_DIGEST")
            outcome = self.result["outcomes"][identity]
            metadata = record["metadata"]
            from score_data_generator.contracts.execution_budget import payload_limit
            if metadata.get('payload_admission') is not None:
                admission_raw = read_file(self.root, 'PAYLOAD_ADMISSION.json')
                from score_data_generator.contracts.json_codec import parse_json_strict
                require(parse_json_strict(admission_raw) == metadata['payload_admission'],
                    'SOURCE_PAYLOAD_ADMISSION_BINDING')
                self.snapshots['PAYLOAD_ADMISSION.json'] = digest(admission_raw)
            if metadata.get('payload_admission') is not None:
                admitted = payload_limit(self.plan, metadata['payload_admission'])
                require(sum(r['size_bytes'] for r in record['files']) <= admitted,
                    'SOURCE_ACTUAL_PAYLOAD_ADMISSION')
            require(outcome["record_sha256"] == record["record_sha256"] and outcome["metadata"] == metadata, "SOURCE_OUTCOME_SUCCESS_BINDING")
            require(metadata["quality"]["status"] == "PASSED" and metadata.get("training_admitted") is False,
                    "SOURCE_NOT_DEVELOPMENT_ACCEPTED")
            require(metadata["quality"]["validated_payload_sha256"] == record["content_sha256"], "SOURCE_QUALITY_CONTENT_BINDING")
            require(metadata["split"] == parent["split"] and metadata["split_family"] == identity, "SOURCE_SPLIT_BINDING")
            fingerprint = metadata["semantic_fingerprint"]
            require(fingerprint not in fingerprints or fingerprints[fingerprint] == parent["split"], "CROSS_SPLIT_SEMANTIC_DUPLICATE")
            fingerprints[fingerprint] = parent["split"]
            inventory = {item["path"]: item for item in record["files"]}
            require(len(inventory) == len(record["files"]) and record["content_sha256"] == canonical_digest(record["files"]), "SOURCE_INVENTORY_DIGEST")
            actual = sorted(path.relative_to(relative(self.root, base)).as_posix()
                            for path in tree_files(relative(self.root, base)) if path != relative(self.root, base) / "SUCCESS.json")
            require(actual == sorted(inventory), "SOURCE_INVENTORY_MEMBERSHIP")
            session = ValidationSession()
            namespace = object()
            def payload(path):
                return session.payload(namespace, path, inventory[path],
                    lambda item: read_file(self.root, base + "/" + item), code="SOURCE_PAYLOAD_CONTENT")
            for path in inventory:
                payload(path)
            with source_validation_scope(session):
                self._parent(parent, base, metadata, inventory, record,
                    lambda path: session.json(payload(path), portable=False), payload)
            if _capture_calculations is not None:
                session.transfer_voicing_calculations(_capture_calculations)
        self.files = dict(sorted(self.files.items()))
        return self

    def _parent(self, parent, base, metadata, inventory, record, json, payload=None):
        add = lambda path: self.add(base, path, inventory)
        semantic = json("semantic.json")
        require(semantic["score_id"] == parent["score_id"] and semantic["split"] == parent["split"], "SOURCE_SEMANTIC_LINEAGE")
        from .meter_timeline import validate_requested_meter_timeline, validate_origin_meter_timeline
        intent = parent.get("intent", {})
        from .piano_display import validate_requested as validate_display
        validate_display(semantic, semantic, intent.get('page_layout', {}).get('piano_display'))
        from .piano_layout import validate_requested_layout, validate_origin_layout
        layout_request = intent.get("piano_layout")
        validate_requested_layout(semantic, semantic, layout_request)
        if "piano_layout" in intent:
            validate_origin_layout({"algorithms": self.plan["algorithms"]},
                [{"source_piano_layout": layout_request,
                    **({"source_composition": parent["composition"]} if "composition" in parent else {})}])
        from .measure_repeats import validate_requested_repeats, validate_origin_repeats
        repeat_request = intent.get("measure_repeats")
        validate_requested_repeats(semantic, semantic, repeat_request)
        if "measure_repeats" in intent:
            validate_origin_repeats({"algorithms": self.plan["algorithms"]},
                [{"source_measure_repeats": repeat_request}])
        from .beat_repeats import validate_requested_repeats as validate_requested_beat_repeats
        from .beat_repeats import validate_origin_repeats as validate_origin_beat_repeats
        beat_repeat_request = intent.get("beat_repeats")
        validate_requested_beat_repeats(semantic, semantic, beat_repeat_request)
        from .rhythm_slash import validate_requested as validate_requested_rhythm_slash
        rhythm_slash_request = intent.get("rhythm_slash")
        validate_requested_rhythm_slash(semantic, semantic, rhythm_slash_request)
        from .register_plan import validate_requested as validate_register
        validate_register(semantic, semantic, intent.get('register_plan'))
        from .score_variation import validate_requested as validate_variation
        validate_variation(semantic, semantic, intent.get('score_variation'))
        from .piano_hand import validate_requested as validate_hands
        validate_hands(semantic, semantic, intent.get('piano_hand_plan'))
        from .fingering import validate_requested as validate_fingers
        validate_fingers(semantic, semantic, intent.get('fingering_plan'))
        from .ossia import validate_requested as validate_ossia
        validate_ossia(semantic, semantic, intent.get('ossia_plan'))
        from .ensemble_context import validate_requested as validate_ensemble
        validate_ensemble(semantic, semantic, intent.get('ensemble_context'))
        if "beat_repeats" in intent:
            validate_origin_beat_repeats({"algorithms": self.plan["algorithms"]},
                [{"source_beat_repeats": beat_repeat_request}])
        grammar = intent.get("grammar")
        meter_request = None
        if type(grammar) is dict and "meter_timeline" in grammar:
            meter_request = {"policy": grammar["meter_timeline"],
                "initial_meter": [intent.get("meter_count"), intent.get("meter_unit")],
                "measure_count": intent.get("measure_count")}
            if grammar["meter_timeline"]["policy_id"] in {"bar-meter-timeline-v2", "bar-meter-timeline-v3", "segmented-meter-timeline-v1"}:
                meter_request["initial_groups"] = deepcopy(grammar["beat_groups"])
            from score_data_generator.notation.sectional_form import selected_v2
            if selected_v2(grammar):
                meter_request['section_form'] = deepcopy(grammar['section_form'])
        validate_requested_meter_timeline(semantic, semantic, meter_request)
        if meter_request is not None:
            validate_origin_meter_timeline({"algorithms": self.plan["algorithms"]},
                [{"source_meter_timeline": meter_request,
                    **({"source_composition": parent["composition"]} if "composition" in parent else {})}])
        polyphony_policy = parent.get("intent", {}).get("polyphony")
        from .music_density import requested as wants_density
        density_requested = wants_density(semantic)
        require((semantic.get('polyphony') is not None) == (polyphony_policy is not None), "SOURCE_POLYPHONY_REQUEST_BINDING")
        if polyphony_policy is not None:
            require(semantic["polyphony"].get("policy") == polyphony_policy, "SOURCE_POLYPHONY_POLICY_BINDING")
        from .accompaniment_patterns import validate_origin_accompaniment, validate_requested_metered_continuity
        from score_data_generator.notation.accompaniment_patterns import POLICIES, METERED_POLICY
        metered_continuity = (grammar["continuity"] if type(polyphony_policy) is dict
            and polyphony_policy.get("policy_id") == METERED_POLICY else None)
        validate_requested_metered_continuity(semantic, semantic, metered_continuity)
        if type(polyphony_policy) is dict and polyphony_policy.get("policy_id") in POLICIES:
            validate_origin_accompaniment({"algorithms": self.plan["algorithms"]},
                [{"source_polyphony_policy": polyphony_policy,
                    **({'source_score_variation': intent['score_variation']} if 'score_variation' in intent else {}),
                    **({"source_composition": parent["composition"]} if "composition" in parent else {}),
                    **({'source_voicing': intent['voicing']} if 'voicing' in intent else {}),
                    **({"source_metered_continuity": metered_continuity} if metered_continuity is not None else {})}])
        band_policy = parent.get("intent", {}).get("rhythm_section")
        band_request = None if band_policy is None else {"policy": band_policy, "density": parent["complexity"]}
        from .rhythm_section import validate_requested_band
        validate_requested_band(semantic, semantic, band_request)
        pedal_request=parent.get("intent",{}).get("repedal")
        from .pedal_timeline import validate_requested_pedal
        validate_requested_pedal(semantic,semantic,pedal_request)
        percussion_request = parent.get('intent',{}).get('pattern_policy',{}).get('technique_plan')
        from .percussion_techniques import validate_requested as validate_percussion_techniques
        validate_percussion_techniques(semantic, percussion_request)
        fretted_request = parent.get('intent',{}).get('tablature')
        fretted_request = fretted_request if fretted_request and fretted_request.get('policy_id')=='modern-string-tab-v2' else None
        from .fretted_source import validate_requested as validate_fretted_request
        validate_fretted_request(semantic, fretted_request)
        harmony_request = parent.get("intent", {}).get("harmony", {})
        nonfunctional = intent.get('schema_version') == 'sdg_musical_intent' and 'composition_strategy' in intent
        require(type(harmony_request) is dict or nonfunctional and harmony_request is None,
            "SOURCE_HARMONY_REQUEST_TYPE")
        from score_data_generator.notation.structured_harmony import SUPPORTED_POLICIES, EXTENSIONS_POLICY
        harmony_request = harmony_request if (harmony_request or {}).get("policy_id") in SUPPORTED_POLICIES else None
        from .structured_harmony import validate_requested_harmony
        validate_requested_harmony(semantic, semantic, harmony_request)
        authority_parent = {"parent_id": parent["score_id"],
            **({"source_composition": parent["composition"], "source_engraving_key": parent["engraving_key"]}
                if "composition" in parent else {}),
            **({"source_piano_layout": layout_request} if "piano_layout" in intent else {}),
            **({'source_harmony_response': intent['harmony_response']} if 'harmony_response' in intent else {}),
            **({'source_harmony_bass': intent['harmony_bass']} if 'harmony_bass' in intent else {}),
            **({'source_voicing': intent['voicing']} if 'voicing' in intent else {}),
            **({'source_pitch_motion': intent['pitch_motion']} if 'pitch_motion' in intent else {}),
            **({'source_register_plan': intent['register_plan']} if 'register_plan' in intent else {}),
            **({'source_score_variation': intent['score_variation']} if 'score_variation' in intent else {}),
            **({'source_piano_hand_plan': intent['piano_hand_plan']} if 'piano_hand_plan' in intent else {}),
            **({'source_fingering_plan': intent['fingering_plan']} if 'fingering_plan' in intent else {}),
            **({'source_ossia_plan': intent['ossia_plan']} if 'ossia_plan' in intent else {}),
            **({'source_percussion_technique_request': percussion_request} if percussion_request is not None else {}),
            **({'source_phrase_distribution': intent['phrase_distribution']} if 'phrase_distribution' in intent else {}),
            **({'source_rhythm_slash': intent['rhythm_slash']} if 'rhythm_slash' in intent else {}),
            **({'source_tempo_timeline': intent['tempo_timeline']} if 'tempo_timeline' in intent else {})}
        if "composition" in parent or 'harmony_response' in intent or 'harmony_response' in semantic or 'harmony_bass' in intent or 'harmony_bass' in semantic or 'tempo_timeline' in intent or 'tempo_timeline' in semantic or 'voicing' in intent or 'voicing' in semantic or 'pitch_motion' in intent or 'pitch_motion' in semantic:
            from .composition_source_authority import validate_sample_authority
            validate_sample_authority(self.identity(), authority_parent, semantic)
        if harmony_request is not None and harmony_request["policy_id"] == EXTENSIONS_POLICY:
            from .harmony_source_authority import validate_sample_authority
            validate_sample_authority(self.identity(), {**authority_parent,
                "source_structured_harmony": harmony_request}, semantic)
            require(payload is not None and not metadata.get("score_views"), "SOURCE_HARMONY_MEI_AUTHORITY_REQUIRED")
            from .harmony_mei import validate_harmony_mei
            for render in metadata["renders"]:
                from .state_display import algorithm_version
                from score_data_generator.contracts.json_codec import parse_json_strict
                engraving = (parse_json_strict(payload('fonts/'+render['font_id']+'/engraving.json'))
                    if algorithm_version(self.plan['algorithms']) else None)
                validate_harmony_mei(semantic, payload("fonts/" + render["font_id"] + "/score.mei"), engraving=engraving)
        elif ('harmony_response' in semantic or 'harmony_bass' in semantic
                or (harmony_request or {}).get('policy_id') == 'structured-harmony-timeline-v1'):
            require(payload is not None and (not metadata.get('score_views')
                or (harmony_request or {}).get('policy_id') == 'structured-harmony-timeline-v1'), 'SOURCE_RESPONSE_MEI_REQUIRED')
            from .harmony_mei import validate_harmony_mei
            for render in metadata['renders']:
                from .state_display import algorithm_version
                from score_data_generator.contracts.json_codec import parse_json_strict
                engraving = (parse_json_strict(payload('fonts/'+render['font_id']+'/engraving.json'))
                    if algorithm_version(self.plan['algorithms']) else None)
                validate_harmony_mei(semantic, payload('fonts/' + render['font_id'] + '/score.mei'), engraving=engraving)
        interaction_request = parent.get("intent", {}).get("ensemble_interaction")
        from .ensemble_interaction import validate_requested_interaction
        validate_requested_interaction(semantic, semantic, interaction_request)
        if interaction_request is not None:
            from .quartet_authority import validate_sample_authority
            validate_sample_authority(self.identity(), {"parent_id": parent["score_id"],
                "source_ensemble_interaction_request": interaction_request}, semantic)
        from .instrumental_authority import planned as instrumental_planned, validate_sample_authority as validate_instrumental_sample
        if instrumental_planned(parent):
            from score_data_generator.notation.instrumental_views import POLICY as instrumental_policy
            validate_instrumental_sample(self.identity(), {'parent_id':parent['score_id'],
                'source_view_bundle_policy':{'policy_id':instrumental_policy}}, semantic)
        view_id = "full_score" if score_profile(semantic) == "musical" else None
        rendered = self._renders(parent, metadata, add, view_id)
        views = []
        for view in metadata.get("score_views", []):
            require(set(view) == {"view_id", "directory", "semantic", "part_order", "metadata"}, "SOURCE_VIEW_SCHEMA")
            directory = view["directory"]
            require(directory == "views/" + view["view_id"] and view["semantic"] == directory + "/semantic.json", "SOURCE_VIEW_PATH")
            projected = json(view["semantic"])
            validate_requested_repeats(semantic, projected, repeat_request)
            validate_requested_beat_repeats(semantic, projected, beat_repeat_request)
            validate_requested_meter_timeline(semantic, projected, meter_request)
            require(projected.get("polyphony") == semantic.get("polyphony"), "SOURCE_POLYPHONY_VIEW_BINDING")
            validate_requested_band(semantic, projected, band_request)
            validate_requested_pedal(semantic,projected,pedal_request)
            validate_requested_harmony(semantic, projected, harmony_request)
            if (harmony_request or {}).get('policy_id') == 'structured-harmony-timeline-v1':
                from .harmony_mei import validate_harmony_mei
                from score_data_generator.contracts.json_codec import parse_json_strict
                require(payload is not None, 'SOURCE_TIMELINE_VIEW_MEI_REQUIRED')
                for render in view['metadata']['renders']:
                    view_font_base = directory + '/fonts/' + render['font_id']
                    validate_harmony_mei(projected, payload(view_font_base + '/score.mei'),
                        engraving=parse_json_strict(payload(view_font_base + '/engraving.json')))
            validate_requested_interaction(semantic, projected, interaction_request)
            from .views_graph import validate_source_projection
            projection = validate_source_projection(semantic, projected)
            require(projection["view_id"] == view["view_id"] and view["part_order"] == [p["part_id"] for p in projected["parts"]], "SOURCE_VIEW_BINDING")
            view_add = lambda path, directory=directory: add(directory + "/" + path)
            views.append({"view_id": view["view_id"], "semantic": add(view["semantic"]),
                "part_order": view["part_order"], "renders": self._renders(parent, view["metadata"], view_add, view["view_id"])})
            planned = [v for v in parent.get("score_views", []) if v["view_id"] == view["view_id"]]
            require(len(planned) == 1, "SOURCE_PLANNED_VIEW_MEMBERSHIP")
            from .part_cue_overlay import validate_requested as validate_cue_requested
            validate_cue_requested(semantic, projected, planned[0].get('cue_overlay'))
            if 'cue_overlay' in planned[0]:
                views[-1]['source_cue_overlay'] = deepcopy(planned[0]['cue_overlay'])
                from .part_cue_overlay import validate_mei as validate_cue_mei
                require(payload is not None, 'SOURCE_CUE_MEI_REQUIRED')
                for cue_render in view['metadata']['renders']:
                    validate_cue_mei(projected, payload(directory + '/fonts/' + cue_render['font_id'] + '/score.mei'))
            if "page_layout" in planned[0]:
                from .page_policy import validate_page_policy
                override = planned[0]["page_layout"]
                validate_page_policy(override)
                require(parent.get("intent", {}).get("page_layout") is not None, "SOURCE_VIEW_PAGE_POLICY_PARENT")
                views[-1]["source_page_policy"] = deepcopy(override)
        self.parents.append({"parent_id": parent["score_id"], "split_family": parent["score_id"],
            "split": parent["split"], "family": semantic["family"], "document_id": semantic["document_id"],
            "semantic": add("semantic.json"), "semantic_fingerprint": metadata["semantic_fingerprint"],
            "source_record_sha256": record["record_sha256"], "source_content_sha256": record["content_sha256"],
            "source_quality": metadata["quality"], "observed": {k: metadata[k] for k in ("music", "breadth") if k in metadata},
            "part_order": [part["part_id"] for part in semantic["parts"]], "renders": rendered,
            **({"score_views": views} if views else {})})
        page_policy = parent.get('print_page_layout', parent.get("intent", {}).get("page_layout"))
        if page_policy is not None:
            self.parents[-1]["source_page_policy"] = page_policy
        if interaction_request is not None:
            self.parents[-1]["source_ensemble_interaction_request"] = deepcopy(interaction_request)
        if 'print_allocation' in self.plan:
            from .print_allocation import source_allocation, validate_render_allocations
            self.parents[-1]['source_print_allocation'] = source_allocation(self.plan, parent, semantic)
            validate_render_allocations(self.parents[-1])
        # All-parts binds the original part views. An independently validated
        # ensemble print allocation is an additional view of the whole source.
        bundle_views = [v for v in parent.get("score_views", ()) if "ensemble_display" not in v]
        bundle_policies = [v["bundle_policy"] for v in bundle_views if "bundle_policy" in v]
        if bundle_policies:
            require(len(bundle_policies) == len(bundle_views)
                and all(value == bundle_policies[0] for value in bundle_policies), "SOURCE_VIEW_BUNDLE_POLICY_BINDING")
            self.parents[-1]["source_view_bundle_policy"] = deepcopy(bundle_policies[0])
            from score_data_generator.notation.view_bundles import validate_manifest_selection, validate_origin_bundle
            validate_manifest_selection(self.parents[-1], semantic)
            validate_origin_bundle({"algorithms": self.plan["algorithms"]}, [self.parents[-1]])
        from .ensemble_interaction import validate_origin_interaction
        validate_origin_interaction({"algorithms": self.plan["algorithms"]}, [self.parents[-1]])
        if polyphony_policy is not None:
            self.parents[-1]["source_polyphony_policy"] = polyphony_policy
        if metered_continuity is not None:
            self.parents[-1]["source_metered_continuity"] = deepcopy(metered_continuity)
        if band_request is not None:
            self.parents[-1]["source_rhythm_section_request"] = band_request
        if pedal_request is not None:
            self.parents[-1]["source_pedal_request"]=pedal_request
        if percussion_request is not None:
            self.parents[-1]['source_percussion_technique_request'] = deepcopy(percussion_request)
        if fretted_request is not None:
            self.parents[-1]['source_fretted_request'] = deepcopy(fretted_request)
        if harmony_request is not None:
            self.parents[-1]["source_structured_harmony"] = harmony_request
        if "composition" in parent:
            self.parents[-1]["source_composition"] = deepcopy(parent["composition"])
            self.parents[-1]["source_engraving_key"] = parent["engraving_key"]
        if meter_request is not None:
            self.parents[-1]["source_meter_timeline"] = deepcopy(meter_request)
        if repeat_request is not None:
            self.parents[-1]["source_measure_repeats"] = deepcopy(repeat_request)
        if beat_repeat_request is not None:
            self.parents[-1]["source_beat_repeats"] = deepcopy(beat_repeat_request)
        if rhythm_slash_request is not None:
            self.parents[-1]["source_rhythm_slash"] = deepcopy(rhythm_slash_request)
        if layout_request is not None:
            self.parents[-1]["source_piano_layout"] = deepcopy(layout_request)
        if 'harmony_response' in intent:
            self.parents[-1]['source_harmony_response'] = deepcopy(intent['harmony_response'])
        if 'harmony_bass' in intent:
            self.parents[-1]['source_harmony_bass'] = deepcopy(intent['harmony_bass'])
        if 'voicing' in intent:
            self.parents[-1]['source_voicing'] = deepcopy(intent['voicing'])
        if 'pitch_motion' in intent:
            self.parents[-1]['source_pitch_motion'] = deepcopy(intent['pitch_motion'])
        if 'register_plan' in intent:
            self.parents[-1]['source_register_plan'] = deepcopy(intent['register_plan'])
        if 'score_variation' in intent:
            self.parents[-1]['source_score_variation'] = deepcopy(intent['score_variation'])
        if 'piano_hand_plan' in intent:
            self.parents[-1]['source_piano_hand_plan'] = deepcopy(intent['piano_hand_plan'])
        if 'fingering_plan' in intent:
            self.parents[-1]['source_fingering_plan'] = deepcopy(intent['fingering_plan'])
        if 'ossia_plan' in intent:
            self.parents[-1]['source_ossia_plan'] = deepcopy(intent['ossia_plan'])
        if 'phrase_distribution' in intent:
            self.parents[-1]['source_phrase_distribution'] = deepcopy(intent['phrase_distribution'])
        if "tempo_timeline" in intent:
            self.parents[-1]["source_tempo_timeline"] = deepcopy(intent["tempo_timeline"])
        from .state_display import algorithm_version
        state_engraving = algorithm_version(self.plan['algorithms'])
        require(all(("page_occupancy" in render) == (view.get("source_page_policy", page_policy) is not None)
            and ("music_density" in render) == density_requested
            and ("engraving" in render) == (view.get("source_page_policy", page_policy) is not None
                or density_requested or state_engraving)
            for view in (self.parents[-1], *views) for render in view["renders"]), "SOURCE_PAGE_POLICY_DOCUMENT_BINDING")

    def _renders(self, parent, metadata, add, view_id):
        children = {}
        for child in metadata["children"]:
            children.setdefault((child["font_id"], child["page_no"]), []).append(child)
        rendered = []
        for render in metadata["renders"]:
            font = render["font_id"]
            prefix = "fonts/" + font
            document = add(prefix + "/document.json")
            mei = add(prefix + "/score.mei")
            page_order = []
            for page in render["pages"]:
                number = page["page_no"]
                page_order.append(page["page_id"])
                page_prefix = prefix + f"/page_{number:03d}"
                clean_id = f'{parent["score_id"]}.{font}.p{number:03d}'
                if view_id not in {None, "full_score"}:
                    clean_id = f'{parent["score_id"]}.{view_id}.{font}.p{number:03d}'
                self.rows.append(self._row(parent, font, page, clean_id, clean_id, "clean", {
                    "image": add(prefix + f"/raster/page_{number:03d}.png"),
                    "visual": add(page_prefix + ".visual.json"), "alignment": add(page_prefix + ".alignment.json"),
                    "staff_truth": add(page_prefix + ".staff.json"), "transform": None,
                    "staff_metadata": add(page_prefix + ".staff_targets/metadata.json"),
                    **{role: add(page_prefix + ".staff_targets/" + role + ".png") for role in MASK_ROLES}}, view_id))
                for child in children.get((font, number), ()):
                    child_prefix = child["directory"]
                    truth = add(child_prefix + "/truth.json")
                    self.rows.append(self._row(parent, font, page, child["child_id"], clean_id, child["preset"], {
                        "image": add(child_prefix + "/page.png"), "visual": truth, "staff_truth": truth,
                        "alignment": add(page_prefix + ".alignment.json"), "transform": add(child_prefix + "/transform.json"),
                        "staff_metadata": add(child_prefix + "/staff_targets/metadata.json"),
                        **{role: add(child_prefix + "/staff_targets/" + role + ".png") for role in MASK_ROLES}}, view_id))
                    optical_slots = [slot for slot in parent.get("capture_specs", ())
                        if slot.get("profile") == "single-page-optics-v1"
                        and slot["capture_id"] == child.get("capture_id")]
                    if optical_slots:
                        require(len(optical_slots) == 1, "SOURCE_OPTICAL_SLOT_MEMBERSHIP")
                        from .optical_capture import optical_roles
                        from score_data_generator.optics.capture_policy import normalize_slot
                        slot = normalize_slot(optical_slots[0])
                        require(child["preset"] == slot["preset"] and child["severity"] == slot["severity"],
                            "SOURCE_OPTICAL_CHILD_SLOT")
                        names = optical_roles(slot["optics"])
                        require(set(child["appearance_maps"]) == set(names), "SOURCE_OPTICAL_ARRAY_ROLES")
                        self.rows[-1]["paper_appearance"] = {
                            name: add(child_prefix + "/appearance/" + name + ".png") for name in sorted(names)}
                        self.rows[-1]["raster_size"] = child["raster_size"]
                    elif "paper_geometry_quality" in child:
                        from .paper_capture import PAPER_ROLES
                        require(set(child["appearance_maps"]) == set(PAPER_ROLES), "SOURCE_PAPER_ARRAY_ROLES")
                        self.rows[-1]["paper_appearance"] = {name: add(child_prefix + "/appearance/" + name + ".png") for name in PAPER_ROLES}
                    if not optical_slots and child["preset"] in {"thick_book_leaf", "macro_crumple"}:
                        from score_data_generator.materials.policy import SHEET_CAPTURE_ROLES
                        require(set(child["appearance_maps"]) == set(SHEET_CAPTURE_ROLES), "SOURCE_SHEET_ARRAY_ROLES")
                        self.rows[-1]["paper_appearance"] = {name: add(child_prefix + "/appearance/" + name + ".png") for name in SHEET_CAPTURE_ROLES}
                        self.rows[-1]["raster_size"] = child["raster_size"]
            rendered.append({"font_id": font, "mei": mei, "document": document, "page_order": page_order,
                             "performance_status": render["provider_audit"].get("performed_pitch", {}).get("status", "SOURCE_SCOPED_AUDIT"),
                             "performance_audit_sha256": canonical_digest(render["provider_audit"].get("performed_pitch"))})
            from .state_display import algorithm_version
            if algorithm_version(self.plan['algorithms']):
                rendered[-1]['engraving'] = add(prefix+'/engraving.json')
            if "page_fit" in render:
                rendered[-1]["page_fit"] = deepcopy(render["page_fit"])
            if any("page_occupancy" in p for p in render["pages"]):
                require(all("page_occupancy" in p for p in render["pages"]), "SOURCE_PAGE_OCCUPANCY_DOCUMENT")
                rendered[-1].update(engraving=add(prefix + "/engraving.json"),
                    page_occupancy=[p["page_occupancy"] for p in render["pages"]])
            if any("music_density" in p for p in render["pages"]):
                require(all("music_density" in p for p in render["pages"]), "SOURCE_PRINTED_DENSITY_DOCUMENT")
                rendered[-1].update(engraving=add(prefix + "/engraving.json"),
                    music_density=[p["music_density"] for p in render["pages"]])
        return rendered

    @staticmethod
    def _row(parent, font, page, sample_id, clean_id, variant, roles, view_id=None):
        frame = "CLEAN_PX" if sample_id == clean_id else "DEGRADED_PX"
        return {"sample_id": sample_id, "parent_id": parent["score_id"], "clean_parent_id": clean_id,
            "split_family": parent["score_id"], "split": parent["split"], "font_id": font,
            "page_id": page["page_id"], "page_no": page["page_no"], "variant": variant,
            "coordinate_frame": frame, "raster_size": page["raster_size"], "roles": roles,
            "role_frames": {role: ("CLEAN_PX" if role == "alignment" else frame) for role in roles},
            "not_computed": ["visible_staff_ink", "rendered_staff_contribution", "recognition_prediction"],
            **({"view_id": view_id} if view_id is not None else {})}

    def identity(self):
        require(all(digest(read_file(self.root, name)) == expected for name, expected in self.snapshots.items()),
            "SOURCE_CHANGED_DURING_EXPORT")
        coverage = {key: value for key, value in self.result["coverage"].items() if key != "music"}
        if "notation" in coverage:
            coverage["notation"] = {key: value for key, value in coverage["notation"].items() if key != "parent_details"}
        value = {"plan_id": self.plan["plan_id"], "run_owner_sha256": self.snapshots["RUN.json"],
            "run_result_sha256": self.snapshots["run_result.json"],
            "algorithms": self.plan["algorithms"], "resource_binding": self.plan["resource_binding"],
            "execution_binding_sha256": canonical_digest(self.result["execution_binding"]),
            "quality_policy": "source_prepublication_required_clean_truth_and_child_content_v1",
            "source_counts": self.result["counts"], "source_status": self.result["status"],
            "source_coverage": coverage, "source_coverage_sha256": canonical_digest(self.result["coverage"]),
            "selected_parent_count": len(self.parents)}
        if "host_profile" in self.plan["resource_binding"]:
            value["host_runtime_identity"] = deepcopy(self.result["execution_binding"]["runtime_identity"])
        if any("ensemble_interaction" in p.get("intent", {}) for p in self.selected):
            from .quartet_authority import source_descriptor
            value["quartet_source_authority"] = source_descriptor(self._owner_payload_utf8,
                [p["score_id"] for p in self.selected if "ensemble_interaction" in p.get("intent", {})])
        from score_data_generator.notation.structured_harmony import EXTENSIONS_POLICY
        extension_parents = [p["score_id"] for p in self.selected
            if (p.get("intent", {}).get("harmony") or {}).get("policy_id") == EXTENSIONS_POLICY]
        if extension_parents:
            from .harmony_source_authority import source_descriptor
            value["harmony_source_authority"] = source_descriptor(self._owner_payload_utf8, extension_parents)
        composition_parents = [p["score_id"] for p in self.selected if "composition" in p]
        if composition_parents:
            from .composition_source_authority import source_descriptor
            value["composition_source_authority"] = source_descriptor(self._owner_payload_utf8, composition_parents)
        from .instrumental_authority import planned as instrumental_planned, source_descriptor as instrumental_descriptor
        instrumental_parents = [p['score_id'] for p in self.selected if instrumental_planned(p)]
        if instrumental_parents:
            value['instrumental_source_authority'] = instrumental_descriptor(self._owner_payload_utf8, instrumental_parents)
        from .document_authority import selected as document_selected, source_descriptor as document_descriptor
        if document_selected(self.plan):
            value['document_source_authority'] = document_descriptor(self._owner_payload_utf8,
                [p['score_id'] for p in self.selected])
        pedal_parents = [p['score_id'] for p in self.selected
            if p.get('intent', {}).get('repedal', {}).get('policy_id') == 'piano-independent-pedals-v2']
        if pedal_parents:
            from .pedal_timeline import source_descriptor
            value['pedal_source_authority'] = source_descriptor(self._owner_payload_utf8, pedal_parents)
        if 'percussion_techniques' in self.plan['algorithms']:
            from .percussion_techniques import source_descriptor
            value['percussion_technique_source_authority'] = source_descriptor(self._owner_payload_utf8,
                [p['score_id'] for p in self.selected if 'technique_plan' in p.get('intent',{}).get('pattern_policy',{})])
        fretted_parents = [p['score_id'] for p in self.selected
            if p.get('intent',{}).get('tablature',{}).get('policy_id')=='modern-string-tab-v2']
        if ('fretted_source' in self.plan['algorithms'] or fretted_parents
                and self.plan['algorithms'].get('dispatch') == 'composable-music-v1'):
            from .fretted_source import source_descriptor
            value['fretted_source_authority'] = source_descriptor(self._owner_payload_utf8, fretted_parents)
        portable_text(value)
        return value
