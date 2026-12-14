"""Bounded recorded comparison tables beside their original evidence files."""
from score_data_generator.filesystem.records import read_json
from score_data_generator.filesystem.safety import require


def report_panels(paths, destination, table, link, text):
    panels = []
    for path in paths:
        value = read_json(path)
        presentation = value.get("display_table") if isinstance(value, dict) else None
        body = '<a href="' + text(link(path, destination)) + '">' + text(path.name) + '</a>'
        if presentation is not None:
            require(type(presentation) is dict and set(presentation) == {"columns", "rows", "scope"}, "inspection comparison table schema")
            columns, rows, scope = (presentation[k] for k in ("columns", "rows", "scope"))
            require(type(columns) is list and 1 <= len(columns) <= 16
                and all(type(c) is str and len(c) <= 100 for c in columns)
                and type(rows) is list and len(rows) <= 40 and type(scope) is str and len(scope) <= 2000,
                "inspection comparison table bounds")
            require(all(type(row) is list and len(row) == len(columns)
                and all(type(cell) in (str, int, float, bool, type(None)) and len(str(cell)) <= 200 for cell in row)
                for row in rows), "inspection comparison table cells")
            body += '<p>' + text(scope) + '</p>' + table(columns, rows)
        panels.append('<article>' + body + '</article>')
    return ''.join(panels)
