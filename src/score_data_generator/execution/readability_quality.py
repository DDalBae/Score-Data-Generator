"""Bind the bounded, actual-ink readability gate to clean publication.

This gate covers the confirmed Core-v2 engraving defects, not every possible
symbol collision. Historical Core-v0/Core-v1 execution is deliberately separate.
"""

from score_data_generator.contracts import canonical_sha256
from score_data_generator.execution.quality_io import require


def validate_clean_readability(index, score):
    from score_data_generator.visual.readability import audit_readability

    evidence = audit_readability(index, score)
    require(evidence["status"] == "PASSED" and not evidence["hard_failures"],
            "HARD_ENGRAVING_COLLISION", repr(evidence["hard_failures"][:3]))
    return evidence


def validate_clean_text_readability(index):
    from score_data_generator.visual.text_readability import audit_text_readability
    evidence = audit_text_readability(index)
    require(evidence["status"] == "PASSED" and not evidence["hard_failures"],
            "HARD_TEXT_ENGRAVING_COLLISION", repr(evidence["hard_failures"][:3]))
    return evidence


def readability_rows(metadata, parent):
    """One required actual-ink audit per selected font/page, in plan order."""
    from score_data_generator.visual.readability import READABILITY_SCHEMA

    renders = metadata.get("renders", [])
    require([row.get("font_id") for row in renders] == parent["fonts"],
            "READABILITY_FONT_MEMBERSHIP_MISMATCH")
    rows = []
    for render in renders:
        pages = render.get("pages", [])
        require([row.get("page_no") for row in pages] == list(range(1, parent["page_count"] + 1)),
                "READABILITY_PAGE_MEMBERSHIP_MISMATCH")
        for page in pages:
            evidence = page.get("readability", {})
            require(evidence.get("schema_version") == READABILITY_SCHEMA
                    and evidence.get("status") == "PASSED"
                    and evidence.get("hard_failures") == [],
                    "MISSING_OR_FAILED_READABILITY_GATE")
            rows.append({"font_id": render["font_id"], "page_no": page["page_no"],
                         "readability": evidence})
    return rows


def verify_readability_binding(metadata, parent):
    if "intent" not in parent:
        return
    rows = readability_rows(metadata, parent)
    require(metadata.get("quality", {}).get("validated_readability_sha256") == canonical_sha256(rows),
            "PREPUBLICATION_READABILITY_BINDING_MISMATCH")
    policy = parent.get('print_page_layout',parent.get('intent',{}).get('page_layout',{}))
    if 'fit_policy' in policy or 'document_context' in policy:
        fit_rows=[{'font_id':r['font_id'],'page_fit':r.get('page_fit')} for r in metadata['renders']]
        require(metadata.get('quality',{}).get('validated_page_fit_sha256')==canonical_sha256(fit_rows),
            'PREPUBLICATION_PAGE_FIT_BINDING_MISMATCH')
    elif "layout_candidates" in parent:
        layout_rows = [{"font_id": render["font_id"], "layout": render.get("layout")}
            for render in metadata["renders"]]
        require(metadata.get("quality", {}).get("validated_layout_sha256") == canonical_sha256(layout_rows),
            "PREPUBLICATION_LAYOUT_BINDING_MISMATCH")
