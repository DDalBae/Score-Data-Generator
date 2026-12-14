"""Single-page linear appearance, one shared geometric sampler, lens and sensor.

The public bytes adapter serializes only final products. Invocation-local reuse
is bound to source bytes, geometry, complete appearance policy and component
seeds; changing a light or material cannot reuse an earlier shaded image.
"""
from dataclasses import dataclass
from copy import deepcopy
from hashlib import sha256

from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.optics.capture_policy import ALGORITHM, PROFILE, MAX_WORKING_BYTES, build_geometry, component_seeds, normalize_slot, working_bytes_estimate

MAX_SAMPLED_APPEARANCE_BYTES = 512 * 1024 * 1024


@dataclass(frozen=True)
class OpticalCaptureSpec:
    slot: dict
    seed: int
    transform: object

    @property
    def preset(self): return self.slot["preset"]
    @property
    def severity(self): return self.slot["severity"]
    @property
    def width(self): return self.transform.source_width
    @property
    def height(self): return self.transform.source_height
    @property
    def effects(self):
        policy = self.slot["optics"]
        return (self.preset, *(k for k, v in policy["appearance"].items() if v and v.get("strength",1)),
            *(k for k in ("lens", "sensor") if policy[k] and policy[k]["strength"]),
            *(("background",) if 'background' in policy else ()))
    @property
    def working_bytes_estimate(self):
        from score_data_generator.optics.paper_material_policy import POLICY_V3, POLICY_RUNOFF
        composition_id = self.slot['optics'].get('composition',{}).get('policy_id')
        return working_bytes_estimate(self.width, self.height, self.transform.width, self.transform.height,
            print_transfer='print' in self.slot['optics']['appearance'],
            show_through=self.slot['optics']['appearance'].get('show_through') is not None,
            paper_aging=self.slot['optics']['appearance'].get('paper_aging') is not None,
            material_composition='composition' in self.slot['optics'],
            liquid_episodes='liquids' in self.slot['optics']['appearance'],
            material_diversity=composition_id in (POLICY_V3,POLICY_RUNOFF),
            liquid_runoff=composition_id == POLICY_RUNOFF,
            local_corner=self.preset == "local_corner_curl")
    def map(self): return self.transform
    def as_mapping(self):
        return {"schema_version": ALGORITHM, "algorithm_id": ALGORITHM, "profile": PROFILE,
            "preset": self.preset, "severity": self.severity, "seed": self.seed,
            "stratum": self.slot["stratum"],
            **({"radial": deepcopy(self.slot["radial"])} if "radial" in self.slot else {}),
            "sheet": deepcopy(self.slot.get("sheet")), "optics": deepcopy(self.slot["optics"]),
            "component_seeds": component_seeds(self.seed, print_transfer='print' in self.slot['optics']['appearance']), "family": list(self.effects),
            "width": self.width, "height": self.height, "transform": self.transform.as_mapping()}


def compile_optical_capture(preset, severity, seed, width, height, *, profile, optics=None, sheet=None, view=None, stratum=None, radial=None, context=None):
    slot = normalize_slot({"preset": preset, "severity": severity, "profile": profile,
        "optics": optics, **({"sheet": sheet} if sheet is not None else {}),
        **({"radial": radial} if radial is not None else {}),
        **({"stratum": stratum} if stratum is not None else {}),
        **({"view": view} if view is not None else {})})
    key = sha256(canonical_json_bytes({"preset": preset, "severity": severity, "seed": seed,
        "sheet": slot.get("sheet"), "size": [width, height],
        **({"radial": slot["radial"]} if "radial" in slot else {})})).hexdigest()
    cached = getattr(context, "_optical_geometry", None)
    if cached is not None and cached[0] == key:
        transform = cached[1]
        context.count("optical_geometry_reuses")
    else:
        transform = build_geometry(preset, severity, seed, slot.get("sheet"), width, height, radial=slot.get("radial"))
        if context is not None:
            context._optical_geometry = (key, transform)
            context.count("optical_geometry_builds")
    if max(width * height, transform.width * transform.height) > 16_000_000:
        raise ValueError("OPTICAL_CAPTURE_PIXEL_BOUND")
    result = OpticalCaptureSpec(slot, seed, transform)
    if 'print' in slot['optics']['appearance']:
        from score_data_generator.optics.print_policy import frame
        frame([width, height], [transform.surface.width_mm, transform.surface.height_mm], slot['optics']['appearance']['print'])
    if result.working_bytes_estimate > MAX_WORKING_BYTES:
        raise ValueError("OPTICAL_CAPTURE_MEMORY_ESTIMATE_BOUND")
    return result


