"""Prefix-stable candidate iteration, compiled into ordinary bounded factory runs."""
from copy import deepcopy

from score_data_generator.contracts import canonical_json_bytes, canonical_sha256
from .factory import FactoryPlan, _integer
from .generation_request import GenerationRequest, capture_worker_limit
from .generation_plan import _parents, _assemble_content, component_seed
from .job_request import GenerationJob, POLICY, generation_input

AXES = ('densities', 'register_profiles', 'concert_fifths', 'meters', 'measure_counts', 'page_counts', 'part_counts', 'textures')


def candidate_descriptor(job, recipe, ordinal):
    _integer(ordinal, 0, recipe["max_candidates"] - 1, "candidate ordinal")
    root = component_seed(job.content["root_seed"], "recipe/" + recipe["recipe_id"])
    # Count, reserve, fonts, views, capture and execution chunks cannot rename music.
    music = {key: value for key, value in recipe["music"].items() if key != "views"}
    stream = canonical_sha256({"policy": POLICY, "root": root, "family": recipe["family"], "music": music})
    identity = canonical_sha256({"stream": stream, "ordinal": ordinal})
    return {"recipe_id": recipe["recipe_id"], "ordinal": ordinal,
        "candidate_seed": component_seed(root, f"candidate/{ordinal}"),
        "score_id": "composition-" + identity[:24],
        "split": "validation" if int(identity[:16], 16) % 1000 < job.content["split"]["validation_per_thousand"] else "train"}


def iter_candidates(job, *, recipe_index=0, start=0, stop=None):
    recipe = job.content["recipes"][recipe_index]
    end = recipe["max_candidates"] if stop is None else stop
    _integer(start, 0, recipe["max_candidates"], "stream start")
    _integer(end, start, recipe["max_candidates"], "stream end")
    for ordinal in range(start, end):
        yield candidate_descriptor(job, recipe, ordinal)


def _candidate_parent(job, recipe, ordinal):
    descriptor = candidate_descriptor(job, recipe, ordinal)
    source = generation_input(recipe, descriptor["candidate_seed"], job.content["budgets"])
    music = source["families"][0]["music"]
    for key in AXES:
        values = music.get(key)
        if values:
            offset = component_seed(job.content["root_seed"], f"axis/{recipe['recipe_id']}/{key}")
            music[key] = [values[(offset + ordinal) % len(values)]]
    fonts = source["fonts"]
    if fonts["mode"] == "balanced_qualified":
        offset = component_seed(job.content["root_seed"], "font/" + recipe["recipe_id"])
        fonts.update(ids=[fonts["ids"][(offset + ordinal) % len(fonts["ids"])]], mode="one")
    request = GenerationRequest._from_mapping(source, capture_canonical=True)
    parent = _parents(request)[0]
    parent.update(score_id=descriptor["score_id"], score_index=ordinal, split=descriptor["split"])
    return parent


def compile_job_batch(binding, job, recipe_index, start, size, *, remaining=None):
    recipe = job.content["recipes"][recipe_index]
    _integer(size, 1, job.content["budgets"]["chunk_size"], "batch size")
    _integer(start, 0, recipe["max_candidates"] - size, "batch start")
    # The self-contained batch stores one recipe, never the whole job or its history.
    descriptor = {"policy_id": POLICY, "root_seed": job.content["root_seed"],
        "recipe": {**recipe, "count": 1, "count_mode": "accepted", "max_candidates": start + size},
        "split": deepcopy(job.content["split"]), "budgets": deepcopy(job.content["budgets"]),
        "start": start, "size": size, "remaining": deepcopy(remaining)}
    # A self-contained legacy batch inherits its own historical maximum even
    # when a sibling optical recipe raised the enclosing job's ceiling.
    descriptor["budgets"]["max_worker_buffer_bytes"] = min(
        descriptor["budgets"]["max_worker_buffer_bytes"], capture_worker_limit(recipe["capture"]))
    return FactoryPlan(_batch_content(binding, descriptor))


def _batch_content(binding, descriptor, *, corrected_state_display=True):
    if type(descriptor) is not dict or set(descriptor) != {
            "policy_id", "root_seed", "recipe", "split", "budgets", "start", "size", "remaining"}:
        raise ValueError("JOB_BATCH_DESCRIPTOR_SCHEMA")
    if descriptor["policy_id"] != POLICY:
        raise ValueError("JOB_BATCH_POLICY_MISMATCH")
    job = GenerationJob._from_mapping({"schema_version": "omr_generation_job_v1",
        "root_seed": descriptor["root_seed"], "recipes": [descriptor["recipe"]],
        "split": descriptor["split"], "budgets": descriptor["budgets"]},
        capture_canonical=True)
    if canonical_sha256(job.content["recipes"][0]) != canonical_sha256(descriptor["recipe"]):
        raise ValueError("JOB_BATCH_RECIPE_CANONICAL_MISMATCH")
    recipe, start, size = job.content["recipes"][0], descriptor["start"], descriptor["size"]
    _integer(size, 1, job.content["budgets"]["chunk_size"], "batch size")
    _integer(start, 0, recipe["max_candidates"] - size, "batch start")
    parents = [_candidate_parent(job, recipe, ordinal) for ordinal in range(start, start + size)]
    source = generation_input(recipe, job.content["root_seed"], job.content["budgets"], count=size)
    remaining = descriptor["remaining"]
    if remaining is not None:
        if type(remaining) is not dict or set(remaining) != {"max_payload_bytes", "max_attempts"}:
            raise ValueError("JOB_BATCH_REMAINING_BUDGET_SCHEMA")
        for key, value in remaining.items():
            _integer(value, 1, job.content["budgets"][key], key)
        source["budgets"].update(remaining)
    request = GenerationRequest._from_mapping(source, capture_canonical=True)
    content = _assemble_content(request, binding, [], parents,
        corrected_state_display=corrected_state_display)
    content["algorithms"]["planning"] = POLICY
    content["job_batch"] = deepcopy(descriptor)
    if len(canonical_json_bytes(content)) > request.content["budgets"]["max_plan_metadata_bytes"]:
        raise ValueError("JOB_BATCH_METADATA_BUDGET")
    return content


def validate_job_batch(plan):
    from score_data_generator.core.state_display import algorithms_selected
    expected = _batch_content(plan.content["resource_binding"], plan.content["job_batch"],
        corrected_state_display=algorithms_selected(plan.content['algorithms']))
    if canonical_sha256(plan.content) != canonical_sha256(expected):
        raise ValueError("JOB_BATCH_COMPILATION_BINDING_MISMATCH")
