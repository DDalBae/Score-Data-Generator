"""Transactional adjacent-page extension of the ordinary capture product."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import io
import math
from pathlib import Path
import time
from types import SimpleNamespace
import uuid

from score_data_generator.contracts import canonical_json_bytes
from score_data_generator.dataset.contract import MASK_ROLES, canonical_digest, digest, require, read_file, read_json
from score_data_generator.dataset.scene_contract import SCENE_GEOMETRY, SCENE_PRODUCT, SCENE_SOURCE, scene_paths, validate_scene_rows
from score_data_generator.geometry.book_scene import build_compiled_book_scene, scene_center_visibility
from score_data_generator.geometry.capture_transport import warp_capture_modern_truth
from score_data_generator.geometry.staff_transport import warp_staff_truth_v3


def _png(image):
    stream = io.BytesIO()
    image.save(stream,format="PNG")
    return stream.getvalue()


def render_book_scene(plan, pages, *, counters=None):
    import numpy as np
    from PIL import Image
    from score_data_generator.degradation.sheet_capture import render_sheet_leaf
    from score_data_generator.degradation.sheet_spec import SheetCaptureSpec
    from score_data_generator.degradation.dried_pigment import linear_to_srgb
    from score_data_generator.geometry.sheet_map import SheetMap
    from score_data_generator.geometry.sheet_locations import sheet_raster_locations
    from score_data_generator.supervision.staff_targets import transform_staff_targets
    from score_data_generator.execution.capture_products import target_payloads

    first = pages[0].row
    require(all(p.row[k] == first[k] for p in pages for k in ("parent_id","split","font_id"))
        and all(p.row.get("view_id","full_score") == first.get("view_id","full_score") for p in pages), "BOOK_SOURCE_OWNERSHIP")
    sizes = [p.row["raster_size"] for p in pages]
    model,mappings = build_compiled_book_scene(plan, sizes,counters=counters)
    partial = None
    if "capture_policy" in plan:
        from .scene_raster_product import prepare_partial_scene
        partial = prepare_partial_scene(plan,pages,model,mappings)
        if counters is not None:
            for key,value in partial["query_counters"].items():counters[key]=counters.get(key,0)+value
        ids,coverage,boundary=(partial[k] for k in ("surface_id","coverage","boundary_ignore"))
    else:
        ids, coverage, boundary, depth, uv = scene_center_visibility(model,mappings=mappings)
        del depth, uv
    w,h = model["raster_size"]
    canvas = partial["canvas"] if partial is not None else np.empty((h,w,3),dtype=np.float32)
    if partial is None: canvas[:] = (.16,.135,.105)
    # A real cover plane and real curved fore-edge slabs, behind printed leaf
    # depth. Fine rules denote page strata on the slab, not marks on music.
    for surface,mapping in (() if partial is not None else zip(model["surfaces"][2:],mappings[2:],strict=True)):
        selected = ids == surface["surface_id"]
        if surface["role"] == "cover":
            canvas[selected] = (.045,.065,.08)
        else:
            _,sy,_,_ = sheet_raster_locations(mapping)
            v = np.nan_to_num(sy/mapping.source_height)
            strata = .80 + .14*np.cos(v*math.pi*120)**12
            canvas[selected] = strata[selected,None] * np.asarray((.86,.80,.66),dtype=np.float32)
    payloads, descriptions, receipts = {}, [], []
    prefix = f'samples/{first["parent_id"]}/scenes/{plan["scene_id"]}/'
    for index,page in enumerate(pages):
        row = page.row
        require(digest(page.clean_png) == plan["pages"][index]["clean_image_sha256"]
            and row["sample_id"] == plan["pages"][index]["sample_id"], "SCENE_SELECTED_CONTENT_CHANGED")
        mapping = mappings[index]
        points = [mapping.camera.project(p) for p in mapping.surface.vertices_mm]
        box = [max(0,int(np.floor(min(p[k] for p in points)))-2) for k in range(2)] + [
            min((w,h)[k],int(np.ceil(max(p[k] for p in points)))+2) for k in range(2)]
        x0,y0,x1,y1 = box
        # Integer viewport translation of the one scene camera. No independent
        # fit/zoom: local pixel centres correspond exactly to global centres.
        local_camera = replace(mapping.camera,width=x1-x0,height=y1-y0,
            principal_point_px=(mapping.camera.principal_point_px[0]-x0,mapping.camera.principal_point_px[1]-y0))
        local_map = SheetMap(mapping.surface,local_camera)
        spec = SheetCaptureSpec("thick_book_leaf",plan["severity"],(plan["seed"]+index)%(2**63),{},plan["material"],local_map)
        if partial is None:
            with Image.open(io.BytesIO(page.clean_png)) as opened:
                image, fields, receipt, context = render_sheet_leaf(opened.convert("RGB"),spec,background=(0.,0.,0.),
                    source_targets=(page.targets.amodal_staff_coverage_png,page.targets.nonstaff_foreground_coverage_png),
                    return_linear=True)
        # The leaf RGB is already premultiplied in linear light. Composite it
        # only over geometrically farther surfaces, including subpixel edges.
            rgb = image
            leaf_coverage = fields["leaf_coverage"]
            center = context.source_valid
            require(not np.any(center & (ids[y0:y1,x0:x1] != index+1)), "BOOK_PRINTED_LEAF_OCCLUSION_NOT_ADMITTED")
            composited = rgb + canvas[y0:y1,x0:x1]*(1-leaf_coverage[...,None])
            active = leaf_coverage > 0
            canvas[y0:y1,x0:x1][active] = composited[active]
            local_targets = transform_staff_targets(page.targets,local_map,context=context)
        else:
            prepared=partial["pages"][index]
            require(prepared["box"] == box,"SCENE_SHARED_VIEWPORT")
            fields,receipt,local_targets=prepared["fields"],prepared["receipt"],prepared["targets"]
        from score_data_generator.supervision.staff_targets import _package
        padded = []
        for role in MASK_ROLES:
            target = Image.new("L",(w,h),0)
            with Image.open(io.BytesIO(getattr(local_targets,role+"_png"))) as opened:
                target.paste(opened,(x0,y0))
            padded.append(target)
        metadata = {**local_targets.metadata,"clean_to_degraded_frame":mapping.as_mapping()}
        targets = _package(*padded,metadata)
        staff = warp_staff_truth_v3(page.sample["staff_truth"],mapping)
        visual = warp_capture_modern_truth(page.sample["visual"],mapping)
        fragments = [f for chain in page.sample["document"]["chains"] for f in chain["fragments"] if f["page_no"] == row["page_no"]]
        fragments = warp_capture_modern_truth({"coordinate_space":"CLEAN_PX","fragments":fragments},mapping)["fragments"]
        truth = {"schema_version":"omr_scene_page_truth_v1","scene_id":plan["scene_id"],"surface_id":index+1,
            "clean_sample_id":row["sample_id"],"clean_image_sha256":digest(page.clean_png),
            "staff_truth":staff,"visual_truth":visual,"document_fragments":fragments,
            "geometry_visibility":"AMODAL_PAGE_FULLY_FRONTMOST","visible_glyph_ink":"NOT_COMPUTED"}
        if partial is not None:
            from score_data_generator.geometry.scene_fragments import geometric_visibility
            truth.update(geometry_visibility="AMODAL_PAGE_WITH_SEPARATE_GEOMETRIC_VISIBILITY",
                geometric_visibility=geometric_visibility(truth,partial["query"],index+1))
        leaf_prefix = prefix + f'leaf_{index+1}/'
        roles = {"truth":leaf_prefix+"truth.json","staff_metadata":leaf_prefix+"staff_targets/metadata.json",
            **{k:leaf_prefix+"staff_targets/"+k+".png" for k in MASK_ROLES}}
        payloads[roles["truth"]] = canonical_json_bytes(truth)
        payloads.update({leaf_prefix+"staff_targets/"+k:v for k,v in target_payloads(targets).items()})
        appearance = {name:leaf_prefix+"appearance/"+name+".png" for name in fields}
        for name,field in fields.items():
            full = Image.new("L",(w,h),0)
            full.paste(Image.fromarray(np.rint(field*255).clip(0,255).astype(np.uint8)),(x0,y0))
            payloads[appearance[name]] = _png(full)
        descriptions.append({"page_id":row["page_id"],"page_no":row["page_no"],"clean_sample_id":row["sample_id"],
            "clean_image_sha256":digest(page.clean_png),"surface_id":index+1,"roles":roles,"appearance":appearance,
            "crop":{"image":leaf_prefix+"crop.png","box_xyxy":box}})
        if partial is not None:
            visibility_roles={name:leaf_prefix+"visibility/"+name+".png" for name in prepared["visibility"]}
            descriptions[-1]["geometric_visibility"]=visibility_roles
            for name,field in prepared["visibility"].items():
                full=Image.new("L",(w,h),0)
                full.paste(Image.fromarray(np.rint(field*255).clip(0,255).astype(np.uint8)),(x0,y0))
                payloads[visibility_roles[name]]=_png(full)
        receipts.append({"clean_sample_id":row["sample_id"],"material":receipt["material_parameters"],
            "viewport_to_scene_px":[x0,y0],"viewport_size_px":[x1-x0,y1-y0],"sampling":
            {k:v for k,v in receipt.items() if k != "material_parameters"}})
        del fields,local_targets,padded,targets
        if partial is None: del context,image,rgb,composited,leaf_coverage
    raw = Image.fromarray(np.rint(linear_to_srgb(np.clip(canvas,0,1))*255).astype(np.uint8))
    roles = {"image":prefix+"raw.png","geometry":prefix+"geometry.json",**{k:prefix+k+".png" for k in ("surface_id","coverage","boundary_ignore")}}
    payloads[roles["image"]] = _png(raw)
    for key, array in (("surface_id",ids),("coverage",coverage),("boundary_ignore",boundary)):
        payloads[roles[key]] = _png(Image.fromarray(array))
    if partial is not None:
        roles["directional_light_visibility"]=prefix+"directional_light_visibility.png"
        payloads[roles["directional_light_visibility"]]=_png(Image.fromarray(
            np.rint(partial["directional_light_visibility"]*255).clip(0,255).astype(np.uint8)))
    payloads[roles["geometry"]] = canonical_json_bytes({"schema_version":SCENE_GEOMETRY,"plan":plan,"geometry":model,
        "leaf_receipts":receipts,"coverage_role":"binary_center_geometric_occupancy_fractional_leaf_coverage_separate",
        "boundary_role":"adjacent_center_surface_transition_ignore_not_visible_ink"})
    for page in descriptions:
        payloads[page["crop"]["image"]] = _png(raw.crop(page["crop"]["box_xyxy"]))
    scene = {"scene_id":plan["scene_id"],"parent_id":first["parent_id"],"split_family":first["split_family"],
        "split":first["split"],"font_id":first["font_id"],"view_id":first.get("view_id","full_score"),
        "raster_size":[w,h],"roles":roles,"pages":descriptions}
    if partial is not None: scene["capture_policy"]=plan["capture_policy"]["policy_id"]
    return scene,payloads


class SceneProductExtension:
    def __init__(self, plans, workspace):
        self.plans, self.workspace = deepcopy(plans), Path(workspace)
        self.binding = {"policy":"book_scene_product_v1","plans":self.plans}

    def finish(self,builder,provenance,result):
        from score_data_generator.dataset.capture_source import SourceDataset
        from score_data_generator.dataset.scene_sample import load_scene
        started = time.perf_counter()
        budget = provenance["capture_plan"]["budgets"]
        require(len(builder.rows)+3*len(self.plans) <= budget["max_images"], "SCENE_IMAGE_BUDGET")
        scenes = []
        rendered = reused = 0
        query_counters={}
        validation_counters={}
        render_seconds=validation_seconds=0.
        self.workspace.mkdir(parents=True,exist_ok=True)
        for plan in self.plans:
            binding = canonical_digest({"journal":builder.journal.binding,"plan":plan})
            complete = []
            for path in sorted(self.workspace.glob(plan["scene_id"]+"-*/COMPLETE.json")):
                record = read_json(path.parent,"COMPLETE.json")
                require(record.get("record_sha256") == canonical_digest({k:v for k,v in record.items() if k != "record_sha256"}),
                    "SCENE_CHECKPOINT_DIGEST")
                if record["binding_sha256"] == binding:
                    complete.append((path.parent,record))
            # Each attempt is preserved. A complete scene checkpoint is copied
            # only after content hashes, graph transport and all arrays verify.
            if complete:
                attempt,record = complete[-1]
                scene = record["scene"]
                payloads = {p:read_file(attempt,p) for p in record["payloads"]}
                require({p:digest(d) for p,d in payloads.items()} == record["payloads"],"SCENE_CHECKPOINT_CONTENT")
                reused += 1
            else:
                pages = [builder.verified_page(p["sample_id"]) for p in plan["pages"]]
                attempt = self.workspace / (plan["scene_id"]+"-"+uuid.uuid4().hex)
                attempt.mkdir()
                render_started=time.perf_counter()
                scene,payloads = render_book_scene(plan,pages,counters=query_counters)
                render_seconds+=time.perf_counter()-render_started
                for path,data in payloads.items():
                    target = attempt/path
                    target.parent.mkdir(parents=True,exist_ok=True)
                    target.write_bytes(data)
                rendered += 1
            trial_files = {**builder.files,**{p:{"path":p,"sha256":digest(d),"size_bytes":len(d),
                "media_type":"image/png" if p.endswith(".png") else "application/json"} for p,d in payloads.items()}}
            validate_scene_rows([scene],builder.source.parents,builder.rows,trial_files,plan=[plan])
            trial = SourceDataset(SimpleNamespace(files=trial_files,parents=builder.source.parents,rows=builder.rows,
                read_payload=lambda path: payloads[path] if path in payloads else read_file(builder.stage,path)))
            validation_started=time.perf_counter()
            load_scene(trial,scene,decode_images=True,counters=validation_counters)
            validation_seconds+=time.perf_counter()-validation_started
            if not complete:
                from .capture_journal import write_record
                write_record(attempt/"COMPLETE.json",{"scene":scene,"binding_sha256":binding,
                    "payloads":{p:digest(d) for p,d in payloads.items()}})
            for path,data in payloads.items():
                builder.add_payload(path,data)
            scenes.append(scene)
        result.update(raw_scenes=len(scenes),page_crops=2*len(scenes),scene_pages=2*len(scenes),
            score_images=len(builder.rows)+3*len(scenes),payload_bytes=builder.byte_count)
        result.update(scene_renders_this_invocation=rendered,scene_checkpoint_reuses=reused)
        if any("capture_policy" in p for p in self.plans):
            result.update(scene_query_counters=query_counters,scene_validation_query_counters=validation_counters)
            result["timing_ms"].update(scene_render=1000*render_seconds,
                scene_independent_readback=1000*validation_seconds)
        result["timing_ms"]["scene_extension"] = (time.perf_counter()-started)*1000
        source = {"kind":SCENE_SOURCE,"base":provenance,"scene_plan":self.plans,
            "scene_plan_sha256":canonical_digest(self.plans),"scene_rows_sha256":canonical_digest(scenes),"native_generation_loads":0}
        return {"schema_version":SCENE_PRODUCT,"source":source,"scenes":scenes}