def _world_frame(surface, shape):
    import numpy as np
    h, w = shape
    u = (np.arange(w, dtype=np.float64)[None, :] + .5) / w
    v = (np.arange(h, dtype=np.float64)[:, None] + .5) / h
    return surface.frame_uv_arrays(u, v)


def _world_tangents(surface, shape):
    import numpy as np
    h,w=shape
    return surface.tangent_uv_arrays((np.arange(w,dtype=np.float64)[None,:]+.5)/w,
        (np.arange(h,dtype=np.float64)[:,None]+.5)/h)


def render_optical_capture(image, spec, *, context=None, donor_png=None, show_through_source_binding=None):
    import numpy as np
    from PIL import Image
    from io import BytesIO
    from .capture import CaptureResult, _png
    from .dried_pigment import linear_to_srgb, srgb_to_linear
    from .sampling_context import CaptureSamplingContext
    from .sheet_raster import sample_sheet_arrays
    from score_data_generator.geometry.page_map import sampling_policy
    from .page_appearance import apply_page_appearance
    from .optics_sensor import apply_lens, apply_sensor
    from score_data_generator.optics.policy import APPEARANCE_ROLES, LENS_ROLES, SENSOR_ROLES

    context = context if context is not None else CaptureSamplingContext()
    source, linear = context.source(image)
    if source.size != (spec.width, spec.height):
        raise ValueError("OPTICAL_CAPTURE_SOURCE_FRAME")
    if linear is None:
        linear = srgb_to_linear(np.asarray(source)).astype(np.float32)
    plan = context.sheet_plan(spec.transform, reuse_locations=True)
    policy = spec.slot["optics"]
    from score_data_generator.optics.paper_material_policy import supports_show_through_material
    printing = 'print' in policy['appearance']
    showing = policy['appearance'].get('show_through') is not None
    aging = policy['appearance'].get('paper_aging') is not None
    material = 'composition' in policy
    if aging or material:
        from score_data_generator.optics.paper_aging_field import require_neutral_rgb8
        if not isinstance(image, bytes):
            raise ValueError('PAPER_AGING_PNG_SOURCE_REQUIRED')
        with Image.open(BytesIO(image)) as actual:
            if actual.mode != 'RGB' or actual.format != 'PNG':
                raise ValueError('PAPER_AGING_NEUTRAL_RGB8_SOURCE')
            require_neutral_rgb8(np.asarray(actual), [spec.width, spec.height])
    donor_rgb8 = None
    donor_sha = None
    if showing:
        selected = policy['appearance']['show_through']['backside']
        if type(donor_png) is not bytes or type(show_through_source_binding) is not dict:
            raise ValueError('SHOW_THROUGH_DONOR_BINDING_REQUIRED')
        donor_sha = sha256(donor_png).hexdigest()
        if donor_sha != selected['clean_image_sha256'] or donor_sha != show_through_source_binding.get('clean_image_sha256') \
                or selected['clean_sample_id'] != show_through_source_binding.get('clean_sample_id'):
            raise ValueError('SHOW_THROUGH_DONOR_IMAGE_DIGEST')
        with Image.open(BytesIO(donor_png)) as donor:
            if donor.format != 'PNG' or donor.mode != 'RGB' or donor.size != source.size:
                raise ValueError('SHOW_THROUGH_DONOR_RGB8_FRAME')
            donor_rgb8 = np.array(donor)
        if supports_show_through_material(policy):
            from score_data_generator.optics.paper_aging_field import require_neutral_rgb8
            require_neutral_rgb8(donor_rgb8, [spec.width, spec.height])
    elif donor_png is not None or show_through_source_binding is not None:
        raise ValueError('SHOW_THROUGH_UNEXPECTED_DONOR')
    seeds = component_seeds(spec.seed, print_transfer=printing)
    source_key = sha256(image if isinstance(image, bytes) else source.tobytes()).hexdigest()
    key = sha256(canonical_json_bytes({"source": source_key, "geometry": plan.key,
        "appearance": policy["appearance"], "seeds": {k: seeds[k] for k in ("droplets", "illumination", "sleeve", *(("print",) if printing else ()))},
        **({"donor_sha256": donor_sha, "donor_binding": show_through_source_binding} if showing else {})})).hexdigest()
    if material:
        key = sha256(canonical_json_bytes({'appearance_key':key, 'composition':policy['composition'],
            'background':policy.get('background')})).hexdigest()
        if policy['composition']['policy_id']=='paper-material-composition-v3':
            from score_data_generator.optics.material_recipes import realization_binding
            key=sha256(canonical_json_bytes({'material_key':key,'realization':realization_binding(policy)})).hexdigest()
    cached = getattr(context, "_optical_sample", None)
    if cached is not None and cached[0] == key:
        _, working, fields, coverage, receipt, reference = cached
        context.count("optical_sampled_appearance_reuses")
    else:
        cached = None  # Release the previous page-appearance tuple before allocating its replacement.
        context._optical_sample = None
        appearance = policy["appearance"]
        needs_world = any(appearance[k] and appearance[k]["strength"] for k in ("illumination", "sleeve"))
        points, normals = _world_frame(spec.transform.surface, linear.shape[:2]) if needs_world else (None, None)
        if needs_world: context.count("optical_source_world_frames")
        sleeve=appearance['sleeve']
        tangents=_world_tangents(spec.transform.surface,linear.shape[:2]) if (sleeve and sleeve['strength']
            and sleeve.get('policy_id')=='thin-sleeve-pose-v2' and sleeve['surface']['kind']!='flat'
            and sleeve['surface']['height_mm']) else None
        radiance, source_fields, receipt = apply_page_appearance(linear, appearance,
            world_points=points, world_normals=normals,
            world_tangents=tangents,world_surface=spec.transform.surface,
            paper_size_mm=[spec.transform.surface.width_mm, spec.transform.surface.height_mm],
            camera_position_mm=spec.transform.camera.position_mm(), seeds=seeds,
            counters=context.metrics.calls if context.metrics is not None else None,
            donor_rgb8=donor_rgb8, show_through_source_binding=show_through_source_binding,
            clean_image_sha256=source_key if aging or material else None)
        if material:
            from score_data_generator.optics.paper_color import field_hashes
            from score_data_generator.optics.paper_material_policy import pipeline_order
            receipt['composition'] = {'policy': policy['composition'], 'clean_image_sha256':source_key,
                'source_raster_size':[spec.width,spec.height],
                'paper_size_mm':[spec.transform.surface.width_mm,spec.transform.surface.height_mm],
                'source_field_sha256':field_hashes(source_fields),
                'pipeline_order':pipeline_order(appearance), 'background':policy.get('background')}
            if supports_show_through_material(policy) and showing:
                receipt['composition']['show_through_source_binding'] = deepcopy(show_through_source_binding)
            if policy['composition']['policy_id']=='paper-material-composition-v3':
                from score_data_generator.optics.material_recipes import realization_binding
                receipt['composition']['realization']=realization_binding(policy)
        del points, normals, tangents
        names = tuple(source_fields)
        targets = () if getattr(plan, "_sampled_targets", None) is not None else plan.pending_target_arrays
        arrays=(radiance, linear, *source_fields.values(), *targets)
        array_roles=("bounded_linear_radiance", "linear_rgb", *("continuous" for _ in names), *("ideal_ink" for _ in targets))
        # Retain the sampler's 16-array ceiling. Every source array is sampled
        # once through the same immutable plan; no image is warped a second time.
        if len(arrays)>16:
            from score_data_generator.optics.paper_material_policy import supports_surface_material
            if not supports_surface_material(policy):raise ValueError('SHEET_ARRAY_GROUP')
            sampled=[];coverage=None
            for start in range(0,len(arrays),16):
                group,group_coverage=sample_sheet_arrays(arrays[start:start+16],plan,roles=array_roles[start:start+16])
                if coverage is not None and not np.array_equal(coverage,group_coverage):
                    raise ValueError('OPTICAL_SHARED_GROUP_COVERAGE')
                coverage=group_coverage;sampled.extend(group)
                context.count('optical_sampler_array_groups')
        else:
            sampled,coverage=sample_sheet_arrays(arrays,plan,roles=array_roles)
        del arrays
        context.count("optical_geometry_sampling_passes")
        if targets: plan.store_sampled_targets(sampled[-2:])
        from score_data_generator.optics.paper_color import background_linear
        background = (1 - coverage)[..., None] * background_linear(policy.get('background'))
        working, reference = sampled[0] + background, sampled[1] + background
        fields = dict(zip(names, sampled[2:2 + len(names)], strict=True))
        del radiance, source_fields, sampled, background
        for array in (working, reference, coverage, *fields.values()): array.flags.writeable = False
        retained_bytes = sum(array.nbytes for array in (working, reference, coverage, *fields.values()))
        retained_bytes += len(canonical_json_bytes(receipt))
        if retained_bytes <= MAX_SAMPLED_APPEARANCE_BYTES:
            context._optical_sample = (key, working, fields, coverage, receipt, reference)
        else:
            context.count("optical_sampled_appearance_oversize_not_retained")
    lensed, lens_fields, lens_receipt = apply_lens(working, policy["lens"], seed=seeds["lens"],
        counters=context.metrics.calls if context.metrics is not None else None)
    final, sensor_fields, sensor_receipt = apply_sensor(lensed, policy["sensor"], seed=seeds["sensor"],
        counters=context.metrics.calls if context.metrics is not None else None)
    from score_data_generator.optics.quality import observe
    quality = observe(reference, final, plan.source_valid, stratum=spec.slot["stratum"])
    if quality["status"] == "REJECTED":
        raise ValueError("OPTICAL_INFORMATION_LOSS_REJECTED:" + str(quality))
    encoded = np.rint(linear_to_srgb(final) * 255).clip(0, 255).astype(np.uint8)
    feature_metadata={}
    if policy['policy_id']=='single-page-optics-v2':
        from score_data_generator.optics.feature_quality import observe_small_features
        anchors=getattr(context,'_optical_feature_anchor_plan',None)
        if anchors is None:raise ValueError('OPTICAL_SMALL_FEATURE_SOURCE_PLAN_REQUIRED')
        with context.measure('small_feature_quality'):
            features=observe_small_features(reference,encoded,plan.source_valid,spec.transform,anchors,
                stratum=spec.slot['stratum'], quality_policy=policy.get('feature_quality'), sensor=policy['sensor'])
        if features['status']=='REJECTED':raise ValueError('OPTICAL_SMALL_FEATURE_LOSS_REJECTED:'+str(features))
        feature_metadata={'small_feature_anchor_plan':deepcopy(anchors),'small_feature_quality':features}
    outputs = {**fields, "leaf_coverage": coverage, **lens_fields, **sensor_fields}
    roles = {**APPEARANCE_ROLES, **LENS_ROLES, **SENSOR_ROLES,
        "leaf_coverage": "projected_leaf_subpixel_coverage_not_visible_ink"}
    roles = {name: roles[name] for name in outputs}
    metadata = {**spec.as_mapping(), "observed_effects": list(spec.effects),
        **({"show_through_source_binding": deepcopy(show_through_source_binding)} if showing else {}),
        "source_frame_size": [spec.width, spec.height],
        "target_frame_size": [spec.transform.width, spec.transform.height],
        "sampling_policy": sampling_policy(spec.transform), "sampling_context_key": plan.key,
        "appearance_support": roles, "appearance_parameters": deepcopy(receipt),
        "lens_parameters": lens_receipt, "sensor_parameters": sensor_receipt,
        "optical_quality": quality, **feature_metadata,
        "pipeline_order": ["linear_source", *(["source_print_transfer"] if printing else []),
            *(["source_paper_edge_aging"] if aging else []),
            *(["source_show_through"] if showing else []), "paper_uv_appearance", "shared_geometry_sampling",
            "sensor_frame_lens", "logical_sensor_integration_noise_encoding", "final_png"],
        "radiance_role": "bounded_linear_radiance_float32_0_16_until_sensor",
        "sampling_valid_mask": "inverse_source_sampling_defined_at_pixel_center_not_ink_not_occlusion",
        "valid_pixel_count": int(plan.source_valid.sum()),
        "clipped_pixel_count": int(plan.source_valid.size - plan.source_valid.sum()),
        "actual_occlusion": "NONE_GLOBALLY_INJECTIVE_SINGLE_LEAF",
        "semantic_graph": "UNCHANGED_AMODAL_SOURCE", "exact_visible_glyph_ink": "NOT_COMPUTED",
        "visible_staff_ink_status": "NOT_COMPUTED", "rendered_staff_contribution": "NOT_COMPUTED",
        "physical_scope": "procedural_optics_thin_layer_approximation_not_calibrated_camera",
        "supervision_disposition": "AMODAL_WITH_OPTICAL_DIAGNOSTICS"}
    if material:
        from score_data_generator.optics.paper_material_policy import pipeline_order
        metadata['pipeline_order'] = pipeline_order(policy['appearance'])
    return CaptureResult(_png(Image.fromarray(encoded)), _png(Image.fromarray(plan.source_valid.astype(np.uint8) * 255)),
        {name: _png(Image.fromarray(np.rint(array * 255).clip(0, 255).astype(np.uint8)))
            for name, array in outputs.items()}, metadata)
