"""Recorded job accounting and bounded batch discovery for the existing hub."""
from score_data_generator.contracts import canonical_sha256
from score_data_generator.filesystem.records import read_json
from score_data_generator.filesystem.safety import directory, require, safe_parts


def recorded_job(root):
    root, _ = directory(root.absolute(), "inspection job")
    owner = read_json(root / "JOB.json")
    result = read_json(root / "job_result.json")
    digest = result.pop("record_sha256", None)
    require(result.get("schema_version") == "omr_generation_job_result_v1"
        and digest == canonical_sha256(result) and result["job_id"] == owner["job_id"],
        "inspection job recorded digest or identity differs")
    recipes = {row["recipe_id"] for row in owner["request"]["recipes"]}
    for recipe in recipes:
        require(len(safe_parts(recipe, "inspection recipe")) == 1, "inspection recipe must be one component")
    runs = []
    for recipe in sorted(recipes):
        path = root / "batches" / recipe
        if not path.exists():
            continue
        directory(path, "inspection recipe batches")
        for batch in sorted(path.iterdir()):
            require(batch.name.isascii() and batch.name.isdigit() and len(batch.name) == 9,
                "inspection batch ordinal differs")
            directory(batch, "inspection batch")
            run = batch / "run"
            if not (run / "run_result.json").exists():
                continue  # Planned but not yet executed is reported by job deficits.
            directory(run, "inspection batch run")
            recorded = read_json(run / "run_result.json")
            plan = read_json(run / "RUN.json")["plan"]
            require(plan["plan_id"] == recorded["plan_id"]
                and plan["job_batch"]["recipe"]["recipe_id"] == recipe
                and plan["job_batch"]["start"] == int(batch.name)
                and plan["job_batch"]["root_seed"] == owner["request"]["root_seed"], "inspection batch identity differs")
            require(len(runs) < 50_000, "inspection batch budget exceeded")
            runs.append((run, recorded))
    return (root, result), runs


def job_table(root, result, destination, table, link, text):
    fields = ("candidates", "selected", "rejected", "failed", "duplicate", "surplus")
    rows = [(r["recipe_id"], r["family"], r["count_mode"], r["requested"],
        *(r["counts"].get(k, 0) for k in fields), r["deficit"], r["status"], r["reason"],
        r.get("rejection_reasons", {})) for r in result["recipes"]]
    return ('<details open><summary>Recorded job ' + text(root.name) + ' · ' + text(result["status"]) + '</summary>'
        '<p>Selected counts are recorded distinct musical fingerprints. Duplicate and surplus accepted products remain preserved. '
        'The job report digest and batch identities are read here; payload verification is not rerun. Run counts below include every recorded outcome, '
        'including unselected accepted products, and must not be summed as job-selected music.</p>'
        + '<a href="' + text(link(root / "job_result.json", destination)) + '">Exact job result</a> · '
        + '<a href="' + text(link(root / "JOB.json", destination)) + '">Exact job request and bindings</a>'
        + table(("Recipe", "Family", "Count mode", "Requested", *fields, "Deficit", "Status", "Reason", "Rejection reasons"), rows)
        + table(("Recorded job count", "Value"), sorted(result["counts"].items()))
        + table(("Limit", "Value"), sorted(result["budgets"].items())) + '</details>')
