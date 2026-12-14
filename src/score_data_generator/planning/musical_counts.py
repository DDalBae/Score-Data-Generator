"""Count required score views without changing the independent composition unit."""
from .capture_plan import projected_counts


def projected_view_counts(parents):
    result = projected_counts(parents)
    views = [{**parent, "page_count": view["page_count"]}
             for parent in parents for view in parent.get("score_views", ())]
    if views:
        extra = projected_counts(views)
        for key in result:
            if key not in {"composition_parents", "composition_pages"}:
                result[key] += extra[key]
    result["score_views"] = len(parents) + len(views)
    result["part_views"] = len(views)
    result["view_pages"] = sum(p["page_count"] for p in parents) + sum(v["page_count"] for v in views)
    return result
