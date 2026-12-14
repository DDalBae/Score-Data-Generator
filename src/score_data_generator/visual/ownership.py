"""View-local staff identity follows the validated display owner.

Native controls may live outside staff containers, and a cross-staff control
may live inside its semantic staff. Neither container defines its display
staff number after the source anchor has supplied that owner.
"""


def projected_staff_fields(graph, display_staff_id):
    tab_view = (graph.get("tablature") or {}).get("view_kind") == "tablature"
    from score_data_generator.notation.score_display import compact, staff_numbers
    if (graph.get("musical_notation") is None and not tab_view and not compact(graph)) or not graph.get("view_projection"):
        return {}
    numbers = staff_numbers(graph)
    if display_staff_id is not None and display_staff_id not in numbers:
        raise ValueError("PROJECTED_ACTUAL_DISPLAY_STAFF_MISSING")
    return {"view_local_staff_number": numbers.get(display_staff_id)}
